# Deteksi Carpet Bombing DDoS dengan Fitur Agregat per Subnet

Repo skripsi: mendeteksi serangan *carpet bombing* (DDoS yang menyebar ke banyak host dalam satu subnet) dari flow CICFlowMeter, memakai fitur agregat per **(subnet /24, jendela 60 detik)** ditambah ringkasan fitur flow, dengan Random Forest (model utama) dan XGBoost (pembanding).

Status per 1 Desember 2026: data latih S1 + sesi A sudah diproses, PL-11 (baseline, tuning, ablation, robustness) selesai, model final **sudah dideklarasikan dan dikunci (D32)**. Yang tersisa: sesi B ditangkap, lalu satu kali uji akhir.

Dokumen lain:

| File | Isi |
|---|---|
| `IMPLEMENTATION.md` | Semua keputusan desain (D1 sampai D32) dan log perubahannya. Sumber kebenaran untuk aturan |
| `PROGRESS.md` | Posisi pekerjaan dan langkah berikutnya |
| `PLAN_DATASET.md`, `PLAN_PIPELINE.md` | Rencana pengambilan data dan rencana pipeline (tugas DS-x, PL-x) |
| `AGENT.md` | Aturan kerja untuk agen AI di repo ini |
| `docs/capture_schema/` | Skema capture sesi A (v2) dan sesi B |
| `docs/archive/` | README dan panduan lama dari tahap A (S1 saja) |
| `dataset/sesiA/docs/` | Dokumen testbed dari rekan yang mengambil data (topologi, spesifikasi, jawaban ke dosen) |

---

## 1. Struktur repo

```
src/carpet/          kode inti (satu modul per tahap)
  config.py          semua konstanta, daftar tangkapan, fitur, keputusan D29-D31 (run gagal, dll.)
  io.py              baca CSV dan attack_log, tulis artefak parquet + metadata
  clean.py           buang duplikat, buang flow di luar subnet korban, kosongkan nilai mustahil
  windows.py         definisi jendela dan metode `spread`
  labeling.py        pelabelan per jendela
  split.py           hold-out per tangkapan dan fold CV per grup
  features.py        fitur agregat dan ringkasan flow per jendela
  table.py           tabel model (satu baris per jendela usable)
  models.py          RF, XGBoost, baseline satu ambang
  evaluate.py        CV per grup, metrik, bootstrap, permutasi
  tune.py            randomized search
scripts/             satu skrip per tahap (urutannya di bagian 3)
tests/               pytest, satu file per modul
dataset/             data mentah (tidak di git)
  csv/, pcaps/, Attack_log-*/   S1 (sesi 1-3, Nov)
  sesiA/             sesi A: csv/, attack_log.csv, targets/, benign_phases.csv, CAPTURE_NOTES.md, docs/
  test_captures/     TA, TB, TB_benign_retest: tangkapan uji coba testbed, hanya untuk cek kode
  archive_2026-10-16/   tangkapan percobaan awal, tidak dipakai pipeline
data/                artefak antara (parquet, dibuat ulang oleh skrip, tidak di git)
reports/             hasil: experiments_*, tables_*, figures_*, *_findings.md
models/              pl12_declaration.json (deklarasi final), final_pl12_*.joblib (setelah --final), stage_a/
```

Nama folder hasil mengikuti tangkapan aktif dan metode jendela. Dengan `CARPET_CAPTURES=S1,A` dan metode `spread`, hasil ada di `reports/experiments_spread_S1+A/`, `reports/tables_spread_S1+A/`, dan `data/processed_spread_S1+A/`.

---

## 2. Data

| Tangkapan | Waktu | Isi | Peran |
|---|---|---|---|
| **S1** | 2–3 Nov 2026, 3 sesi | 1 subnet korban, UDP/53, 14 carpet + 8 focused + benign | Latih |
| **A** | 30 Nov 2026, sekitar 8 jam | 2 subnet korban, 4 vektor (udp53, udp123, udp-rand, TCP SYN), 22 run: 12 carpet, 6 focused, 4 benign sulit | Latih (5 run carpet dikeluarkan, D29) |
| **B** | belum ditangkap | skema di `docs/capture_schema/` | **Hold-out**, dibuka sekali |
| TA, TB | 17 dan 28 Nov | uji coba testbed | Hanya cek kode dan validator, dilarang dipakai melatih |

Testbed: PNETLab. Penyerang Kali `192.168.1.65` (hping3), lewat R1 dan FortiGate ke subnet `198.51.100.0/24` (64 VPCS) dan `203.0.113.0/24` (ARP responder + server). Trafik normal dari klien `.190–.200` di kedua subnet. Capture `tcpdump` per 5 menit, flow dari **CICFlowMeter 4.0** (84 kolom, timeout 120 detik). Rincian testbed ada di `dataset/sesiA/docs/`.

Setiap tangkapan punya tiga bahan: CSV CICFlowMeter, `attack_log.csv` (satu baris per run: waktu mulai dan selesai dalam epoch UTC, subnet, jumlah target, vektor, sumber, sebaran, latar), dan file target per run. Sesi A juga punya `benign_phases.csv` (waktu fase benign sulit, D30).

---

## 3. Alur end-to-end

Semua perintah dijalankan dari root repo:

```bash
export PYTHONPATH=src CARPET_CAPTURES=S1,A          # tangkapan yang aktif
.venv/Scripts/python.exe scripts/<skrip>.py
```

```
validate_capture ─► ingest ─► clean ─► label ─► split ─► features ─► eda
                                                                     │
                     run_final (--rehearse, --final) ◄─ deklarasi ◄─ baselines ─► tune ─► ablation ─► robustness ─► pl11_analysis
```

### 3.0 Validasi tangkapan: `scripts/validate_capture.py --capture A`
Hanya membaca data mentah, tidak pernah hasil model. Keluaran: `reports/tables/capture_validation_<X>.csv`.

| Cek | Isi |
|---|---|
| 1–2 | Header 84 kolom sama dengan S1, jumlah baris, timestamp terbaca |
| 3 | Log: `run_id` unik, run tidak tumpang tindih, nilai kolom dikenal, jeda antar run minimal 180 detik |
| 4 | Per run serangan: flow pertama muncul paling lambat 5 detik setelah `start_ts`. **Coverage: setiap menit utuh berisi trafik serangan ke subnet target** |
| 5 | Host yang kena = jumlah target, semuanya ada di file target, protokol dan port sesuai log |
| 6 | Tidak ada serangan tak tercatat di luar run (aturan D28) |
| 7–8 | Setiap run minimal 10 jendela utuh, tidak ada menit capture yang kosong |
| 9 | Komposisi run memenuhi syarat `PLAN_DATASET.md` 3.4 |
| 10 | Trafik benign tidak mati 3 menit atau lebih di tiap subnet, dan blok benign murni 60 menit sebelum dan sesudah run |

Run yang gagal ditetapkan **dari hasil validator saja, sebelum melihat hasil model**, lalu dicatat di `config.FAILED_RUNS` beserta alasannya.

### 3.1 Ingest: `run_ingest.py`
CSV dibaca per potongan 500 ribu baris dengan skema tetap (fitur float64, port int32). Timestamp diubah ke epoch UTC (`ts`), lalu ditambah kolom `capture` dan `session`. Keluaran: `data/interim_<cap>/flows.parquet`.

### 3.2 Clean: `run_clean.py`
- Buang duplikat persis, termasuk antar potongan (pcap yang tumpang tindih saat restart).
- Buang flow yang tujuannya di luar subnet korban. Ini juga membuang artefak ARP CICFlowMeter (`8.6.0.1 → 8.0.6.4`).
- Nilai yang mustahil (negatif atau tak hingga, misalnya laju dengan durasi 0) dikosongkan. Flow-nya tetap dipakai.

Keluaran: `flows_clean.parquet`. Untuk S1 + A: 12.334.122 flow masuk, 12.324.942 flow bersih.

### 3.3 Pelabelan: `run_label.py`
Unit sampel adalah **(subnet /24, jendela 60 detik)**.

1. **Jendela, metode `spread` (D22).** Flow yang melewati batas menit dipotong per jendela. Paket dan byte dibagi sebanding dengan lama flow di tiap jendela, dengan total tetap sama. Metode proposal (`start`, flow masuk utuh ke menit mulainya) tetap ada sebagai pembanding lewat `CARPET_WINDOW_ASSIGNMENT=start`.
2. **Trafik penyerang** = sumber `192.168.1.65` atau IP di luar subnet korban yang bukan sumber benign terdaftar (pool palsu `100.64.0.0/10`). Hanya dipakai untuk aturan label dan cek, **dilarang jadi fitur**.
3. **Mencocokkan jendela dengan run** berdasarkan **waktu dan subnet**. Benign sulit sesi A diambil dari `benign_phases.csv`, berlaku di kedua subnet (D30). Kalau fase benign tumpang tindih dengan serangan, serangan yang menang.
4. **Status.** Aturan pertama yang cocok yang dipakai:

| Urutan | Kondisi | Status |
|---|---|---|
| 1 | Beririsan dengan run uji coba | `exclude_test` |
| 2 | Bagian dari run gagal (D29) | `exclude_failed` |
| 3 | Hanya sebagian beririsan dengan run | `exclude_boundary` |
| 4 | Di dalam run serangan tapi tanpa flow penyerang | `ok_weak` (tetap dipakai) |
| 5 | Di dalam run | `ok` |
| 6 | Zona serangan tak tercatat (lebih dari 50 flow atau 300 paket penyerang di luar run) | `exclude_unlogged` |
| 7 | Dalam ±60 detik dari tepi run | `exclude_boundary` |
| – | Selain itu | `ok` (benign) |

5. **Subclass dan label:** `carpet` → **1**. `focused`, `benign_hard`, dan `benign` → 0. Label diambil dari log skenario (provenance), **tidak pernah** dari nilai fitur (D5).
6. **Pemeriksaan otomatis** (pipeline berhenti kalau gagal): tidak ada kunci ganda, label sama dengan subclass carpet, setiap run minimal 10 jendela usable, dan tidak ada jendela benign usable yang berisi trafik penyerang.

Hasil S1 + A: 1.569 jendela usable, terdiri dari 269 carpet (S1 186, A 83), 183 focused, 1.035 benign, dan 82 benign sulit.

### 3.4 Split: `run_split.py`
- **Hold-out per tangkapan** (`HOLDOUT_CAPTURES = ("B",)`, D25). Seluruh sesi B hanya dipakai untuk uji akhir.
- **CV 5 fold per grup** (`StratifiedGroupKFold`). Grup = run, atau blok benign 30 menit. Jendela dari satu run tidak pernah muncul di dua fold, karena jendela yang bertetangga hampir identik. Stratifikasi per subclass (D17, D26).

### 3.5 Fitur: `run_features.py`
**12 fitur agregat** per jendela (volume = paket, D13):

| Kelompok | Fitur |
|---|---|
| Jumlah tujuan | `n_unique_dst`, `n_src_dst_pairs`, `mean_pkts_per_dst` |
| Sebaran tujuan | `dst_entropy` (Shannon atas paket per tujuan), `dst_entropy_norm`, `concentration_ratio` (maks/total) |
| Volume | `total_pkts`, `total_bytes`, `max_pkts_per_dst`, `n_flows` |
| Sumber | `n_unique_src` |
| Protokol | `udp_ratio` |

**33 fitur ringkasan flow** (D15): rata-rata, simpangan baku, dan maksimum per jendela dari 11 kolom CICFlowMeter (durasi, panjang paket, IAT, laju, header, Down/Up). Kolom dipilih berdasarkan effect size EDA, tanpa kolom yang berkorelasi lebih dari 0,9 dengan kolom lain. Dengan `spread`, nilai kolom flow disalin utuh ke setiap potongan, dan hanya volume yang dibagi.

Set utama `agg_flow` = 12 + 33 = 45 fitur. Kolom identitas, label, dan faktor run tercantum di `FORBIDDEN_FEATURES` dan ditolak otomatis kalau diminta sebagai fitur.

### 3.6 EDA: `run_eda.py`
Kualitas data, keseimbangan kelas per grup, timeline, sebaran fitur per subclass, dan effect size kolom flow. Keluaran: `reports/figures_*`, `reports/tables_*`.

### 3.7 Baseline: `run_baselines.py`
CV dengan parameter default: model `all_negative`, **aturan satu ambang** (`dst_entropy_norm`, `n_unique_dst`), RF, dan XGB pada set `agg` dan `agg_flow`. Ditambah alarm kebocoran: label latih diacak, dan hasil harus jatuh ke tingkat acak.

### 3.8 Tuning: `run_tune.py`
Randomized search dengan 30 kombinasi per model (ruang parameter sesuai proposal 3.2.4.4, `TUNE_SPACE`). Skor = PR-AUC CV. Pemilihan: model paling sederhana yang skornya masih dalam satu standard error dari skor terbaik (D23). `scale_pos_weight` XGB dihitung dari fold latih, tidak disetel. Keluaran: `phase8_tuning/chosen_params.json`.

### 3.9 Ablation: `run_ablation.py`
`agg_flow` dikurangi satu kelompok fitur setiap kali: tanpa jumlah tujuan dan volume (sesuai proposal), tanpa entropi, tanpa sebaran, tanpa sumber, tanpa protokol, flow saja, dan agregat saja. Ditambah kolom artefak testbed (Bwd, flag TCP) untuk menguji jalan pintas (D19).

### 3.10 Robustness: `run_robustness.py`
Permutasi fitur per kelompok, stabilitas 5 seed, dan bootstrap per run untuk selang kepercayaan.

### 3.11 Analisis PL-11: `run_pl11_analysis.py`
Metrik per tangkapan, recall per kondisi run (jumlah target, vektor, sumber, sebaran, latar, subnet; faktor run hanya untuk memotong hasil), FPR per jenis negatif, uji silang antar tangkapan (latih S1 uji A, dan sebaliknya), median fitur carpet yang lolos, dan **titik operasi D27** (ambang tertinggi dengan FPR CV ≤ 1%).

### 3.12 Deklarasi final (D32): `models/pl12_declaration.json`
Dikunci sebelum sesi B ada:
- **RF utama**: 100 pohon, `max_depth` 6, `min_samples_split` 5, `min_samples_leaf` 2, `max_features` sqrt, `class_weight` balanced.
- **XGB pembanding**: 100 pohon, `max_depth` 3, `learning_rate` 0,03, `subsample` 0,85, `colsample_bytree` 0,7, `gamma` 0,5, `reg_lambda` 0,5.
- Fitur `agg_flow`, jendela weak ikut dilatih, seed 42, data latih S1 + A.
- Ambang 0,5 untuk angka utama, ditambah ambang D27: **RF 0,379**, **XGB 0,413**.

### 3.13 Uji akhir: `run_final.py`
- `--train-only` (dengan `CARPET_CAPTURES=S1,A`): latih RF dan XGB sesuai deklarasi di seluruh S1 + A, lalu simpan ke `models/final_pl12_rf.joblib` dan `final_pl12_xgb.joblib`. Sesi B tidak dibaca. Model ini sama dengan yang nanti dilatih `--final` (deterministik; RF hanya berbeda sekitar 1e-16 karena pembulatan paralel, keputusan 0/1 sama). Isi file: `model` (pipeline imputer + classifier), `features` (45 kolom berurutan), `threshold` 0,5, `d27_threshold`, dan metadata data latih.
- `--rehearse`: jalur kode yang sama, tapi fold 0 dipakai sebagai hold-out tiruan. Untuk menemukan bug tanpa membuang hold-out.
- `--final`: latih di seluruh S1 + A, uji di sesi B **satu kali**. Hanya membaca deklarasi. Menolak dijalankan kalau hasil final sudah ada, atau kalau tangkapan aktif bukan `S1,A,B`. Keluaran:
  - metrik di ambang 0,5 dan D27 untuk RF, XGB, dan aturan satu ambang di baris uji yang sama;
  - confusion matrix, kurva ROC dan PR;
  - recall per kondisi, termasuk kondisi yang tidak ada di data latih (D31);
  - FPR per jenis negatif;
  - bootstrap per run;
  - model tersimpan di `models/final_pl12_*.joblib`.

Langkah saat sesi B masuk: taruh di `dataset/sesiB/`, jalankan validator dan tetapkan run gagal, lalu dengan `CARPET_CAPTURES=S1,A,B` jalankan ingest, clean, label, split, features, `run_final.py --rehearse`, dan `run_final.py --final`. Perkiraan waktu 30 menit sampai 1 jam.

### Tes
```bash
PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q
```

---

## 4. Hasil sejauh ini (CV pada S1 + A, belum hold-out)

| Model | Recall | Precision | FPR | PR-AUC |
|---|---|---|---|---|
| Aturan `dst_entropy_norm` | 0,830 | 0,882 | 0,022 | 0,907 |
| **RF `agg_flow` (tuned)** | 0,858 | 1,000 | 0,000 | **0,996** |
| XGB `agg_flow` (tuned) | 0,858 | 0,979 | 0,005 | 0,991 |
| RF fitur flow saja | 0,769 | 0,808 | 0,054 | 0,835 |

- Pada **S1 saja**, aturan satu ambang menyamai model (PR-AUC 1,000). Pada **sesi A**, model unggul jelas: PR-AUC 0,82 vs 0,60, FPR 0 vs 4%.
- **FPR 0** pada semua jenis negatif, termasuk benign sulit (wide 40 host, flash, sweep) dan focused.
- **Lolos:** carpet 4–8 target di sesi A (A-C01, A-C02, A-C03), dengan recall sesi A 0,566. Fiturnya mirip focused: paket per tujuan tinggi, dan jumlah tujuan sekitar 20 karena ada trafik latar. Carpet dengan 16 target atau lebih terdeteksi semua.
- **Kelompok sebaran tujuan** (entropi dan rasio konsentrasi) adalah fitur paling penting: kalau diacak, PR-AUC turun sekitar 0,52.
- **Uji silang:** latih S1 uji A → RF FPR 1,4%, XGB FPR 42%. Latih A uji S1 → recall 0,995. Ini alasan RF dipakai sebagai model utama.
- **Titik operasi D27 (RF ambang 0,379):** recall 0,874 dengan FPR 1%.

Angka lengkap ada di `reports/experiments_spread_S1+A/`.

---

## 5. Keterbatasan data yang diketahui

- 5 run carpet sesi A gagal dan dikeluarkan (D29). Tidak ditangkap ulang (D31). Akibatnya tidak ada carpet udp-rand, tidak ada carpet 12 target, tidak ada latar flash pada carpet, dan carpet di subnet 2 hanya TCP SYN.
- Waktu benign sulit sesi A direkonstruksi dari konsol dan dari batas burst trafik klien (D30). Sweep tidak terlihat beda dari latar. Kedua run wide sama-sama 40 host.
- FortiGate gratis membatasi TCP SYN (sekitar 11 pps). Subnet 2 hanya satu arah. Tidak ada server NTP. Lab airgap.
- `spread` menganggap paket tersebar merata sepanjang durasi flow (CSV tidak menyimpan waktu per paket).
- Deteksi live: CICFlowMeter baru mengeluarkan flow setelah flow selesai atau setelah timeout 120 detik, jadi latensi bisa mencapai sekitar 3 menit, bukan 60 detik.

---

## 6. Yang berubah dari proposal skripsi (Final Report Pre Thesis, Bab 3)

| Subbab proposal | Proposal | Implementasi | Keputusan | Status |
|---|---|---|---|---|
| 3.2.3.1 Window | Flow masuk window **berdasarkan waktu mulainya** | Metode **`spread`**: flow dibagi ke setiap window yang dilaluinya. `start` sebagai pembanding. Menit serangan yang tampak kosong turun dari 64 ke 1, recall CV S1 naik dari 0,860 ke 0,992 | D21, D22 | **Perlu persetujuan pembimbing** |
| 3.2.1, 3.2.2.4, 3.2.4.2 Sumber data | CIC-DDoS2019 (direkonstruksi ala DoLLM) + PNETLab untuk latih, MAWI/MAWILab untuk uji robustness eksternal | **Branch `thesis-scope`: sesuai proposal.** CIC 01-12 direkonstruksi + PNETLab S1+A untuk latih, uji CIC (20% menit akhir per vektor), PNETLab B+C, MAWI 7 hari baru. Branch `experiment` (D32) tetap PNETLab saja | DT1–DT19 | Selesai di `thesis-scope` |
| 3.2.2.4 Kelas negatif | Benign + DDoS single-target | Ditambah **benign sulit** (wide 20–60 host, flash, sweep) supaya model tidak belajar "banyak tujuan = carpet" | D26, D30 | Berjalan |
| 3.2.2.4 Pelabelan PNETLab | Berdasarkan waktu dan host skenario | Berdasarkan waktu **dan subnet** dari log. Ditambah aturan pengecualian: batas run, uji coba, serangan tak tercatat, run gagal | D4, D28, D29 | Berjalan |
| 3.2.2.5 Ketidakseimbangan kelas | Pembobotan kelas, mempertimbangkan SMOTE atau undersampling | **Pembobotan kelas saja** (`class_weight`, `scale_pos_weight` dari fold latih). Tanpa resampling | – | Berjalan |
| 3.2.3.2 Fitur agregat | Volume "paket atau byte" | Entropi dan konsentrasi dari **paket**. Ditambah `dst_entropy_norm` dan `n_flows` | D13, D14 | Berjalan |
| 3.2.4.1 Fitur flow + agregat | Gabungan fitur flow dan agregat (caranya tidak dijelaskan) | Fitur flow diringkas menjadi **rata-rata, simpangan baku, dan maksimum per window** dari 11 kolom terpilih | D15 | Perlu ditulis di Bab 3 |
| 3.2.4.3 Split | Split acak terstratifikasi 80:20 atau 70:30, stratified k-fold 5 atau 10 | **Hold-out per sesi** (sesi B) dan **CV 5 fold per grup** (run atau blok 30 menit), distratifikasi per subclass. Split acak akan bocor karena jendela yang bertetangga hampir identik | D12 → D25, D17 | Berjalan. Di `thesis-scope` split acak versi PDF dilaporkan sebagai pembanding (CV recall 0,993 vs 0,954 grouped) |
| 3.2.4.4 Tuning | Grid atau randomized search, termasuk `scale_pos_weight` | Randomized search 30 kombinasi, pemilihan dengan aturan satu standard error, `scale_pos_weight` tidak disetel | D23 | Berjalan |
| 3.2.5 Metrik | Accuracy, precision, recall, F1, confusion matrix, ROC-AUC, FPR, waktu inferensi, feature importance | Semua itu, ditambah **PR-AUC** (skor utama tuning) dan **titik operasi FPR ≤ 1%** (D27). Ditambah pembanding **aturan satu ambang** di setiap evaluasi | D27 | Berjalan |
| 3.2.2.4 Ablation | Tanpa jumlah tujuan unik dan volume | Sudah dijalankan, ditambah ablation tanpa entropi, sebaran, sumber, protokol, flow saja, dan kolom artefak | D19 | Selesai |
| 3.2.3.1 Window 5 dan 30 detik | Opsional sebagai ablation | Belum dikerjakan | P10 | Opsional |
| 3.2.6 Testbed | Satu subnet, satu korban, IDS di jalur | Dua subnet (64 VPCS + ARP responder), R1 + FortiGate, server dan klien benign Tiny Core, capture di bridge `vnet7_3`. SIEM, ML engine live, dan Suricata belum dibangun | – | Perlu ditulis ulang (bahan di `dataset/sesiA/docs/`) |


### 6.1 Hasil branch `thesis-scope` (CIC rekonstruksi + PNETLab, uji sekali 2026-12-13)

Rencana dan keputusan: `PLAN_THESIS_SCOPE.md`, `IMPLEMENTATION.md` DT1–DT19. Ringkasan: `reports/thesis_scope/summary.md`.

| Data uji | Model | Recall | Precision | FPR | PR-AUC |
|---|---|---|---|---|---|
| CIC rekonstruksi (296 window, 148 carpet) | RF (utama) | 0,966 | 0,993 | 0,007 | 0,997 |
| PNETLab B+C (836 window, 109 carpet) | RF | 1,000 | 0,932 | 0,011 | 0,994 |
| MAWI 7 hari baru (2.176 window) | RF | – | – | 0,301 | – |

- Rekonstruksi CIC: satu menit serangan single-target dipetakan ke N = 4–128 host (uniform dan Zipf). Negatif = focused dari vektor sama, benign, benign sulit. Latar dari benign PNETLab S1+A, tidak pernah MAWI. Label dari desain.
- Ablation PDF (tanpa `n_unique_dst` dan volume): CV PR-AUC 0,993. Fitur terpenting: entropi dan rasio konsentrasi.
- CIC saja → PNETLab: recall 0,29. PNETLab saja → CIC: FPR 0,24. Kedua sumber saling melengkapi, rekonstruksi tidak menggantikan testbed.
- Perbandingan adil di 7 hari MAWI yang sama (diagnostik): RF D32 39,2% alarm, RF baru 30,1%. Turun di 5 dari 7 hari, tetapi masih tinggi.
- Diagnostik overfitting (`reports/thesis_scope/overfit/summary.md`): skor uji ≥ CV, learning curve naik, tidak ada kurva U, permutasi p = 0,032. Batasnya generalisasi ke vektor/capture baru (recall 0,849) dan MAWI.
- Catatan: B+C sudah pernah dibuka untuk D32. Interval recall uji CIC 0,917–1,000 (6 grup).
