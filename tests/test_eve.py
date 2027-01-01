import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from carpet import eve, live


def event(minute=0):
    return {"event_type": "flow", "proto": "UDP", "src_ip": "192.0.2.1", "dest_ip": "203.0.113.3",
            "flow": {"start": f"2026-12-01T07:{minute:02}:00.120000+0700", "end": f"2026-12-01T07:{minute:02}:01.220000+0700",
                     "pkts_toserver": 10, "bytes_toserver": 640, "bytes_toclient": 99}}


def test_decode():
    counts = Counter()
    long = event()
    long["flow"]["end"] = "2026-12-01T07:03:00+0700"
    cases = [event(), long, {}, {"event_type": "alert"}, dict(event(), dest_ip="192.0.2.1"), dict(event(), flow=None)]
    t = eve.decode([json.dumps(v) for v in cases] + [b"bad"], (eve.prefix("203.0.113.0/24"),), counts)
    assert counts == Counter(accepted=1, over_timeout=1, invalid=3, other=1, outside=1)
    assert t.ts.iloc[0] == pd.Timestamp('2026-12-01T00:00:00Z').timestamp()
    assert t.iloc[0][['Protocol', 'Flow Duration', *live.VOLUME]].tolist() == [17, 1100000, 10, 640]
    with pytest.raises(ValueError):
        eve.prefix('203.0.112.0/23')


def test_tail_rotation_and_partial_line(tmp_path, monkeypatch):
    path = tmp_path / 'eve.json'
    path.write_bytes(b'old\n')
    actions = iter([b'par', b'tial\n'])
    def append(_):
        with path.open('ab') as handle:
            handle.write(next(actions, b''))
    monkeypatch.setattr(eve.time, 'sleep', append)
    tail = eve.batches(path, True)
    assert next(tail) is None
    assert next(tail) == [b'partial\n']
    assert next(tail) is None
    path.rename(tmp_path / 'previous')
    path.write_bytes(b'new\n')
    assert next(tail) == [b'new\n']
    tail.close()


def test_live_stream_and_late_flow(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import suricata_monitor as monitor
    path = tmp_path / 'eve.json'
    path.touch()
    out = tmp_path / 'live'
    monkeypatch.setattr(sys, 'argv', ['monitor', '--follow', '--eve', str(path), '--subnet', '203.0.113.0/24', '--out', str(out)])
    def batches(path, follow):
        assert follow
        yield [json.dumps(event(i)) for i in range(10)]
        yield [json.dumps(event(1)), json.dumps(event(10))]
        raise KeyboardInterrupt
    monkeypatch.setattr(eve, 'batches', batches)
    with pytest.raises(KeyboardInterrupt):
        monitor.main()
    rows = [json.loads(line) for line in (out / 'scores.jsonl').read_text().splitlines()]
    assert len({r['event_id'] for r in rows}) == len(rows) == 8
    assert sum(r['has_history'] for r in rows) == 3


def test_replay_and_comparison(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import suricata_monitor as monitor
    path = tmp_path / 'eve.json'
    path.write_text('\n'.join(json.dumps(event(i)) for i in range(8)))
    csv = tmp_path / 'flows.csv'
    df = pd.DataFrame([['192.0.2.1', '203.0.113.3', 17, f'01/12/2026 12:{i:02}:00 AM', 1100000, 10, 640]
                       for i in range(8)], columns=live.NEEDED)
    for change in [0, 1]:
        out = tmp_path / str(change)
        df.loc[0, live.VOLUME[0]] += change
        df.to_csv(csv, index=False)
        monkeypatch.setattr(sys, 'argv', ['monitor', '--eve', str(path), '--subnet', '203.0.113.0/24',
                                         '--compare', str(csv), '--out', str(out)])
        assert monitor.main() == change
        scores = [json.loads(line) for line in (out / 'scores.jsonl').read_text().splitlines()]
        assert len(scores) == 8
        assert all(not s['alarm'] and not s['has_history'] for s in scores[:5])
        assert scores[5]['has_history']
        summary = json.loads((out / 'summary.json').read_text())
        assert summary['comparison']['mismatches']['total_pkts'] == change


def test_duplicate_scope_and_eviction():
    counts = Counter()
    recent = eve.RecentFlows(2)
    def decode(*rows):
        return eve.decode([json.dumps(r) for r in rows], ('203.0.113.',), counts, recent)
    a = dict(event(), flow_id=1)
    b = dict(event(1), flow_id=1)
    c = dict(event(), flow_id=2)
    assert len(decode(a, b)) == 2
    assert len(decode(a, c)) == 1
    assert len(decode(a, event(), event())) == 3
    assert counts['duplicates'] == 1
    assert counts['accepted'] == 6


def test_idle_deadline_and_spread():
    raw = event()
    raw['flow']['end'] = '2026-12-01T07:01:10+0700'
    f = eve.decode([json.dumps(raw)], ('203.0.113.',), Counter())
    stream = live.WindowStream()
    stream.add(f)
    w = int(f.ts.iloc[0])
    assert eve.release_idle(stream, w + 239.99) is None
    first = eve.release_idle(stream, w + 240)
    assert first.w.tolist() == [w]
    assert not first.has_history.any()
    assert eve.release_idle(stream, w + 299) is None
    last = eve.release_idle(stream, w + 300)
    assert last.w.tolist() == [w + 60]
    assert first.total_pkts.sum() + last.total_pkts.sum() == 10
    assert eve.release_idle(stream, w + 360) is None


def test_follow_idle_and_duplicates(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import suricata_monitor as monitor
    path = tmp_path / 'eve.json'
    path.touch()
    out = tmp_path / 'live'
    monkeypatch.setattr(sys, 'argv', ['monitor', '--follow', '--eve', str(path), '--subnet', '203.0.113.0/24', '--out', str(out)])
    w = int(pd.Timestamp('2026-12-01T00:00:00Z').timestamp())
    monkeypatch.setattr(monitor.time, 'time', lambda: w + 540)
    def batches(path, follow):
        yield [json.dumps(dict(event(i), flow_id=i)) for i in range(6)]
        yield [json.dumps(dict(event(5), flow_id=5))]
        yield None
        yield None
        yield [json.dumps(dict(event(5), flow_id=6))]
        raise KeyboardInterrupt
    monkeypatch.setattr(eve, 'batches', batches)
    with pytest.raises(KeyboardInterrupt):
        monitor.main()
    scores = [json.loads(line) for line in (out / 'scores.jsonl').read_text().splitlines()]
    assert [r['w'] for r in scores] == [w + 60 * i for i in range(6)]
    assert all(r['n_flows'] == 1 for r in scores)
    assert [r['has_history'] for r in scores] == [False] * 5 + [True]
    counts = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert counts['duplicates'] == counts['late'] == 1


def test_idle_release_waits_for_exported_long_flow():
    def flow(start, end):
        raw = event()
        raw['flow'].update(start=f'2026-12-01T00:{start}Z', end=f'2026-12-01T00:{end}Z')
        return eve.decode([json.dumps(raw)], ('203.0.113.',), Counter())
    stream = live.WindowStream()
    stream.add(flow('00:05', '00:06'))
    w = int(stream.buf.ts.iloc[0]) // 60 * 60
    assert eve.release_idle(stream, w + 194) is None
    stream.add(flow('00:50', '02:40'))
    ready = eve.release_idle(stream, w + 240)
    assert ready.w.tolist() == [w]
    assert ready.n_flows.tolist() == [2]
