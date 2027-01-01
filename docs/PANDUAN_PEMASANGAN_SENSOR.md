# Panduan Pemasangan Sensor Model RN ke Jaringan

Panduan ini menjelaskan cara memasang model deteksi DDoS carpet bombing (model RN, keputusan D39) sebagai **sensor** di jaringan: di PNETLab (VM IDS) maupun nanti di jaringan nyata. Skenario serangan, jadwal uji, dan evaluasi tidak dibahas di sini.

| | |
|---|---|
| Paket | `sensor_rn_d39.tar.gz` (±579 MB, sudah berisi image Docker, jadi tidak butuh internet) |
| Kode sumber | GitHub `purba-naka/ML-Carpet_Boombing`, branch `deploy-realnet` |
| Model | Random Forest, 22 fitur per (/24, 60 detik), ambang 0,5833. **Beku**: tidak dilatih ulang dan tidak di-tuning. |
| Waktu pasang | ±30 menit |

---

## 1. Cara kerja sensor

```
 trafik ke subnet yang dipantau
          │  (bridge / port mirror / SPAN)
          ▼
 ┌────────────────────────── VM sensor ──────────────────────────┐
 │ tcpdump  ──►  pcap per 300 s                                   │
 │                  │ (file yang sudah ditutup)                   │
 │ CICFlowMeter 4.0 (Docker) ──►  CSV flow per pcap               │
 │                  │                                              │
 │ model RN (Docker) ──►  skor per /24 per menit ──► [ALARM]      │
 │                        live_alarms.csv                          │
 └────────────────────────────────────────────────────────────────┘
```

- **Tidak butuh IDS.** Sensor berdiri sendiri. Di VM IDS, Suricata cukup dimatikan, lalu sensor ini yang dijalankan.
- **Yang dinilai** adalah setiap /24 tujuan per jendela 60 detik: berapa host yang dituju, seberapa merata trafiknya, dan seberapa jauh berbeda dari kebiasaan /24 itu sendiri (baseline 5–60 menit terakhir).
- **Near real time.** Alarm muncul sekitar **3–8 menit** setelah menit serangan. Jeda ini terdiri dari rotasi pcap 300 detik, timeout flow 120 detik, dan jendela 60 detik.
- **Pemanasan 5 menit.** Setelah sensor dinyalakan, model butuh 5 menit riwayat per /24. Selama itu jendela tetap dinilai, tapi **tidak pernah alarm**.

## 2. Kebutuhan

### 2.1 Mesin sensor

| | Minimal | Disarankan |
|---|---|---|
| OS | Ubuntu 20.04 atau lebih baru (Linux lain bisa) | Ubuntu 22.04/24.04 |
| CPU | 2 core | 4 core |
| RAM bebas | 4 GB | 8 GB |
| Disk bebas | 5 GB | 10 GB atau lebih, kalau pcap disimpan sebagai bukti |
| Perangkat lunak | Docker, tcpdump | – |
| Akses | sudo (tcpdump butuh hak root) | – |

Python **tidak** perlu dipasang. Model berjalan di dalam image Docker yang versi Python dan paketnya sudah dikunci persis sama dengan saat model dilatih.

### 2.2 Posisi di jaringan (paling penting)

Sensor harus melihat **seluruh trafik menuju setiap /24 yang dipantau, di kedua arah**. Kalau sensor hanya melihat sebagian host, sebagian link, atau satu arah, fitur sebaran dan baseline akan salah, dan model bisa gagal mendeteksi atau malah salah alarm.

| Lingkungan | Cara mendapatkan trafik |
|---|---|
| **PNETLab (VM IDS)** | Pakai interface yang dulu dipakai tcpdump untuk sesi A dan B (bridge bawaan PNETLab). Sudah terbukti melihat kedua subnet. |
| **Jaringan nyata** | Port mirror atau SPAN di switch atau router **tepat sebelum** subnet target (link uplink ke /24 itu), atau network TAP. Kalau ada beberapa uplink, semuanya harus di-mirror ke sensor. |

Hal yang perlu diperhatikan di jaringan nyata:
- **Kapasitas mirror:** port SPAN bisa menjatuhkan paket kalau link penuh. Lihat `dropped by kernel` di log tcpdump.
- **Hanya /24 yang dipantau** yang dimasukkan ke `PREFIXES` dan `BPF`, supaya beban sensor kecil.
- **Izin:** pemantauan trafik jaringan produksi butuh izin pengelola jaringan.

### 2.3 Jam

Jam sensor harus **sinkron NTP**, dan zona waktunya **UTC**. Jam yang salah membuat waktu alarm tidak cocok dengan kejadian di jaringan.

## 3. Persiapan mesin sensor

### 3.1 (Khusus VM IDS) Cadangkan data lama dan matikan Suricata

```bash
# 1) cadangkan pcap/CSV sesi A & B ke laptop atau Drive DULU (data skripsi)
# 2) matikan Suricata
sudo systemctl stop suricata
sudo systemctl disable suricata
systemctl is-active suricata            # harus: inactive
```

### 3.2 Paket sistem

```bash
lsb_release -a
sudo apt update && sudo apt install -y tcpdump docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker $USER           # logout lalu login lagi
docker info | head -3                   # harus tampil tanpa error
```

### 3.3 Jam dan zona waktu

```bash
sudo timedatectl set-timezone UTC
sudo timedatectl set-ntp true
timedatectl                             # "System clock synchronized: yes"
```

Kalau jaringan lab tidak punya akses ke server NTP publik, arahkan ke server NTP lokal (misalnya router lab) di `/etc/systemd/timesyncd.conf`.

### 3.4 Cari interface yang melihat trafik target

```bash
ip -br link
sudo tcpdump -i <iface> -n -c 30 'net 198.51.100.0/24 or net 203.0.113.0/24'
```

Harus tampil paket menuju **semua** subnet yang dipantau. Untuk jaringan nyata, ganti dengan subnet Anda sendiri.

## 4. Pasang paket sensor

```bash
cd ~
tar xzf sensor_rn_d39.tar.gz
cd sensor_rn_d39
sha256sum -c --quiet MANIFEST.sha256 && echo "paket utuh"
./tools/sensor/build_images.sh load
```

Output yang benar:

```
Loaded image: cicflowmeter:4.0
Loaded image: carpet-scorer:rn-d39
[images] cicflowmeter commit: 98a5ebad0df579cc8b43eedd3421b3ae87699901
[images] scorer rn_rf (D39) {'main': 0.5833, '0.5': 0.5}
```

Isi paket:

| Bagian | Isi |
|---|---|
| `images/` | Image Docker CICFlowMeter (dikunci ke commit `98a5ebad`) dan scorer (Python 3.12.9 + model) |
| `tools/sensor/run_sensor.sh` | Menjalankan sensor: `check`, `start`, `stop`, `status`, `logs` |
| `tools/sensor/sensor.env.example` | Contoh setelan |
| `tools/sensor/smoke_test.sh` | Uji instalasi |
| `models/` | Model RN dan deklarasinya |
| `src/`, `scripts/` | Kode scorer (sudah ada di dalam image, disertakan sebagai rujukan) |
| `docs/` | Panduan ini dan dokumen teknis |

Alternatif kalau VM punya internet dan tanpa file image: `./tools/sensor/build_images.sh` (tanpa `load`) membuild ulang kedua image dengan versi yang sama.

## 5. Konfigurasi

```bash
cp tools/sensor/sensor.env.example tools/sensor/sensor.env
nano tools/sensor/sensor.env
```

| Variabel | Nilai PNETLab | Untuk jaringan nyata | Boleh diubah? |
|---|---|---|---|
| `IFACE` | Interface dari langkah 3.4 | Interface yang menerima mirror/SPAN | **Wajib diisi** |
| `PREFIXES` | `"198.51.100. 203.0.113."` | Tiga oktet pertama tiap /24 yang dipantau, diakhiri titik, dipisah spasi | Ya |
| `BPF` | `"net 198.51.100.0/24 or net 203.0.113.0/24"` | Subnet yang sama dalam format tcpdump | Ya, harus cocok dengan `PREFIXES` |
| `ROTATE` | `300` | `300` | Tidak (D40) |
| `SNAPLEN` | `0` (paket penuh) | `0` | Tidak (D40) |
| `THRESHOLD` | `main` (0,5833) | `main` | Tidak (D40); kalau diubah, catat sebagai deviasi |
| `WORK` | `/var/lib/carpet-sensor` | Disk dengan ruang cukup | Ya |
| `CFM_HEAP` | `2g` | `4g` atau lebih untuk link ramai | Ya |
| `KEEP_PCAP` | `1` (pcap disimpan sebagai bukti) | `0` kalau disk terbatas | Ya |

Model hanya menilai /24. Untuk memantau blok yang lebih besar (misalnya /22), tuliskan keempat /24-nya satu per satu.

## 6. Uji instalasi

### 6.1 Smoke test (tanpa capture)

Smoke test me-replay data contoh (sesi C) lewat image dan membandingkannya dengan hasil di laptop peneliti.

```bash
./tools/sensor/smoke_test.sh
```

Harus berakhir:

```
  ok    cicflowmeter runs
  ok    batch: windows 84/84, alarms 22/22, max proba diff 3.3e-16
  ok    stream: windows 84/84, alarms 22/22, max proba diff 3.3e-16
[smoke] PASSED: images and model give the laptop's results
```

Kalau ada baris `FAIL`, kata `PASSED` tidak akan muncul. Jangan lanjut, dan kirim outputnya ke peneliti.

### 6.2 Pemeriksaan sensor

```bash
sudo ./tools/sensor/run_sensor.sh check
```

Contoh output yang benar:

```
[check] sensor preflight
  ok    tcpdump tcpdump version 4.99...
  ok    docker running
  ok    interface ens4
  ok    image cicflowmeter:4.0 (98a5ebad0df5)
  ok    image carpet-scorer:rn-d39
  ok    model rn_rf (D39) {'main': 0.5833, '0.5': 0.5}
  ok    host time zone UTC
  ok    clock synced by NTP
  ok    free disk 18 GB in /var/lib/carpet-sensor
  ok    available RAM 6 GB
[check] done
```

Semua harus `ok`. `WARN` pada zona waktu atau NTP harus diperbaiki dulu (langkah 3.3).

## 7. Menjalankan sensor

| Perintah | Fungsi |
|---|---|
| `sudo ./tools/sensor/run_sensor.sh start` | Menjalankan `check`, lalu tcpdump, konversi, dan monitor di background. Aman kalau SSH putus. |
| `sudo ./tools/sensor/run_sensor.sh status` | Status proses, jumlah pcap yang menunggu, jumlah CSV, sisa disk, jumlah jendela dan alarm |
| `sudo ./tools/sensor/run_sensor.sh logs` | Melihat monitor secara langsung (Ctrl+C untuk keluar; sensor tetap jalan) |
| `sudo ./tools/sensor/run_sensor.sh stop` | Mengonversi pcap terakhir, menilai jendela yang tersisa, lalu berhenti |

Urutan setelah `start`:
1. **0–5 menit:** belum ada CSV, karena pcap pertama baru ditutup setelah 300 detik.
2. **±5–8 menit:** penilaian pertama muncul. Beberapa menit pertama tertulis `WARM-UP`.
3. **Setelah pemanasan:** setiap ±5 menit muncul `[monitor] scored ...`, dan `[ALARM] ...` kalau ada carpet.

Lokasi data (`WORK`, default `/var/lib/carpet-sensor`):

| Folder | Isi |
|---|---|
| `pcap/` | Pcap yang sedang ditulis atau menunggu konversi |
| `pcap_done/` | Pcap yang sudah dikonversi (kalau `KEEP_PCAP=1`) |
| `pcap_failed/` | Pcap yang gagal dikonversi (lihat `logs/cfm_*.log`) |
| `flows/` | CSV flow dari CICFlowMeter |
| `out/live_alarms.csv` | **Hasil:** semua jendela yang dinilai, beserta alarmnya |
| `out/session_info.txt` | Jam start/stop, setelan, commit CICFlowMeter, id image |
| `logs/` | `tcpdump.log`, `converter.log`, `monitor.log`, `cfm_*.log` |

## 8. Membaca output

### Layar (`run_sensor.sh logs`)

```
[monitor] WARM-UP: 2 windows without baseline history (scored, no alarm); alarms possible in about 3 more minute(s)
[ALARM] 2026-12-20 10:21:00 UTC  198.51.100.0/24  p=0.91  dst=16 ratio=3.2 entropy=0.95 src=1 pkts=29920 history=True
[monitor] scored 2 windows up to 2026-12-20 10:21:00 UTC, 1 alarm, 0.60 ms/window, late flows dropped 0
```

| Bagian | Arti |
|---|---|
| `WARM-UP` | Riwayat /24 belum cukup. Jendela dinilai, tapi tidak boleh alarm. |
| `[ALARM] <jam>` | Awal menit (UTC) yang dinilai sebagai carpet bombing di /24 tersebut |
| `p` | Probabilitas carpet. Alarm kalau `p ≥ 0,5833` dan riwayat cukup. |
| `dst` | Jumlah host tujuan di /24 pada menit itu |
| `ratio` | `dst` dibanding kebiasaan /24 itu. Makin besar, makin tidak biasa. |
| `entropy` | Seberapa merata trafik terbagi ke host-host (0–1) |
| `src`, `pkts` | Jumlah sumber dan jumlah paket |
| `late flows dropped` | Flow yang datang terlambat dan dibuang. Normalnya 0. |

### `out/live_alarms.csv`

Satu baris per /24 per menit:

| Kolom | Arti |
|---|---|
| `time_utc`, `w` | Awal menit (teks UTC dan epoch) |
| `subnet` | /24 |
| `proba`, `alarm` | Probabilitas, dan 1 kalau alarm |
| `has_history` | False selama pemanasan |
| `n_unique_dst`, `n_unique_dst_ratio`, `dst_entropy_norm`, `n_unique_src`, `total_pkts`, `total_pkts_ratio`, `mean_pkts_per_dst`, `n_flows`, `udp_ratio` | Fitur utama di balik keputusan |
| `scored_at`, `ms_per_window` | Jam penilaian dan lama penilaian per jendela |

## 9. Batasan model saat dipasang

| Batasan | Dampak |
|---|---|
| Pemanasan 5 menit, juga setelah jeda tanpa trafik lebih dari 10 menit | Serangan di menit-menit itu tidak bisa memicu alarm |
| Baseline maksimal 60 menit | Serangan yang berlangsung lebih dari ±48 menit tanpa henti mulai dianggap "biasa" |
| Carpet dengan kurang dari 8 host di /24 yang ramai | Hanya terdeteksi ±54% (uji final RN) |
| Alarm palsu di trafik internet nyata | ±1% jendela, atau ±0,6 per /24 per jam (uji final RN di trafik backbone MAWI) |
| Sensor harus melihat seluruh /24 dua arah | Mirror parsial membuat fitur salah |
| Rotasi pcap memotong flow setiap 300 detik | Sama dengan kondisi data uji. Rotasi lain belum pernah diuji. |
| Model dilatih dari testbed PNETLab + trafik backbone MAWI | Di jaringan nyata yang berbeda, mulailah dengan **mode pantau**: catat alarm, jangan langsung blokir, dan kalibrasi ekspektasi selama 1–2 minggu |

## 10. Pemecahan masalah

| Gejala | Penyebab | Solusi |
|---|---|---|
| `check`: interface not found | `IFACE` salah | `ip -br link`, lalu ubah `sensor.env` |
| `check`: NTP not synced | Jam belum sinkron | `sudo timedatectl set-ntp true`, atau pakai server NTP lokal |
| `check`: image missing | Image belum dimuat | `./tools/sensor/build_images.sh load` |
| `smoke_test`: FAIL | Image rusak atau versi beda | Ulangi `load`. Kalau tetap gagal, kirim output ke peneliti. |
| `flows/` kosong setelah 10 menit | tcpdump tidak menangkap apa-apa | Cek `logs/tcpdump.log`, `ls pcap/`, dan `tcpdump -i <iface> -n -c 20` |
| CSV ada, tapi monitor tidak menilai | Trafik bukan ke prefix yang dipantau | Cek `PREFIXES` dan `BPF` |
| `pcap_failed/` terisi | CICFlowMeter kehabisan RAM | Turunkan `CFM_HEAP`, kirim `logs/cfm_*.log` |
| `late flows dropped` besar | Konversi tertinggal, atau urutan file kacau | Cek `status` (berapa pcap menunggu), lalu tambah CPU/RAM |
| Disk hampir penuh | Pcap disimpan | `KEEP_PCAP=0`, atau pindahkan `pcap_done/` |
| Tidak ada alarm saat serangan | Masih pemanasan, trafik serangan tidak lewat interface sensor, atau carpet terlalu kecil | Cek jam `start`, cek dengan tcpdump, cek `dst=` di log |
| Banyak alarm tanpa serangan | Pola trafik normal jaringan berbeda dari data latih | Jangan ubah ambang. Catat dan laporkan (lihat batasan di bagian 9). |

## 11. Ringkasan perintah

```bash
# persiapan (sekali)
sudo systemctl stop suricata && sudo systemctl disable suricata     # khusus VM IDS
sudo apt install -y tcpdump docker.io && sudo systemctl enable --now docker
sudo timedatectl set-timezone UTC && sudo timedatectl set-ntp true

# pasang (sekali)
tar xzf sensor_rn_d39.tar.gz && cd sensor_rn_d39
sha256sum -c --quiet MANIFEST.sha256
./tools/sensor/build_images.sh load
./tools/sensor/smoke_test.sh                                        # harus PASSED
cp tools/sensor/sensor.env.example tools/sensor/sensor.env && nano tools/sensor/sensor.env
sudo ./tools/sensor/run_sensor.sh check                             # semua ok

# operasi
sudo ./tools/sensor/run_sensor.sh start
sudo ./tools/sensor/run_sensor.sh status
sudo ./tools/sensor/run_sensor.sh logs
sudo ./tools/sensor/run_sensor.sh stop
# hasil: /var/lib/carpet-sensor/out/live_alarms.csv
```

Rujukan teknis: `docs/DEPLOY_SENSOR.md` (versi, paritas, keterbatasan) dan `IMPLEMENTATION.md` D39–D40 (model dan aturan live).
