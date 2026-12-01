# Panduan Repo: Pipeline End to End

Dokumen ini untuk **memahami** repo: data masuk dari mana, diolah di file mana, keluar jadi apa.
Aturan dan keputusan tetap ada di `AGENT.md` dan `IMPLEMENTATION.md`. File ini hanya peta.

Branch: `experiment`. Metode window utama: `spread` (D22).

---

## 1. Gambaran besar dalam satu kalimat

Jutaan **flow** CICFlowMeter dipotong menjadi baris **(subnet /24 tujuan, window 60 detik)**. Tiap baris diberi label dari
`attack_log.csv`, lalu dihitung fiturnya. Random Forest (model utama) dan XGBoost (pembanding) dilatih untuk menebak:
window ini carpet bombing (1) atau bukan (0).

```
CSV mentah (3 sesi, 9,7 juta flow)
   │  run_ingest.py        → tipe data, timestamp → epoch
   ▼
data/interim/flows.parquet
   │  run_clean.py         → buang flow di luar subnet korban, kosongkan nilai mustahil
   ▼
data/interim/flows_clean.parquet
   │  run_label.py         → flow → window (subnet, w), label dari attack_log
   ▼
data/processed_spread/windows_labeled.parquet
   │  run_split.py         → hold-out + 5 fold CV, per group (run)
   ▼
data/processed_spread/split.parquet
   │  run_features.py      → 12 fitur agregat + 33 fitur flow (+ fitur artefak)
   ▼
data/processed_spread/features_{agg,flow,artifact}.parquet
   │  table.load_table()   → gabung semua jadi satu tabel model
   ▼
run_eda → run_baselines → run_tune → run_ablation → run_robustness → run_latency → run_final
   ▼
reports/experiments_spread/…   reports/tables_spread/…   models/*.joblib
```

```mermaid
flowchart TD
  A[dataset/csv sesi1-3] -->|run_ingest| B[flows.parquet]
  B -->|run_clean| C[flows_clean.parquet]
  L[attack_log.csv] --> D
  C -->|run_label + windows.assign| D[windows_labeled.parquet]
  D -->|run_split| E[split.parquet]
  C -->|run_features| F[features_agg / flow / artifact]
  D & E & F -->|table.load_table| T[tabel model]
  T --> G[run_eda]
  T --> H[run_baselines]
  T --> I[run_tune]
  I -->|chosen_params.json| J[run_ablation]
  I --> K[run_robustness]
  I --> M[run_latency]
  I --> N[run_final --rehearse]
```

---

## 2. Istilah wajib

| Istilah | Arti |
|---|---|
| **flow** | Satu baris CICFlowMeter: satu percakapan src→dst, punya ~80 kolom statistik. |
| **window** | Satu baris model = (subnet /24 tujuan, `w`). `w` = awal menit dalam epoch detik, kelipatan 60. |
| **`start` vs `spread`** | Cara memasukkan flow ke window. `start` (PDF 3.2.3.1): flow masuk window tempat ia mulai. `spread` (D22, utama): flow panjang dipotong ke semua window yang ia sentuh, paket/byte dibagi per detik. |
| **run** | Satu serangan tercatat di `attack_log.csv` (C1..C14 carpet, F1..F8 focused, TEST). |
| **group** | Unit split. Window serangan → `run_id`. Window benign → blok 30 menit (`B<n>`). Satu group tidak pernah terbelah ke dua fold. |
| **subclass** | `carpet`, `focused`, `benign`, `unlogged`. Label = 1 hanya untuk `carpet`. |
| **status** | `ok`, `ok_weak` (window serangan tanpa flow penyerang), `exclude_*` (dibuang). Yang dipakai hanya `ok` + `ok_weak`. |
| **trainval / holdout** | Hold-out v1 = C9–C12, F2, F6 + 20% blok benign. **Sudah terbakar**, tidak boleh dipakai lagi. |
| **artifact (meta.json)** | Setiap parquet punya `.meta.json` berisi nilai config saat dibuat. Config berubah → file ditolak (stale). |

---

## 3. Struktur folder

```
skripsyit_part2/
├── AGENT.md               aturan keras untuk AI agent (baca dulu)
├── IMPLEMENTATION.md      rencana fase, keputusan D1–D24, status, change log
├── PLAN_DATASET.md        rencana capture baru (sesi A/B), tugas DS-1..DS-10
├── PLAN_PIPELINE.md       rencana perbaikan pipeline, tahap A/B/C, PL-1..PL-16
├── PIPELINE_GUIDE.md      (file ini)
├── README.md              ringkasan hasil (masih angka v1)
├── pyproject.toml         pytest: pythonpath=src, testpaths=tests
├── requirements.txt       versi library terkunci
├── src/carpet/            LIBRARY: semua logika
├── scripts/               PROGRAM: satu file = satu fase, panggil library
├── tests/                 pytest untuk library
├── data/                  hasil olahan (TIDAK di git)
│   ├── interim/           flows.parquet, flows_clean.parquet (dipakai start & spread)
│   ├── processed/         window/fitur versi `start`
│   └── processed_spread/  window/fitur versi `spread` (utama)
├── reports/               temuan .md, tabel .csv, gambar, eksperimen
├── models/                final_rf.joblib, final_xgb.joblib (v1)
└── dataset/, flows_csv-*/, pcap_dataset-*/, PDF   DATA MENTAH — read only
```

Prinsip: **`src/` berisi logika yang dites, `scripts/` hanya merangkai.** Semua konstanta ada di `config.py`;
tidak ada file lain yang mengetik ulang angka/path.

---

## 4. Library `src/carpet/` — file per file

### `config.py` — satu sumber kebenaran
- **Path**: `RAW_FLOW_CSVS`, `ATTACK_LOG`, `INTERIM`, `PROCESSED`, `EXPERIMENTS`, `FIGURES`, `TABLES`, `MODELS`.
  Untuk `spread`, folder berakhiran `_spread`. Untuk `start`, folder polos.
- **`WINDOW_ASSIGNMENT`**: dibaca dari env `CARPET_WINDOW_ASSIGNMENT`, default `spread`.
- **Konstanta testbed**: `VICTIM_PREFIX=198.51.100.`, `ATTACKER_IP=192.168.1.65`, `BENIGN_SRC_EXTRA=8.6.0.1`, `DNS_PORT`, `UDP=17`.
- **Aturan label**: `UNLOGGED_MIN_FLOWS=50`, `UNLOGGED_GAP_SECONDS=300`, `BOUNDARY_BUFFER_SECONDS=60`,
  `BENIGN_BLOCK_SECONDS=1800`, `NEAR_ATTACK_SECONDS=600`, `MIN_USABLE_WINDOWS_PER_RUN=10`.
- **Split**: `SEED=42`, `HOLDOUT_RUNS`, `HOLDOUT_BENIGN_FRACTION=0.2`, `CV_FOLDS=5`.
- **Tuning**: `TUNE_COMBINATIONS=30`, `TUNE_SPACE` (parameter RF/XGB dari PDF 3.2.4.4), `TUNE_SETS=("agg","agg_flow")`.
- **`WEAK_IN_TRAIN_SETTINGS`**: `start` → latih dengan dan tanpa weak; `spread` → hanya dengan (tinggal 1 weak window).
- **Fitur**:
  - `AGG_FEATURES` (12): `n_unique_dst, dst_entropy, dst_entropy_norm, concentration_ratio, total_pkts, total_bytes, mean_pkts_per_dst, max_pkts_per_dst, n_unique_src, n_src_dst_pairs, udp_ratio, n_flows`.
  - `FLOW_SUMMARY_COLUMNS` (11 kolom CICFlowMeter) × `FLOW_STATS` (mean/std/max) = `FLOW_FEATURES` (33).
  - `ARTIFACT_FLOW_FEATURES`: kolom Bwd/flag TCP, sengaja **tidak** dipakai, hanya untuk uji ablation.
  - `FEATURE_GROUPS`: dst_spread, dst_count, volume, source, protocol, flow. Dipakai ablation dan permutation per grup.
  - `FEATURE_SETS`: semua kombinasi (agg, flow, agg_flow, agg_flow_no_*, …).
- **`FORBIDDEN_FEATURES`**: kolom yang tidak boleh masuk model (label, id, IP, port, waktu). Dicek saat import.
- **Enum** `Status`, `Subclass`; `USABLE_STATUSES = {ok, ok_weak}`.
- **`snapshot()`**: kumpulkan semua konstanta HURUF_BESAR → dicatat di `.meta.json`.

### `io.py` — baca/tulis data
- `iter_raw_flows`, `raw_header`, `raw_dtypes`, `type_flows`: baca CSV mentah per chunk 500 ribu baris, semua fitur float64, `Timestamp` teks → `ts` epoch, tambah `session`.
- `read_attack_log()`: baca `attack_log.csv`, cek kolom, run_id unik, `end_ts > start_ts`.
- `write_parquet_stream`: tulis parquet per chunk ke `.tmp`, rename di akhir (file setengah jadi tidak pernah tampak selesai).
- `write_artifact` / `write_meta`: tulis parquet + `.meta.json` (script, waktu, kolom, nilai config termasuk warisan input).
- `read_artifact` / `iter_artifact`: baca parquet **setelah** cek stale. Config berubah → `RuntimeError`, suruh jalankan ulang tahapnya.

### `clean.py` — pembersihan flow
- `feature_columns`: semua kolom kecuali id (`Flow ID`, IP, port, protocol, ts, session).
- `clean_chunk`: buang flow yang tujuannya di luar `198.51.100.0/24`. Nilai `inf` atau negatif → NaN (sel saja, flow tetap ada agar total paket window tidak menyusut). NaN nanti diisi median **di dalam fold train**.

### `windows.py` — definisi window (dipakai label DAN fitur)
- `KEY = ["subnet","w"]`.
- `window_keys(flows)`: subnet = 3 oktet pertama `Dst IP` + `.0/24`; `w = ts // 60 * 60`.
- `spread_flows(flows)`: tiap flow dipecah jadi potongan per window yang disentuh (maks 4; CICFlowMeter timeout 120 s → maks 3). `Total Fwd Packet` dan `Total Length of Fwd Packet` dibagi sesuai detik di tiap window (`_split_integer` → jumlah potongan = total asli, tepat). Kolom lain disalin utuh.
- `assign(flows, split)`: `start` → flow apa adanya; `spread` → `spread_flows`. Untuk ringkasan flow-level dipanggil `split=()` (durasi/rate tidak dibagi).

### `labeling.py` — label dari provenance
- `is_attacker(flows)`: src = IP penyerang, **atau** src spoof (di luar subnet korban, bukan 8.6.0.1, UDP port 53). Hanya untuk label, bukan fitur.
- `window_counts` / `combine_counts`: per (subnet, w) hitung `n_flows`, `n_pkts`, `attacker_flows`.
- `label_windows(counts, log)`: aturan berurutan (yang pertama cocok menang):
  1. window menyentuh run `TEST` → `exclude_test`
  2. window menyentuh run tapi tidak penuh di dalamnya → `exclude_boundary`
  3. penuh di dalam run, `attacker_flows == 0` → `ok_weak`
  4. penuh di dalam run → `ok`
  5. di luar run tapi ada klaster flow penyerang > 50 → `exclude_unlogged`
  6. dalam 60 s dari tepi run → `exclude_boundary`
  7. sisanya → `ok` (benign)

  Subclass: run `carpet-*` → `carpet`, run `focused` → `focused`, lainnya `benign`. `label = (subclass == carpet)`.
  `group` = run_id atau blok benign 30 menit. `near_attack` = benign ≤ 600 s dari serangan (untuk laporan FPR saja).
- `check_windows`: invarian. Kunci unik, label ≡ carpet, tiap run ≥ 10 window terpakai, tidak ada window benign yang membawa trafik penyerang.

### `split.py` — hold-out dan fold
- `holdout_groups`: `HOLDOUT_RUNS` + 20% blok benign acak (seed 42).
- `make_split`: hanya window usable. Sisa trainval → `StratifiedGroupKFold(5)` per `group`, distratifikasi per **subclass** (agar tiap fold punya focused).
- `check_split`: tiap group di satu bucket saja, tiap fold punya semua subclass, tiap bucket punya 2 kelas.

### `features.py` — fitur window (PDF 3.2.3.2)
- `pair_counts`: per (subnet, w, src, dst) jumlah flows/pkts/bytes/udp_pkts. IP di-hash 64-bit. Level pasangan dipertahankan agar `n_unique_src` tetap tepat setelah chunk digabung.
- `combine_pairs`: gabung chunk.
- `build_features(pairs)` → 12 fitur agregat:
  - `n_unique_dst`: jumlah host tujuan berbeda
  - `dst_entropy`: entropi Shannon sebaran paket per tujuan; `dst_entropy_norm` = entropi / log2(n_dst)
  - `concentration_ratio` = paket tujuan terbesar / total
  - `total_pkts`, `total_bytes`, `n_flows`, `max_pkts_per_dst`, `mean_pkts_per_dst`
  - `n_unique_src`, `n_src_dst_pairs`, `udp_ratio`
- `flow_summary(flows, columns)`: mean/std(ddof=0)/max per window dari kolom flow → nama `<kolom>__mean` dst.

### `table.py` — satu tabel model
- `load_table()`: gabung `split` + meta `windows_labeled` + `features_agg` + `features_flow` + `features_artifact` (merge 1:1, error kalau baris hilang).
- `trainval(df)`: **satu-satunya pintu** untuk kode model. Membuang hold-out, error kalau run hold-out bocor.

### `models.py` — pabrik model
- `AllNegative`: baseline, selalu bilang "bukan serangan" (recall 0).
- `SingleFeatureThreshold`: baseline satu fitur satu ambang, ambang dan arah dipilih di data train (F1 terbaik).
- `random_forest(**params)`: `SimpleImputer(median)` → `RandomForestClassifier` (default 300 pohon, `class_weight=balanced`).
- `xgboost(scale_pos_weight, **params)`: imputer → `XGBClassifier`. `scale_pos_weight` = negatif/positif dari fold train.
- Semua mengembalikan model **belum di-fit**, jadi fit hanya terjadi di dalam fold.

### `evaluate.py` — metrik dan loop CV
- `METRICS`: recall, precision, f1, fpr, pr_auc, roc_auc, accuracy (accuracy terakhir karena menyesatkan pada data timpang).
- `score(y, proba, pred)`: semua metrik + tp/fp/tn/fn. Metrik tak terdefinisi → NaN, bukan 0.
- `run_cv(df, make_model, features, weak_in_train, shuffle_train_labels)`: **loop CV tunggal untuk semua eksperimen**. Tolak baris non-trainval dan fitur terlarang. Weak window boleh dibuang dari train, tidak pernah dari test. `shuffle_train_labels=True` = alarm kebocoran (harus jatuh ke ROC-AUC ≈ 0,5). Mengembalikan metrik per fold + prediksi out-of-fold.
- `summarize`: mean/std per metrik antar fold.
- `per_group`, `false_alarm_by_proximity`: recall per run, FPR benign dekat vs jauh dari serangan.
- `group_permutation`: acak semua kolom satu grup sekaligus → penurunan PR-AUC (fitur kembar tidak saling menutupi).
- `bootstrap_runs`: resample **run** (bukan window) 1000×, hasil kuantil 2,5/50/97,5%.

### `tune.py` — pencarian hyperparameter
- `sample_params`: 30 kombinasi acak dari `TUNE_SPACE` (seed tetap).
- `search`: tiap kombinasi → `run_cv` → mean/std metrik.
- `pick`: PR-AUC terbaik; kalau kombinasi lain masih dalam **1 standard error**, pilih yang paling sederhana (`n_estimators × max_depth` terkecil).
- `params_of`: JSON → dict.

### `eda.py` — helper EDA
- `load_trainval`, `single_feature_auc` (AUC tiap fitur sendirian), `effect_size` (Cohen's d skala log1p), `high_correlation_pairs` (Spearman ≥ 0,95).

---

## 5. Script `scripts/` — urutan jalan

Cara menjalankan (git-bash, dari root repo):
```bash
PYTHONPATH=src .venv/Scripts/python.exe scripts/<nama>.py
# versi pembanding: CARPET_WINDOW_ASSIGNMENT=start PYTHONPATH=src .venv/Scripts/python.exe scripts/<nama>.py
```

| # | Script | Fase | Input | Output | Isi singkat |
|---|---|---|---|---|---|
| 1 | `run_ingest.py` | 1 | CSV mentah | `interim/flows.parquet` | Tipe data, `ts` epoch, cek jumlah baris = `RAW_ROWS_EXPECTED`. Tidak membuang baris. |
| 2 | `run_clean.py` | 2 | `flows.parquet` | `interim/flows_clean.parquet`, `tables/dq_*.csv` | Profil kualitas data (min/max, inf, negatif, NaN, kolom konstan, duplikat) lalu `clean_chunk`. |
| 3 | `run_label.py` | 3 | `flows_clean`, `attack_log` | `windows_labeled.parquet`, `label_per_run.csv`, `label_subclass_status.csv` | `windows.assign` → `window_counts` → `label_windows` → `check_windows`. |
| 4 | `run_split.py` | 4 | `windows_labeled` | `split.parquet`, `split_composition.csv` | Hold-out + 5 fold, dikunci **sebelum** EDA melihat label. |
| 5 | `run_features.py` | 6 | `flows_clean` | `features_agg/flow/artifact.parquet` | Fitur agregat lewat `pair_counts`; ringkasan flow beberapa kolom sekaligus (hemat RAM). |
| 6 | `run_eda.py` | 5 | tabel trainval | `figures*/eda_*.png`, `tables*/eda_*.csv` | Keseimbangan kelas, timeline, AUC satu fitur, effect size, korelasi, weak vs ok. |
| 7 | `run_baselines.py` | 7 | tabel trainval | `experiments*/phase7_baselines/` | AllNegative, ambang `dst_entropy_norm`, ambang `n_unique_dst`, RF/XGB default di agg & agg_flow, plus alarm label-acak. |
| 8 | `run_tune.py` | 8 | tabel trainval | `phase8_tuning/search_*.csv`, `chosen_params.json` | 30 setting × {rf,xgb} × {agg, agg_flow}. Kalau hasil search < default → pakai default. |
| 9 | `run_ablation.py` | 9 | + `chosen_params.json` | `phase9_ablation/summary.csv`, `tables*/ablation.csv` | Buang satu grup fitur per baris, bandingkan ke agg_flow (kolom `*_minus_agg_flow`). Set `flow` pakai default. |
| 10 | `run_robustness.py` | 9 | + `chosen_params.json` | `phase9_robustness/importance*.csv`, `seed_*.csv`, `bootstrap_over_runs.csv`, `per_scenario_recall.csv` | Importance (impurity/gain + permutation per fitur & per grup, tiap fold jadi juri), stabilitas 5 seed, bootstrap run, recall per skenario/n_src/status. |
| 11 | `run_latency.py` | PL-7 | `flows_clean` + params | `latency/`, `tables*/latency.csv` | Bangun ulang fitur 10 window tersibuk per subclass dari flow mentah (cek sama dengan tabel), ukur waktu fitur + `predict_proba`. Delay terburuk = 60 + 120 + komputasi. |
| 12 | `run_final.py --rehearse` | 10 | tabel | `phase10_rehearsal/` | Jalur kode final yang sama, tapi fold 0 sebagai hold-out palsu. RF (utama), XGB (pembanding), 3 baseline, bootstrap. |
| — | `run_final.py --final` | 10 | hold-out | `models/final_*.joblib`, `figures/final_*` | **Sekali seumur hidup data.** Hold-out v1 sudah terpakai → JANGAN jalankan di S1. |
| — | `run_window_experiment.py` | D21 | dua varian | `window_assignment/` | Bandingkan `start` vs `spread` (jalankan dua kali, lalu `--compare`). |
| — | `run_hard_probe.py` | probe | `flows_clean` | `hard_probe/` | Tipiskan carpet jadi k = 4/6/8/12 tujuan, hitung ulang fitur, lihat apakah model/ambang masih menangkap. Simulasi, bukan hasil. |
| — | `check1.py`–`check5.py` | 0 | CSV mentah | stdout | Skrip eksplorasi awal (sebelum pipeline): label CSV, celah waktu, statistik per run, kolom konstan. Tidak dipakai pipeline. |

Urutan wajib: `ingest → clean → label → split → features → (eda, baselines) → tune → ablation / robustness / latency → final --rehearse`.
Kalau satu konstanta di `config.py` berubah, `.meta.json` membuat tahap berikutnya menolak jalan sampai tahap yang terdampak dijalankan ulang.

---

## 6. Tests `tests/`

Jalankan: `PYTHONPATH=src .venv/Scripts/python.exe -m pytest` (55 test lulus).

| File | Yang dijaga |
|---|---|
| `test_io.py` | Parquet + meta bolak-balik, meta hilang ditolak, config berubah → stale (merambat ke hilir), parsing timestamp, stream write tidak meninggalkan file setengah jadi, key config asing ditolak. |
| `test_clean.py` | Hanya flow di luar subnet yang dibuang, sel rusak → NaN tapi flow tetap, kolom identitas tidak disentuh. |
| `test_windows.py` | Flow dalam satu window tidak diubah, flow panjang dipotong per detik dan jumlahnya tepat, tidak ada potongan kosong di tepi window, flow tanpa durasi tetap di window awal, paket kekal pada banyak flow acak, flow > asumsi timeout ditolak. |
| `test_labeling.py` | Run carpet (dalam, tepi, tetangga), focused = negatif, burst unlogged + menit sepi di antaranya, trickle kecil tetap benign, `check_windows` menangkap trafik penyerang di benign, deteksi DNS spoof, `near_attack`. |
| `test_split.py` | Group utuh dan dua kelas di semua bucket, reproducible, window exclude tidak masuk, run hold-out hilang ditolak, tiap fold punya semua subclass. |
| `test_features.py` | Entropi = log2(n) untuk sebaran rata, host tunggal entropi 0, entropi berbobot paket, `n_unique_src` tepat lintas chunk, satu baris per window, std flow tunggal = 0, tidak ada fitur terlarang, `FEATURE_GROUPS` menutup agg_flow tepat sekali. |
| `test_evaluate.py` | Sinyal bersih > 0,95 AUC, label acak → chance, weak keluar dari train tapi tetap di test, fitur terlarang ditolak, accuracy, group permutation. |
| `test_tune.py` | Seri dalam 1 standard error → pilih model sederhana, ruang RF tidak menawarkan bagging (max_features 1.0). |

---

## 7. Dokumen dan laporan

| File | Isi |
|---|---|
| `AGENT.md` | 10 aturan keras (jangan pakai hold-out, jangan fit di semua data, split per group, jangan karang angka, data mentah read-only, jangan push tanpa izin), konteks testbed. |
| `IMPLEMENTATION.md` | Fase 0–10, keputusan D1–D24 (alasan tiap pilihan), tabel status, open issues O1–O16, change log. |
| `PLAN_DATASET.md` | Kenapa butuh data baru, keputusan K1–K7, desain capture sesi A/B (faktor: n dst, spread, n_src, protokol/port, interval, background, subnet ke-2, benign sulit), tugas DS-1..DS-10. |
| `PLAN_PIPELINE.md` | Temuan T1–T12, keputusan P1–P10, tahap A (selesai), B (multi-capture), C (evaluasi final di data baru). |
| `README.md` | Ringkasan proyek + hasil hold-out v1 (belum diperbarui ke tahap A). |
| `reports/eda_findings.md` | Temuan EDA: fitur paling memisahkan, korelasi, artefak testbed. |
| `reports/phase7/8/9_findings.md` | Hasil baseline, tuning, ablation/robustness versi v1. |
| `reports/phase9b_window_assignment.md`, `reports/window_assignment.md` | Bukti `start` vs `spread` (weak 64 → 1). |
| `reports/phase9c_hard_probe.md` | Hasil probe carpet yang lebih sempit. |
| `reports/stage_a_findings.md` | **Hasil terbaru (tahap A, spread)**. |
| `reports/tables*/`, `reports/figures*/` | CSV dan PNG yang dikutip di laporan dan skripsi. Tanpa akhiran = `start`, `_spread` = utama. |
| `reports/experiments*/<fase>/` | Output mentah tiap eksperimen + `config.json` + `note.txt` (jejak config saat dijalankan). |

---

## 8. Data yang mengalir — bentuk tiap tahap

| Tahap | Satu baris = | Kolom kunci |
|---|---|---|
| CSV mentah | 1 flow | `Flow ID, Src IP, Dst IP, Src Port, Dst Port, Protocol, Timestamp, Flow Duration, Total Fwd Packet, …, Label` (Label CSV dibuang, tidak dipercaya) |
| `flows_clean` | 1 flow ke subnet korban | + `ts`, `session` |
| setelah `assign` (spread) | 1 potongan flow per window | + `is_start_piece`, paket/byte terbagi |
| `windows_labeled` | 1 (subnet, w) | `run_id, group, subclass, label, status, near_attack, n_flows, n_pkts, attacker_flows` |
| `split` | 1 window usable | `partition, fold` |
| `features_agg` | 1 window | 12 fitur agregat |
| `features_flow` | 1 window | 33 fitur `<kolom>__mean/std/max` |
| tabel model | 1 window usable | meta + split + 45 fitur (+ artefak, tidak dipakai default) |

Komposisi S1 (spread), dari `reports/tables_spread/split_composition.csv`:

| Bucket | benign | carpet ok | carpet weak | focused | Run |
|---|---|---|---|---|---|
| fold 0 | 89 | 25 | 0 | 14 | C14, C3, F1 |
| fold 1 | 88 | 25 | 1 | 14 | C1, C8, F3 |
| fold 2 | 86 | 26 | 0 | 14 | C2, C5, F5 |
| fold 3 | 85 | 28 | 0 | 14 | C4, C6, F8 |
| fold 4 | 83 | 28 | 0 | 28 | C13, C7, F4, F7 |
| holdout (terbakar) | 102 | 53 | 0 | 28 | C9–C12, F2, F6 |

---

## 9. Pengaman anti-bocor (kenapa angka bisa dipercaya)

1. **Label dari log**, bukan dari ambang fitur → model tidak belajar ulang aturan pelabelan.
2. **`FORBIDDEN_FEATURES`** dicek di `config.py` (saat import) dan di `run_cv`.
3. **Split per group** → window tetangga dari run yang sama tidak ada di train dan test sekaligus.
4. **Imputer di dalam Pipeline** → median dihitung dari fold train saja.
5. **`table.trainval()`** satu-satunya pintu; `run_cv` menolak baris hold-out.
6. **Alarm label-acak** → kalau AUC tidak jatuh ke ~0,5, ada kebocoran. Hasil tahap A: 0,52–0,55, aman.
7. **`.meta.json` + stale check** → hasil lama tidak bisa diam-diam dipakai setelah config berubah.
8. **Bootstrap per run** → interval kepercayaan jujur (unit independen = run, bukan window).

---

## 10. Posisi sekarang (tahap A selesai, S1, spread)

- Ambang satu fitur `dst_entropy_norm` saja sudah recall 0,984 / precision 1,000. RF agg_flow: recall 0,992, FPR 0,002.
  Artinya **data S1 terlalu mudah**. Belum bisa membuktikan ML diperlukan → butuh capture A/B (`PLAN_DATASET.md`).
- Langkah berikut: DS-1 (`dataset/LOG_SCHEMA.md`), DS-2 (`scripts/make_run_plan.py`), PL-8 (multi-capture), PL-9 (label vektor baru + `benign-*`).
- Detail angka: `reports/stage_a_findings.md`.
