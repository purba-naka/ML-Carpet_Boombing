import argparse
import base64
import hmac
import json
import os
import ssl
import subprocess
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).with_name("sensor_gui.html")
SERVICES = ("suricata", "carpet-eve")
USER = "admin"
TAIL_BYTES = 1 << 20
WIB = timezone(timedelta(hours=7))
HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'",
}


def number(value):
    return f"{int(value):,}".replace(",", ".")


def decimal(value):
    return f"{value:.4f}".replace(".", ",")


def describe(row):
    start = datetime.fromtimestamp(row["w"], WIB)
    seen = (f"Pada {start:%d-%m-%Y} pukul {start:%H:%M}\u2013{start + timedelta(minutes=1):%H:%M} WIB, sensor melihat trafik "
            f"ke {number(row['n_unique_dst'])} host tujuan di subnet {row['subnet']} dari {number(row['n_unique_src'])} "
            f"alamat sumber ({number(row['total_pkts'])} paket, {number(row['n_flows'])} flow).")
    score = f"Skor {decimal(row['proba'])}, ambang {decimal(row['threshold'])}."
    if row["alarm"]:
        return "alarm", "Terindikasi carpet bombing", f"{seen} {score}"
    if not row["has_history"]:
        return "warmup", "Belum dapat dinilai", f"{seen} {score} Riwayat subnet belum cukup, alarm ditahan."
    return "clear", "Tidak ada alarm", f"{seen} {score}"


def read_rows(path, limit):
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - TAIL_BYTES))
            lines = handle.read().split(b"\n")
    except FileNotFoundError:
        return []
    rows = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
            status, title, text = describe(row)
            rows.append({"status": status, "title": title, "text": text, "scored_at": row["scored_at"],
                         **{k: row[k] for k in ("w", "subnet", "proba", "threshold", "n_unique_dst", "n_unique_src",
                                                "total_pkts", "n_flows")}})
        except (ValueError, TypeError, KeyError, OverflowError, OSError):
            continue
        if len(rows) == limit:
            break
    return rows


def service_state(name):
    try:
        result = subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return result.stdout.strip() or "unknown"


def snapshot(data):
    return {"now": datetime.now(timezone.utc).isoformat(),
            "services": {name: service_state(name) for name in SERVICES},
            "alerts": read_rows(data / "alerts.jsonl", 20),
            "scores": read_rows(data / "scores.jsonl", 60)}


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "carpet-gui"
    sys_version = ""

    def setup(self):
        if self.server.tls:
            self.request.settimeout(self.timeout)
            self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def log_request(self, code="-", size="-"):
        if code != 200:
            super().log_request(code, size)

    def reply(self, code, body, kind, extra=None):
        self.send_response(code)
        for key, value in {**HEADERS, **(extra or {}), "Content-Type": kind, "Content-Length": str(len(body))}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        given = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(given, self.server.auth):
            self.reply(401, b"Login diperlukan", "text/plain; charset=utf-8",
                       {"WWW-Authenticate": 'Basic realm="Sensor RN-D39", charset="UTF-8"'})
        elif self.path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self.reply(200, json.dumps(snapshot(self.server.data)).encode(), "application/json")
        else:
            self.reply(404, b"Tidak ditemukan", "text/plain; charset=utf-8")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, data, password, tls=None):
        super().__init__(address, Handler)
        self.data = data
        self.auth = b"Basic " + base64.b64encode(f"{USER}:{password}".encode())
        self.tls = tls

    def handle_error(self, request, client_address):
        print(f"koneksi gagal dari {client_address[0]}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", required=True)
    parser.add_argument("--port", type=int, default=443)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--secrets", type=Path, required=True)
    args = parser.parse_args()
    password = (args.secrets / "password").read_text().strip()
    if not password:
        parser.error("password kosong")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.secrets / "cert.pem", args.secrets / "key.pem")
    with Server((args.bind, args.port), args.data, password, tls) as server:
        print(f"GUI: https://{args.bind}:{args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
