import json
import os
import time
from collections import Counter, OrderedDict
from hashlib import blake2b
from datetime import datetime, timezone
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

import numpy as np
import pandas as pd

from carpet import config, live, realnet


PROTOCOLS = {"TCP": 6, "UDP": 17, "ICMP": 1, "SCTP": 132, "GRE": 47, "ESP": 50}

EXPORT_LAG_S = 60  # Suricata writes a flow only after its idle timeout (UDP 30 s on the sensor)


def prefix(cidr: str) -> str:
    network = IPv4Network(cidr)
    if network.prefixlen != 24:
        raise ValueError("RN requires an IPv4 /24")
    return str(network.network_address)[:-1]


def utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("EVE timestamps require an explicit UTC offset")
    return dt.astimezone(timezone.utc)


class RecentFlows:
    def __init__(self, capacity=4096):
        self.capacity = capacity
        self.seen = OrderedDict()

    def duplicate(self, line):
        raw = line.encode() if isinstance(line, str) else line
        key = blake2b(raw.rstrip(b'\r\n'), digest_size=16).digest()
        if key in self.seen:
            return True
        self.seen[key] = None
        if len(self.seen) > self.capacity:
            self.seen.popitem(last=False)
        return False


def decode(lines, prefixes: tuple[str, ...], counts: Counter, recent=None) -> pd.DataFrame:
    rows = []
    for line in lines:
        try:
            event = json.loads(line)
            if event["event_type"] != "flow":
                counts["other"] += 1
                continue
            if ":" in event["dest_ip"] or ":" in event["src_ip"]:
                counts["ipv6"] += 1
                continue
            dst = str(IPv4Address(event["dest_ip"]))
            if not dst.startswith(prefixes):
                counts["outside"] += 1
                continue
            src = str(IPv4Address(event["src_ip"]))
            proto = str(event["proto"]).upper()
            number = int(proto) if proto.isdecimal() else PROTOCOLS.get(proto)
            if number is None or not 0 <= number <= 255:
                counts["unsupported_protocol"] += 1
                continue
            flow = event["flow"]
            start = utc(flow["start"])
            duration = (utc(flow["end"]) - start).total_seconds()
            if duration > live.FLOW_TIMEOUT_S:
                counts["over_timeout"] += 1
                continue
            volume = (flow["pkts_toserver"], flow["bytes_toserver"])
            if duration < 0 or any(type(x) is not int or not 0 <= x < 2**63 for x in volume):
                raise ValueError("invalid counters or duration")
            if recent is not None and event.get('flow_id') is not None and recent.duplicate(line):
                counts['duplicates'] += 1
                continue
            rows.append((src, dst, number, start.strftime(config.TIMESTAMP_FORMAT), round(duration * 1e6), *volume))
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            counts["invalid"] += 1
    flows = live.prepare(pd.DataFrame(rows, columns=live.NEEDED))
    counts["invalid"] += len(rows) - len(flows)
    counts["accepted"] += len(flows)
    return flows


def batches(path: Path, follow: bool, size: int = 4096):
    previous = None
    offset = 0
    while True:
        try:
            handle = path.open("rb")
        except FileNotFoundError:
            if not follow:
                raise
            time.sleep(1)
            continue
        with handle:
            state = os.fstat(handle.fileno())
            if previous is None:
                offset = state.st_size if follow else 0
            elif not os.path.samestat(previous, state) or state.st_size < offset:
                offset = 0
            previous = state
            handle.seek(offset)
            lines = []
            drained = False
            for _ in range(size):
                data = handle.readline()
                if not data:
                    drained = True
                    break
                if follow and not data.endswith(b"\n"):
                    break
                lines.append(data)
                offset = handle.tell()
        if lines:
            yield lines
        elif not follow:
            return
        else:
            if drained:
                yield None
            time.sleep(1)


def release_idle(stream, now):
    now -= EXPORT_LAG_S
    if stream.buf.empty:
        return None
    ws = config.WINDOW_SECONDS
    first = int(stream.buf.ts.min()) // ws * ws
    if stream.done_until is not None:
        first = max(first, stream.done_until)
    if now < first + ws + stream.grace:
        return None
    stream.watermark = max(stream.watermark, now)
    return stream.release()


def compare(reference: pd.DataFrame, candidate: pd.DataFrame) -> dict:
    left = reference.set_index(live.KEY)
    right = candidate.set_index(live.KEY)
    if not left.index.is_unique or not right.index.is_unique:
        raise ValueError("duplicate subnet/window keys")
    common = left.index.intersection(right.index)
    result = {"matched": len(common), "cic_only": len(left) - len(common), "eve_only": len(right) - len(common)}
    if common.empty:
        return {**result, "equal": False}
    a, b = left.loc[common], right.loc[common]
    differences = {}
    for col in [*realnet.REALNET_FEATURES, "proba", "has_history", "alarm"]:
        x, y = a[col].to_numpy(dtype=float), b[col].to_numpy(dtype=float)
        differences[col] = int((~np.isclose(x, y, atol=1e-9, rtol=0, equal_nan=True)).sum())
    return {**result, "mismatches": differences,
            "equal": len(common) == len(left) == len(right) and not any(differences.values())}
