# Deploy model RN (D39) ke sensor: kebutuhan dan cara menjalankan

Model **beku**: tidak ada pelatihan ulang, tuning, atau perubahan ambang. Hasil uji live adalah **evaluasi tambahan**, bukan pengganti uji final RN (`reports/realnet/summary.md`).

## 1. Alur di sensor

```
port mirror / SPAN ke link subnet target
        │
tcpdump -G <rotasi>  →  pcap per 60–300 s
        │                (file yang sudah ditutup)
CICFlowMeter 4.0 (Docker, timeout 120 s)  →  CSV per pcap di folder flows/
        │
scripts/live_monitor.py --watch flows/  →  [ALARM] di layar + live_alarms.csv
```

`CICFlowMeter Cmd` (ahlashkari, dipakai untuk semua data kita) **hanya membaca file pcap**, tidak bisa menangkap langsung dari interface. Karena itu tcpdump harus merotasi file.

## Pasang di VM sensor (cara cepat)

Tidak butuh IDS. Model berjalan sebagai sensor sendiri; yang dibutuhkan hanya interface yang melihat trafik subnet target. **Dipilih 2026-12-15 (D40): VM IDS yang sudah ada, Suricata dimatikan dan diganti sensor ini**, dengan interface yang dulu dipakai tcpdump untuk sesi A dan B.

**Real time?** Near real time: penilaian per jendela 60 s, dan alarm muncul sekitar 3–8 menit setelah menit serangan (rotasi pcap 300 s + timeout flow 120 s + jendela 60 s). Ditambah pemanasan 5 menit setelah start.

Di laptop:
```bash
PYTHONPATH=src .venv/Scripts/python.exe scripts/make_sensor_bundle.py --out dist --with-images
# hasil: dist/sensor_rn_d39.tar.gz (±1 GB dengan image; 0,5 MB tanpa --with-images)
```

Di VM (Ubuntu, sudah ada Docker dan tcpdump):
```bash
tar xzf sensor_rn_d39.tar.gz && cd sensor_rn_d39
sha256sum -c MANIFEST.sha256                    # file utuh
./tools/sensor/build_images.sh load             # dari images/*.tar  (atau tanpa "load": build, butuh internet)
./tools/sensor/smoke_test.sh                    # replay sampel sesi C: harus PASSED (84 jendela, 22 alarm)
cp tools/sensor/sensor.env.example tools/sensor/sensor.env && nano tools/sensor/sensor.env   # IFACE, WORK
sudo ./tools/sensor/run_sensor.sh check         # semua harus "ok"
sudo ./tools/sensor/run_sensor.sh start         # tcpdump + konversi + monitor
sudo ./tools/sensor/run_sensor.sh status        # atau: logs
sudo ./tools/sensor/run_sensor.sh stop          # konversi pcap terakhir, flush jendela, selesai
```
Hasil di `<WORK>/out/`: `live_alarms.csv` (semua jendela dan alarm) dan `session_info.txt` (setelan, commit CICFlowMeter, id image). Evaluasi sesi D: `docs/SESI_D_PLAN.md` dan `scripts/eval_live.py`.

Image scorer `carpet-scorer:rn-d39` (`tools/sensor/Dockerfile`) berisi Python 3.12.9 dan paket persis sesuai `requirements-sensor.txt`, jadi Python di VM tidak dipakai. Saat build, image gagal kalau model tidak bisa dimuat. CICFlowMeter dikunci ke commit `98a5ebad` (`tools/cicflowmeter/Dockerfile`).

## 2. File yang disalin ke VM sensor

| File atau folder | Keterangan |
|---|---|
| `src/carpet/` | Seluruh paket. Dipakai: `config`, `windows`, `features`, `realnet`, `live` |
| `scripts/live_monitor.py`, `scripts/score_flows.py` | Monitor streaming dan skor sekali jalan |
| `models/rn_declaration.json`, `models/rn_rf.joblib`, `models/rn_xgb.joblib` | Model beku D39 (commit `ee9e513`) |
| `requirements-sensor.txt` | Versi paket persis |
| `tools/cicflowmeter/Dockerfile` | Image CICFlowMeter yang sama dengan capture sebelumnya |

Folder `dataset/` dan `data/` **tidak** perlu disalin.

`config.py` membaca beberapa path data saat diimpor, tapi tidak membuka file-nya. Yang dipakai hanya `config.MODELS`, yaitu `<root>/models`. Jalankan dari root salinan dengan `PYTHONPATH=src`.

## 3. Lingkungan

| Kebutuhan | Nilai |
|---|---|
| Python | **3.12.9** |
| Paket | `pip install -r requirements-sensor.txt`. Versinya harus sama persis: scikit-learn 1.9.1, xgboost 3.4.1, pandas 3.1.1, numpy 2.5.4, joblib 1.6.0. Versi lain bisa gagal memuat model, atau diam-diam memberi proba berbeda. |
| CICFlowMeter | Image `cicflowmeter:4.0` dari `tools/cicflowmeter/Dockerfile`. Isinya ahlashkari/CICFlowMeter master, Java 8, **flow timeout 120 s**. Commit yang dipakai tersimpan di image: `docker run --rm --entrypoint cat cicflowmeter:4.0 /opt/cfm/COMMIT`. Pastikan sama dengan image di laptop ini. Alat ini sudah terbukti identik dengan alat teman (386/386 flow, D34). |
| Docker | Untuk CICFlowMeter. Pakai `-e JAVA_OPTS=-Xmx4g` atau lebih, tergantung volume trafik. |
| Zona waktu | **UTC** untuk tcpdump, container CICFlowMeter, dan host. Kolom `Timestamp` CSV dibaca sebagai UTC tanpa zona (`config.TIMESTAMP_FORMAT`). |
| Jam | **Sinkron NTP**, baik sensor maupun mesin penyerang/pencatat jadwal. Selisih jam membuat label waktu uji live meleset. |
| Penempatan | Sensor harus melihat **seluruh trafik menuju setiap /24 yang dipantau** (SPAN atau mirror di link ke subnet target). Kalau sensor hanya melihat sebagian host, `n_unique_dst`, entropi, dan baseline akan salah. |
| RAM | Monitor menyimpan flow sampai jendelanya final (sekitar 3 menit trafik), ditambah riwayat 60 menit per /24. 4–8 GB cukup untuk PNETLab. |

## 4. Contoh perintah

```bash
# 0. sekali: image CICFlowMeter dan paket Python
docker build -t cicflowmeter:4.0 tools/cicflowmeter
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-sensor.txt

# 1. capture, rotasi 300 s (sama dengan potongan pcap sesi B), dijalankan di tmux
sudo TZ=UTC tcpdump -i <iface> -s 0 -G 300 -w 'pcap/cap_%Y%m%d_%H%M%S.pcap' 'net 198.51.100.0/24 or net 203.0.113.0/24'
# -s 0 (paket penuh) seperti pcap PNETLab sesi B; snaplen lain bisa mengubah fitur byte (total_bytes, bytes_per_dst)

# 2. konversi setiap pcap yang sudah ditutup ke CSV (loop sederhana, juga di tmux)
while true; do
  for p in $(find pcap -name '*.pcap' -mmin +0.2 | sort); do
    docker run --rm -e TZ=UTC -e JAVA_OPTS=-Xmx4g -v "$PWD/pcap":/in -v "$PWD/flows":/out \
      cicflowmeter:4.0 /in/$(basename $p) /out && mv "$p" pcap_done/
  done; sleep 10
done

# 3. monitor live (dari root salinan repo)
PYTHONPATH=src .venv/bin/python scripts/live_monitor.py --watch flows \
    --prefix 198.51.100. --prefix 203.0.113. --threshold main --poll 5 --out live_alarms.csv

# replay atau cek sekali jalan atas CSV yang sudah ada
PYTHONPATH=src .venv/bin/python scripts/score_flows.py --input flows/ --prefix 198.51.100. --out alarms.csv
```

Ambang: `main` = 0,5833 (deklarasi D39), `0.5` sebagai titik kedua, atau angka lain. Mengubah ambang di uji live harus dicatat sebagai deviasi.

## 5. Arti output

| Kolom | Arti |
|---|---|
| `time_utc`, `w` | Awal jendela 60 detik (UTC dan epoch) |
| `subnet` | /24 tujuan |
| `proba` | Probabilitas carpet dari RF |
| `alarm` | 1 bila `proba ≥ ambang` **dan** `has_history` |
| `has_history` | False selama **pemanasan**: kurang dari 5 jendela riwayat di segmen ini. Jendela tetap dinilai, tapi tidak pernah alarm. |
| `n_unique_dst_ratio`, `total_pkts_ratio` | Fitur baseline: nilai sekarang dibagi (baseline + 1) |

Monitor mencetak `[monitor] WARM-UP: ...` selama pemanasan, `[ALARM] ...` untuk setiap alarm, dan ringkasan per siklus termasuk jumlah flow yang terlambat dibuang (`late flows dropped`).

## 6. Keterbatasan yang harus diingat saat uji live

1. **Pemanasan 5 menit.** Ini berlaku setelah monitor mulai, dan setelah setiap jeda tanpa trafik lebih dari 10 menit (segmen baru, sama dengan aturan batch). Serangan yang berlangsung di menit-menit pemanasan **tidak bisa** menimbulkan alarm. Mulai serangan sesi D minimal 6 menit setelah monitor dan trafik benign berjalan.
2. **Riwayat maksimal 60 menit,** dan baseline-nya persentil ke-20. Serangan yang berlangsung lebih dari sekitar 48 menit tanpa henti mulai "diserap" baseline.
3. **Jeda alarm.** Jendela w baru final setelah trafik melewati w + 60 + 120 detik, ditambah waktu rotasi pcap dan konversi. Dengan rotasi 300 s, alarm muncul sekitar 3–8 menit setelah menit serangan.
4. **Rotasi pcap memotong flow di batas file,** sama seperti potongan 5 menit sesi B. Rotasi yang lebih pendek mempercepat alarm, tapi memotong flow lebih sering, dan kondisi itu tidak pernah diuji.
5. **Flow dari CICFlowMeter harus datang kira-kira urut waktu selesai.** CSV per pcap yang diproses berurutan memenuhi ini. CSV gabungan yang tidak urut (misalnya `sesiC_all.csv`) harus diurutkan menurut `ts + Flow Duration` sebelum direplay lewat stream. Flow yang datang setelah jendelanya dirilis akan dibuang dan dihitung.
6. **Cakupan model:** carpet dengan kurang dari 8 target di /24 yang ramai hanya terdeteksi sekitar 54%. Alarm palsu di trafik internet nyata sekitar 1% jendela, atau 0,6 per /24 per jam (uji final RN).
7. **Sensor harus melihat seluruh /24.** Mirror yang hanya menangkap satu arah atau sebagian host akan mengubah fitur.

## 7. Bukti paritas (`reports/realnet/deploy/parity.csv`, `scripts/check_live_parity.py`)

- **(a) Batch live vs tabel RN.**
  - Sesi B dan C, dari CSV mentah, dibandingkan dengan `data/realnet/pnet.parquet`: 22 fitur identik (selisih 0), `has_history` sama, proba sama sampai 3e-16.
  - MAWI validasi, dibandingkan dengan `mawi_<hari>.parquet`: identik.
  - MAWI uji, dibandingkan dengan proba prediksi final: selisih ≤ 1,1e-16, dan keputusan alarm sama di semua jendela.
- **(b) Streaming bertahap vs batch** (sesi C dan MAWI validasi, 40 potongan, flow diurutkan menurut waktu selesai): fitur sama sampai 1,4e-14, proba sama, 0 flow terlambat, 0 jendela ganda.
- **(c) Unit test:** `tests/test_live.py`, 11 tes, termasuk pelabelan `eval_live` dari jadwal.
- **(d) Ujung ke ujung lewat container:** CSV sesi C direplay lewat image `carpet-scorer:rn-d39`, lalu dinilai dengan `eval_live.py` memakai `attack_log` sesi C. Hasilnya recall 0,957 (22/23, sama dengan uji C RN), 0 alarm palsu, 5/5 run carpet terdeteksi. Ada 2 jendela carpet C-C01 yang hilang karena pemanasan, karena sesi C hanya punya 3 menit benign di awal.
