"""Build the sensor bundle for the frozen RN model (D39, D40): everything the sensor VM needs, nothing else.

Usage: PYTHONPATH=src python scripts/make_sensor_bundle.py [--out dist] [--with-images]
  --with-images   also `docker save` cicflowmeter:4.0 and carpet-scorer:rn-d39 into images/ (offline VM;
                  guarantees the exact images tested on this laptop, about 1 GB)
Output: <out>/sensor_rn_d39/ and <out>/sensor_rn_d39.tar.gz, with MANIFEST.sha256.
"""
import argparse
import hashlib
import shutil
import subprocess
import tarfile
from pathlib import Path

from carpet import config

ROOT = config.ROOT
FILES = [
    "src/carpet/__init__.py", "src/carpet/config.py", "src/carpet/windows.py", "src/carpet/features.py",
    "src/carpet/realnet.py", "src/carpet/live.py", "src/carpet/models.py",
    "scripts/live_monitor.py", "scripts/score_flows.py", "scripts/eval_live.py",
    "models/rn_declaration.json", "models/rn_rf.joblib", "models/rn_xgb.joblib",
    "requirements-sensor.txt", "docs/DEPLOY_SENSOR.md", "docs/SESI_D_PLAN.md", "docs/PANDUAN_PEMASANGAN_SENSOR.md",
    "tools/cicflowmeter/Dockerfile", "tools/sensor/Dockerfile", "tools/sensor/run_sensor.sh",
    "tools/sensor/build_images.sh", "tools/sensor/sensor.env.example", "tools/sensor/smoke_test.sh",
    "tools/sensor/sample/sesiC_subnet2_sorted.csv.gz", "tools/sensor/sample/expected_scores.csv",
]
IMAGES = {"cicflowmeter:4.0": "cicflowmeter_4.0.tar", "carpet-scorer:rn-d39": "carpet-scorer_rn-d39.tar"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dist")
    ap.add_argument("--with-images", action="store_true")
    a = ap.parse_args()
    dest = Path(a.out) / "sensor_rn_d39"
    if dest.exists():
        shutil.rmtree(dest)
    for f in FILES:
        (dest / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, dest / f)
    for sh in ("tools/sensor/run_sensor.sh", "tools/sensor/build_images.sh", "tools/sensor/smoke_test.sh"):
        data = (dest / sh).read_bytes().replace(b"\r\n", b"\n")      # Windows checkout -> Linux line ends
        (dest / sh).write_bytes(data)
    if a.with_images:
        (dest / "images").mkdir()
        for image, tar in IMAGES.items():
            print(f"docker save {image}", flush=True)
            subprocess.run(["docker", "save", "-o", str(dest / "images" / tar), image], check=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *FILES], capture_output=True, text=True,
                           cwd=ROOT).stdout.strip()
    (dest / "BUNDLE_INFO.txt").write_bytes(
        (f"RN sensor bundle (D39 model, D40 rules)\nsource commit: {commit}"
         f"{' + UNCOMMITTED changes' if dirty else ''}\n"
         "start: docs/PANDUAN_PEMASANGAN_SENSOR.md\n").encode("utf-8"))
    lines = []
    for p in sorted(dest.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.sha256":
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(dest).as_posix()}")
    (dest / "MANIFEST.sha256").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))   # LF for sha256sum -c
    tgz = Path(a.out) / "sensor_rn_d39.tar.gz"
    with tarfile.open(tgz, "w:gz") as t:
        for p in sorted(dest.rglob("*")):
            info = t.gettarinfo(str(p), arcname=f"sensor_rn_d39/{p.relative_to(dest).as_posix()}")
            if p.suffix == ".sh":
                info.mode = 0o755
            if p.is_file():
                with open(p, "rb") as fh:
                    t.addfile(info, fh)
            else:
                t.addfile(info)
    print(f"{len(lines)} files -> {dest}\n{tgz} ({tgz.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
