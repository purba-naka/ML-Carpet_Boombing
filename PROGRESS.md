# PROGRESS.md

Ringkasan hasil pengerjaan dan langkah berikutnya, per 1 Desember 2026 (bagian 0). Bagian 1–5 di bawahnya adalah catatan per 19 November. Detail tiap keputusan ada di `IMPLEMENTATION.md`, rencana lengkap di `PLAN_DATASET.md` dan `PLAN_PIPELINE.md`. Pengingat soal data tes ada di `PLAN_DATASET.md` bagian 7.

## 0. Pembaruan 1 Desember 2026

- Sesi A masuk (`dataset/sesiA/`). 5 run carpet gagal dan dikeluarkan (D29: A-C04, A-C08, A-C10, A-C11, A-C12). A2 tidak diambil (D31).
- Bug diperbaiki: run dicocokkan ke jendela berdasarkan subnet dan waktu. Benign sulit diambil dari `benign_phases.csv` di kedua subnet (D30).
- PL-11 selesai pada S1 + A (`reports/experiments_spread_S1+A/`). RF CV: PR-AUC 0,996, FPR 0, recall 0,858. Aturan entropi: PR-AUC 0,907. Pada sesi A saja, RF 0,819 vs aturan 0,595. Carpet 4–8 target di sesi A (A-C01, A-C02, A-C03) tidak terdeteksi.
- PL-12 dideklarasikan dan dikunci (D32, `models/pl12_declaration.json`). Rehearsal lulus.
- Repo dirapikan (1 Des): ringkasan alur end-to-end di `README.md`. Data uji coba pindah ke `dataset/test_captures/`, skema capture ke `docs/capture_schema/`, README dan panduan lama ke `docs/archive/`, model tahap A ke `models/stage_a/`. Artefak S1-saja, artefak TA, dan cadangan `backup_s1_before_pl8` dihapus (bisa dibuat ulang).
- **Berikutnya:** sesi B ditangkap (benign_sched dengan log fase, jadwal benign ikut runner, cek setiap menit), divalidasi, lalu `CARPET_CAPTURES=S1,A,B` ingest, clean, label, split, features, `run_final.py --rehearse`, dan `--final` sekali.

## 1. Posisi sekarang dalam satu paragraf

Pipeline sudah selesai dijalankan sampai akhir di data lama S1 (tahap A), tapi S1 terlalu mudah: satu ambang pada `dst_entropy_norm` sudah mendapat PR-AUC 1.000, sama dengan RF dan XGBoost. Karena itu diambil data baru: sesi A untuk latih, sesi B untuk uji akhir. Skema capture kedua sesi sudah jadi. Kode pipeline sudah disiapkan dan diuji untuk data baru (PL-8, PL-9, PL-10, dan validator DS-8). Yang ditunggu sekarang adalah data sesi A dari teman yang menangkap.

## 2. Yang sudah selesai

### 2.1 Tahap A pada S1 (sampai 14 Nov)

| Hasil | Angka |
|---|---|
| Hold-out v1, RF | recall 0,811, precision 0,977, FPR 0,008 (sebelum `spread`) |
| Jendela `spread` jadi metode utama (D22) | jendela weak 64 menjadi 1, recall CV naik dari 0,860 ke 0,992 |
| Aturan satu ambang `dst_entropy_norm` | PR-AUC 1.000, sama dengan model |
| Hold-out v1 | sudah terbuka, **hangus**. `run_final.py --final` tidak boleh dijalankan lagi di S1 |

Kesimpulan: S1 tidak bisa membuktikan bahwa ML diperlukan. Laporan lengkap di `README.md` dan `reports/stage_a_findings.md`.

### 2.2 Data baru: perencanaan dan uji coba (15 sampai 19 Nov)

- Skema capture **sesi A versi 2** dan **sesi B** sudah jadi (PDF di luar repo: `Skema_Capture_Sesi_A_v2.pdf`, `Skema_Capture_Sesi_B.pdf`). Keduanya lulus semua syarat minimum `PLAN_DATASET.md` 3.4: 10 carpet, 6 focused, 4 benign sulit, semua vektor, sebaran skewed, latar wide/flash, dan subnet 2.
- **Tes 4 run** (`dataset2/`, tangkapan TA) menemukan enam masalah capture. Lima diperbaiki di skema v2 dan dicatat di `PLAN_DATASET.md` 7.1. Yang terbesar: sumber palsu acak per paket membuat flow 1 paket yang dibuang CICFlowMeter.
- **Retest TCP SYN** (`dataset_retest/`) membuktikan perbaikannya: kumpulan 100 IP tetap, 2.016 SYN, semuanya masuk CSV sebagai 224 flow.
- Batas testbed yang ditemukan dan masuk keterbatasan skripsi (`PLAN_DATASET.md` 7.3):
  - FortiGate berlisensi gratis hanya meloloskan sekitar 11 pps TCP SYN;
  - batas aman UDP sekitar 2000 pps;
  - host VPCS memantulkan UDP;
  - CICFlowMeter membuang flow 1 paket.

### 2.3 Keputusan baru yang disetujui

| ID | Isi |
|---|---|
| D25 | Hold-out v2 = seluruh sesi B. Data latih = S1 (termasuk hold-out v1) + sesi A |
| D26 | Subclass `benign_hard` untuk run benign sulit, label 0. CV tetap 5 fold; subclass yang grupnya kurang dari 5 tersebar ke fold berbeda |
| D27 | Ambang 0,5 untuk angka utama, ditambah titik operasi FPR paling banyak 1% dari prediksi CV, dikunci sebelum final |
| D28 | Serangan tak tercatat: lebih dari 50 flow **atau** lebih dari 300 paket penyerang per jendela |
| D10 (kode) | Duplikat persis sekarang benar-benar dibuang (TA punya 71 dari file pcap yang tumpang tindih) |

### 2.4 Kode pipeline untuk data baru

| Tugas | Isi | Bukti |
|---|---|---|
| PL-8 | Tangkapan didaftarkan di `config.CAPTURES` dan `config.CAPTURE_FILES`, lalu dipilih dengan `CARPET_CAPTURES`. Log lama (10 kolom) dan baru (17 kolom) dibaca ke format yang sama | S1 diulang: 9.767.850 baris masuk dan 9.758.984 bersih, sama persis |
| PL-9 | Penyerang dikenali untuk semua vektor (TCP SYN, NTP, port acak). `benign_hard`, run `TEST*`/`RETEST*`, faktor log per jendela (`run_*`, dilarang jadi fitur) | Label S1: 921 jendela identik baris demi baris |
| PL-10 | Hold-out berdasarkan tangkapan (`HOLDOUT_CAPTURES`). `table.trainval` menolak sesi B dan data tes TA. EDA tidak memuat sesi B | S1: 831 jendela, semua di data latih, setiap fold berisi 3 subclass |
| DS-8 | `scripts/validate_capture.py --capture X`, membaca data mentah saja | Di TA menemukan sendiri semua masalah yang dulu dicari manual |

Tes: 77 lulus. PL-8, PL-9, dan DS-8 sudah di-commit dan di-push (`90a84d6` di branch `experiment`). PL-10 belum di-commit.

## 3. Yang dikerjakan selanjutnya

### 3.1 Di sisi teman yang menangkap
1. Siapkan testbed sesuai skema v2 bagian 0:
   - subnet 1 minimal 64 host aktif;
   - trafik normal ke banyak host di kedua subnet;
   - runner otomatis yang menulis log.
2. Jalankan TEST1–TEST4 versi baru, lalu kirim log, CSV, pcap, file target, dan `CAPTURE_NOTES.md`.
3. Setelah TEST dinyatakan lulus, tangkap sesi A. Sesi B diambil di hari lain.
4. Jangan sampai ada file pcap yang tumpang tindih saat capture di-restart.

### 3.2 Saat data TEST baru datang
1. Daftarkan sebagai tangkapan uji-kode di `config.CAPTURES`, seperti TA.
2. Jalankan validator, lalu putuskan lulus atau perlu perbaikan testbed.

### 3.3 Saat data sesi A datang
1. Taruh di `dataset/sesiA/`:
   - `attack_log.csv`
   - `csv/sesiA_all.csv`
   - `targets/`
   - `CAPTURE_NOTES.md`
2. Isi `benign_sources` sesi A dari daftar IP klien normal di `CAPTURE_NOTES.md`, kalau ada klien di luar subnet korban.
3. Jalankan `PYTHONPATH=src .venv/Scripts/python.exe scripts/validate_capture.py --capture A`. Berhenti dan tanya kalau lebih dari 2 run gagal cek 4 atau 5, atau kalau cek 6 menemukan serangan tak tercatat.
4. Jalankan pipeline dengan `CARPET_CAPTURES=S1,A`: `run_ingest`, `run_clean`, `run_label`, `run_split`.
5. **PL-11, training ulang:** `run_eda`, `run_features`, `run_baselines`, `run_tune`, `run_ablation`, `run_robustness`, semuanya hanya di data latih. Tambahan:
   - recall per jumlah target, sebaran, vektor, latar, dan tangkapan;
   - FPR per jenis benign sulit;
   - titik operasi D27.

   **Titik cek utama:** apakah aturan satu ambang masih menyamai model? Kalau ya, berhenti dan bahas dulu.

### 3.4 Saat sesi B datang
1. Hanya validator yang boleh membaca datanya.
2. **PL-12:** tulis deklarasi model final di `IMPLEMENTATION.md` dan minta persetujuan. Jalankan `run_final.py --rehearse`, lalu `--final` **satu kali**. Setelah itu tidak ada penyetelan ulang.

### 3.5 Tahap C (setelah final)
- PL-13: uji alarm palsu di trafik nyata MAWI (butuh K7 dan P9).
- PL-14: CIC-DDoS2019, hanya kalau K6 disetujui pembimbing.
- PL-15: multi-window 5 dan 30 detik, kalau P10 = ya dan ada waktu.
- PL-16: bahan naskah, termasuk revisi Bab 3 dan daftar keterbatasan.

## 4. Keputusan yang masih terbuka

| ID | Pertanyaan | Catatan |
|---|---|---|
| P1 | `spread` sebagai metode jendela utama (menyimpang dari proposal 3.2.3.1) | Sudah dipakai (D22), **perlu persetujuan pembimbing** |
| K6 | CIC-DDoS2019 dikerjakan atau dikeluarkan dari ruang lingkup | **Perlu dibicarakan dengan pembimbing** |
| P2, P3, P4, P6 | Aturan tuning dan weak | Sudah disetujui sebagai D23 dan D24, tinggal dicentang di `PLAN_PIPELINE.md` |
| K1 sampai K5 | Dua sesi, nasib hold-out lama, batas carpet, benign sulit, subnet 2 | Sudah dijalankan lewat skema dan D25–D26, belum dicentang di `PLAN_DATASET.md` |
| K7, P9 | Trace MAWI dan saringan jendelanya | Dibutuhkan sebelum PL-13 |
| P10 | Ablation multi-window | Opsional |

## 5. Pekerjaan kecil yang tertunda

- Commit PL-10 dan file ini ke `experiment`.
- ~~`PIPELINE_GUIDE.md`~~ digantikan oleh `README.md` (1 Des), versi lama ada di `docs/archive/`.
- `PLAN_DATASET.md` bagian 3 masih memuat istilah lama: laju `interval_us`, `carpet-low/mid/stealth`, dan multi sebagai "IP acak". Yang berlaku sekarang adalah skema v2.
- Artefak split dan fitur S1 berstatus usang sejak PL-8. Semuanya dibuat ulang di PL-11.
- Cadangan `data/backup_s1_before_pl8/` (750 MB) boleh dihapus setelah PL-11.
- Perubahan di `experiment` belum digabung ke `main`.
