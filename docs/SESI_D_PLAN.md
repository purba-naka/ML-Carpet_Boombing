# Rencana Sesi D: uji live model RN (D40)

Tujuan: menjalankan model RN yang beku secara live di PNETLab, lalu menilainya dari jadwal serangan. Ini **evaluasi tambahan**, bukan pengganti uji final RN, dan model tidak diubah.

## Aturan jadwal (akibat D40)

| Aturan | Nilai | Alasan |
|---|---|---|
| Benign murni sebelum serangan pertama | **≥ 15 menit** setelah `run_sensor.sh start` | Pemanasan baseline 5 menit, ditambah ruang untuk mengukur alarm palsu |
| Durasi run | **12 menit**, mulai di detik 0 sebuah menit | Sama dengan sesi A dan B (≥ 10 jendela penuh) |
| Jeda antar run | **≥ 4 menit** | Timeout flow 120 s + penyangga 60 s, plus baseline kembali normal |
| Benign murni setelah run terakhir | ≥ 15 menit | Mengukur alarm palsu dan membiarkan monitor merilis jendela terakhir |
| Jangan ada jeda tanpa trafik > 10 menit | – | Jeda itu memulai segmen baru dan pemanasan ulang |
| Trafik benign latar | Hidup terus di kedua subnet | Baseline per subnet butuh latar yang realistis |
| Jam | Kali (penyerang), node benign, dan sensor sinkron NTP; `start_ts`/`end_ts` di log dalam epoch UTC | Label berasal dari jadwal |

## Isi run yang disarankan

Usulannya memakai skenario yang sama dengan sesi A/B, ditambah kondisi yang belum pernah diuji live:

| Jenis | Isi |
|---|---|
| Carpet | 6–8 run: target 6, 8, 12, 16, 32, 64; UDP 53/123; satu sumber dan multi-sumber; uniform dan skewed; satu run di subnet 2 (UDP) |
| Focused | 3–4 run: 1–3 target, laju tinggi |
| Benign berat | 2 run: wide dan sweep |

Format `attack_log.csv` sama dengan sesi B (kolom `run_id, scenario, subnet, dst, start_ts, end_ts, ...`, `capture = D`). Run dinamai `D-C01`, `D-F01`, `D-W01`, dan seterusnya.

## Urutan kerja

0. Suricata dimatikan (`sudo systemctl stop suricata`, dan `disable` selama uji). **Pcap sesi A dan B dicadangkan ke laptop sebelum VM dikosongkan.**
1. `./tools/sensor/smoke_test.sh` harus PASSED, lalu `sudo ./tools/sensor/run_sensor.sh check`: semua harus `ok`, terutama interface, NTP, dan disk.
1b. Uji coba singkat dulu: start, benign 15 menit, 1–2 run carpet, stop, `eval_live.py`. Hasil uji coba ini bukan bagian sesi D.
2. `sudo ./tools/sensor/run_sensor.sh start`, lalu catat jamnya. Benign berjalan ≥ 15 menit.
3. Jalankan jadwal serangan (`run_sesiD.sh` milik teman), yang menulis `attack_log.csv`.
4. Selama berjalan: `run_sensor.sh status` dan `run_sensor.sh logs`. Jangan mengubah ambang atau setelan; kalau terpaksa, catat sebagai deviasi (D40).
5. Setelah benign penutup selesai: `sudo ./tools/sensor/run_sensor.sh stop`.
6. **Sebelum melihat hasil alarm:** jalankan validator capture terhadap `pcap_done/` + `attack_log.csv` untuk menetapkan run gagal, dengan aturan yang sama seperti D29/D33.
7. Evaluasi:
   ```
   PYTHONPATH=src python scripts/eval_live.py --alarms <WORK>/out/live_alarms.csv \
       --log attack_log.csv [--failed D-Cxx ...] --out reports/realnet/live_sesiD
   ```
   Hasilnya:
   - recall jendela dan run carpet;
   - waktu sampai alarm pertama, baik menurut waktu trafik maupun waktu alarm benar-benar muncul;
   - alarm pada focused, benign berat, dan benign;
   - alarm per /24 per jam;
   - jendela carpet yang hilang karena pemanasan.
8. Salin `<WORK>/out/` (`live_alarms.csv`, `session_info.txt`), `attack_log.csv`, dan `pcap_done/` ke laptop sebagai bukti.
