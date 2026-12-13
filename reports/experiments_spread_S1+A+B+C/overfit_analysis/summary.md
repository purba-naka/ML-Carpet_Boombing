# Analisis Overfitting Model Final (D32)

Tanggal: 2026-12-13
Script: `scripts/run_overfit_analysis.py`
Perintah: `PYTHONPATH=src CARPET_CAPTURES=S1,A,B,C .venv/Scripts/python.exe scripts/run_overfit_analysis.py` (sekitar 2 menit)
Folder hasil: `reports/experiments_spread_S1+A+B+C/overfit_analysis/`

---

## 0. Ringkasan singkat

**Tidak ditemukan tanda overfitting yang merugikan pada model final.** Ada lima bukti utama.

1. Skor model pada data uji yang belum pernah dilihat (sesi B dan C) **tidak lebih rendah** dari skor validasi silang (CV).
2. Pada uji permutasi, model yang dilatih dengan label acak jatuh ke tingkat tebakan. Model dengan label asli jauh di atasnya.
3. Parameter model final berada di titik optimum (XGBoost) atau di bagian kurva yang sudah datar (Random Forest) pada kurva kompleksitas.
4. Fitur yang dipakai model stabil di setiap fold, dan semuanya fitur sebaran tujuan, yaitu inti definisi carpet bombing.
5. Pada data yang paling berbeda dari data latih (sesi C), model menjadi kurang yakin, bukan terlalu yakin.

Ada empat catatan yang perlu ditulis jujur.

1. Kurva belajar belum mendatar. Model masih bisa membaik kalau datanya ditambah.
2. XGBoost yang dilatih hanya dengan satu sesi overfit pada ciri khas sesi itu. RF tidak.
3. Distribusi fitur flow berbeda jauh antar sesi. Generalisasi model bertumpu pada fitur sebaran tujuan.
4. Uji permutasi dijalankan 30 kali, sehingga nilai p terkecil yang mungkin adalah 0,032.

---

## 1. Latar belakang

### 1.1 Apa itu overfitting

Overfitting terjadi ketika model menghafal data latih, termasuk derau dan ciri kebetulannya, alih-alih mempelajari pola umum. Tandanya: skor di data latih tinggi, tetapi skor di data baru turun jauh.

Skor data latih yang tinggi **saja** belum membuktikan overfitting. Random Forest misalnya hampir selalu mendapat skor sempurna di data latihnya sendiri, karena setiap pohon tumbuh sampai menghafal sampel. Yang menentukan adalah **perilaku model pada data yang tidak pernah dilihat**.

### 1.2 Model yang diuji

Model yang diuji adalah model final D32, yang dikunci pada 2026-12-01 sebelum sesi B ada:

| | Random Forest (utama) | XGBoost (pembanding) |
|---|---|---|
| Parameter | 100 pohon, `max_depth` 6, `min_samples_split` 5, `min_samples_leaf` 2, `max_features` sqrt, `class_weight` balanced | 100 pohon, `max_depth` 3, `learning_rate` 0,03, `subsample` 0,85, `colsample_bytree` 0,7, `gamma` 0,5, `reg_lambda` 0,5 |
| Fitur | `agg_flow`, 45 fitur (12 fitur agregat jendela + 33 ringkasan fitur flow) | sama |
| Data latih | S1 + A trainval, 1.569 jendela (269 carpet), 82 grup run | sama |
| Ambang | 0,5 | 0,5 |

### 1.3 Data yang dipakai

| Bagian | Isi | Peran dalam analisis |
|---|---|---|
| Trainval S1 + A | 1.569 jendela, 82 grup, dibagi menjadi 5 fold **per run** (`split.py`) | Bahan untuk CV, kurva belajar, kurva kompleksitas, uji permutasi |
| Hold-out B | 773 jendela, 84 carpet (7 run carpet UDP di subnet 1) | Hanya dinilai dengan model beku |
| Hold-out C | 63 jendela, 25 carpet (5 run carpet di subnet 2, UDP dan TCP) | Hanya dinilai dengan model beku |

### 1.4 Aturan analisis ini

- **Hanya diagnostik.** Tidak ada model yang dipilih ulang dan tidak ada parameter yang diubah berdasarkan hasil di sini. Model D32 serta hasil B dan C tetap sah.
- **Semua CV dikelompokkan per run.** Semua jendela dari satu run selalu berada di sisi yang sama, train atau test. Jendela dalam satu run sangat mirip satu sama lain, jadi kalau dibagi acak, skornya akan terlalu optimis (lihat uji 5).
- **B dan C hanya diprediksi oleh model beku** `models/final_pl12_{rf,xgb}.joblib`, yaitu model yang sama yang menghasilkan angka uji akhir.

### 1.5 Metrik yang dipakai

| Metrik | Arti | Nilai baik |
|---|---|---|
| PR-AUC | Luas di bawah kurva precision-recall. Paling tepat untuk kelas tidak seimbang. | mendekati 1 |
| Recall | Porsi jendela carpet yang terdeteksi pada ambang 0,5 | mendekati 1 |
| FPR | Porsi jendela bukan-carpet yang salah ditandai carpet | mendekati 0 |
| Log-loss | Hukuman untuk prediksi yang salah tapi yakin. Paling peka terhadap overfitting. | mendekati 0 |
| Brier | Rata-rata kuadrat selisih antara probabilitas dan label | mendekati 0 |
| ECE | Selisih rata-rata antara probabilitas yang diberikan model dan kenyataan (kalibrasi) | mendekati 0 |

---

## 2. Uji 1: Generalization gap (train vs CV vs hold-out)

**Pertanyaan:** apakah skor turun ketika model menilai data yang tidak pernah dilihatnya?

**Cara:**
- *Train* = skor setiap model fold pada data latihnya sendiri, dirata-rata.
- *CV* = prediksi out-of-fold, yaitu setiap jendela dinilai oleh model yang tidak melihat run-nya.
- *B* dan *C* = prediksi model beku.

**Hasil** (`1_gap.csv`):

| Model | Data | PR-AUC | ROC-AUC | Recall | FPR | Brier | Log-loss |
|---|---|---|---|---|---|---|---|
| RF | Train (in-sample) | 1,000 | 1,000 | 1,000 | 0,000 | 0,001 | 0,009 |
| RF | CV out-of-fold | 0,971 | 0,992 | 0,862 | 0,000 | 0,022 | 0,075 |
| RF | Hold-out B | 1,000 | 1,000 | 1,000 | 0,007 | 0,007 | 0,037 |
| RF | Hold-out C | 1,000 | 1,000 | 0,960 | 0,000 | 0,026 | 0,126 |
| XGB | Train (in-sample) | 1,000 | 1,000 | 1,000 | 0,000 | 0,001 | 0,030 |
| XGB | CV out-of-fold | 0,958 | 0,986 | 0,862 | 0,005 | 0,026 | 0,105 |
| XGB | Hold-out B | 1,000 | 1,000 | 1,000 | 0,006 | 0,006 | 0,044 |
| XGB | Hold-out C | 1,000 | 1,000 | 1,000 | 0,000 | 0,017 | 0,092 |

**Interpretasi:**
- Ada jarak antara train dan CV: recall 1,000 menjadi 0,862, dan log-loss 0,009 menjadi 0,075. Jarak ini **bukan** tanda model menghafal. Penyebabnya adalah beberapa run sesi A yang memang sulit (A-C01, A-C02, A-C03): carpet dengan 4–8 target, volume rendah, dan latar benign yang ramai. Run-run itu terlewat di CV (lihat PL-11, recall sesi A 0,566).
- Bukti yang menentukan adalah skor hold-out B dan C, yang **setara atau lebih tinggi** dari CV. Model yang overfit akan turun di data baru, dan model ini tidak.
- Log-loss di C (0,126) lebih tinggi dari CV (0,075), tapi PR-AUC tetap 1,000. Artinya urutan probabilitas tetap benar dan model hanya kurang yakin. Lihat uji 8.

---

## 3. Uji 2: Kurva belajar (learning curve)

**Pertanyaan:** bagaimana skor train dan CV berubah kalau jumlah data latih ditambah?

**Cara:**
- Untuk setiap fold, ambil 20%, 40%, 60%, 80%, atau 100% **run** latih secara acak. Pengambilan dilakukan per run, bukan per jendela, dengan proporsi run carpet dan non-carpet dijaga.
- Latih model, lalu nilai di fold uji.
- Ulangi 5 kali untuk setiap porsi di bawah 100%.

**Hasil** (`2_learning_curve.csv`, `2_learning_curve.png`; rata-rata antar fold dan ulangan):

| Model | Porsi run | Jendela latih | PR-AUC train | PR-AUC CV | Log-loss train | Log-loss CV | Recall CV | FPR CV |
|---|---|---|---|---|---|---|---|---|
| RF | 20% | 252 | 1,000 | 0,915 | 0,008 | 0,174 | 0,715 | 0,017 |
| RF | 40% | 495 | 1,000 | 0,983 | 0,010 | 0,105 | 0,826 | 0,006 |
| RF | 60% | 757 | 1,000 | 0,982 | 0,008 | 0,101 | 0,845 | 0,006 |
| RF | 80% | 1.007 | 1,000 | 0,989 | 0,009 | 0,085 | 0,874 | 0,008 |
| RF | 100% | 1.255 | 1,000 | 0,996 | 0,009 | 0,075 | 0,858 | 0,000 |
| XGB | 20% | 246 | 1,000 | 0,943 | 0,030 | 0,173 | 0,737 | 0,018 |
| XGB | 40% | 503 | 1,000 | 0,959 | 0,030 | 0,138 | 0,847 | 0,019 |
| XGB | 60% | 750 | 1,000 | 0,982 | 0,029 | 0,114 | 0,846 | 0,012 |
| XGB | 80% | 1.003 | 1,000 | 0,986 | 0,030 | 0,100 | 0,878 | 0,007 |
| XGB | 100% | 1.255 | 1,000 | 0,991 | 0,030 | 0,107 | 0,858 | 0,005 |

PR-AUC CV di tabel ini adalah rata-rata per fold, sehingga sedikit berbeda dari PR-AUC out-of-fold gabungan di uji 1.

**Interpretasi:**
- Skor CV **terus membaik** seiring data bertambah, dan jarak dengan train **menyempit**. Untuk RF, log-loss CV turun dari 0,174 ke 0,075, dan FPR turun dari 0,017 ke 0,000.
- Pola ini khas model yang **dibatasi jumlah data** (variance yang menurun), bukan model yang overfit. Model yang overfit akan menunjukkan jarak yang tidak menyempit, atau skor CV yang berhenti naik sementara train tetap sempurna.
- Kurva belum sepenuhnya datar. Menambah run kemungkinan masih memperbaiki hasil, terutama recall pada carpet kecil.

---

## 4. Uji 3: Kurva kompleksitas (validation curve)

**Pertanyaan:** apakah model final terlalu rumit? Kalau kompleksitas dinaikkan, apakah skor CV memburuk?

**Cara:** satu parameter diubah sementara parameter lain tetap mengikuti D32. Setiap nilai dinilai dengan CV per run. Log-loss dipakai sebagai ukuran utama, karena PR-AUC sudah mendekati 1 dan tidak lagi peka.

**Hasil** (`3_complexity.csv`, `3_complexity.png`; tanda ★ = nilai D32):

**RF `max_depth`:**

| Nilai | 1 | 2 | 3 | 4 | ★6 | 8 | 12 | tanpa batas |
|---|---|---|---|---|---|---|---|---|
| Log-loss train | 0,199 | 0,093 | 0,038 | 0,018 | 0,009 | 0,008 | 0,008 | 0,008 |
| Log-loss CV | 0,226 | 0,127 | 0,089 | 0,081 | **0,075** | 0,074 | 0,074 | 0,074 |
| FPR CV | 0,039 | 0,027 | 0,006 | 0,005 | **0,000** | 0,000 | 0,000 | 0,000 |

**RF `min_samples_leaf`:**

| Nilai | 1 | ★2 | 5 | 10 | 20 |
|---|---|---|---|---|---|
| Log-loss train | 0,006 | 0,009 | 0,017 | 0,030 | 0,052 |
| Log-loss CV | 0,075 | **0,075** | 0,077 | 0,079 | 0,095 |

**XGB `max_depth`:**

| Nilai | 1 | 2 | ★3 | 4 | 6 | 8 | 10 |
|---|---|---|---|---|---|---|---|
| Log-loss train | 0,071 | 0,040 | 0,030 | 0,028 | 0,028 | 0,028 | 0,028 |
| Log-loss CV | 0,122 | 0,108 | **0,105** | 0,104 | 0,103 | 0,103 | 0,103 |

**XGB `n_estimators`:**

| Nilai | 10 | 25 | 50 | ★100 | 200 | 400 | 800 |
|---|---|---|---|---|---|---|---|
| Log-loss train | 0,465 | 0,275 | 0,125 | 0,030 | 0,004 | 0,002 | 0,002 |
| Log-loss CV | 0,483 | 0,310 | 0,180 | **0,105** | 0,109 | 0,115 | 0,115 |

**Interpretasi:**
- **RF:** log-loss CV turun sampai kedalaman 6, lalu datar. Kurvanya tidak berbentuk U: menambah kedalaman tidak membuat CV memburuk, karena perataan banyak pohon meredam overfitting. Nilai D32 (kedalaman 6, leaf 2) ada di awal bagian datar, yaitu model paling sederhana yang sudah mencapai skor terbaik.
- **XGB `n_estimators`:** ini **pola overfitting klasik**. Setelah 100 pohon, log-loss train terus turun ke 0,002, tetapi log-loss CV justru naik dari 0,105 ke 0,115. Nilai D32 (100 pohon) **tepat di titik minimum CV**, sebelum overfitting dimulai.
- **XGB `max_depth`:** perubahan setelah kedalaman 3 sangat kecil (0,105 ke 0,103), masih di dalam derau antar fold. D32 memilih nilai yang sederhana.

---

## 5. Uji 4: Uji permutasi (y-randomization)

**Pertanyaan:** apakah skor 0,97 berasal dari sinyal nyata, atau model mampu mendapat skor tinggi bahkan dari label acak?

**Cara:**
- Label diacak **per run**: setiap run tetap memiliki satu label, tetapi label itu dipertukarkan antar run secara acak. Dengan begitu model tidak bisa memanfaatkan identitas run.
- Jalankan CV per run dengan label acak itu, sebanyak 30 kali.
- Bandingkan hasilnya dengan skor CV berlabel asli.

**Hasil** (`4_permutation.csv`, `4_permutation.png`):

| Model | PR-AUC CV, label asli | PR-AUC CV, label acak (rata-rata) | PR-AUC CV, label acak (maksimum) | PR-AUC train, label acak | Nilai p |
|---|---|---|---|---|---|
| RF | **0,971** | 0,236 | 0,408 | 0,864 | 0,032 |
| XGB | **0,958** | 0,236 | 0,368 | 0,818 | 0,032 |

Nilai p dihitung dengan rumus (1 + jumlah permutasi dengan skor ≥ skor asli) / (1 + 30). Nilai 0,032 adalah yang terkecil yang mungkin dengan 30 permutasi: tidak ada satu pun permutasi yang mendekati skor asli.

**Interpretasi:**
- Dengan label acak, skor CV jatuh ke tingkat tebakan. Sebagai pembanding, model yang selalu menjawab "bukan carpet" mendapat PR-AUC sekitar 0,17, yaitu proporsi carpet. Skor asli (0,971) jauh di atas semua permutasi. **Model belajar sinyal yang nyata.**
- Dengan label acak, skor train masih 0,82–0,86. Artinya model **punya kapasitas untuk menghafal derau**, seperti semua model pohon. Tetapi prosedur CV per run langsung mendeteksinya, karena skor CV-nya jatuh. Ini juga membuktikan bahwa prosedur evaluasi kita sanggup menangkap overfitting kalau itu terjadi.

---

## 6. Uji 5: CV per run vs CV acak per jendela

**Pertanyaan:** seberapa besar skor akan terlalu optimis kalau data dibagi per jendela, bukan per run?

**Cara:** bandingkan CV per run (metode kita) dengan `StratifiedKFold` 5 fold yang membagi jendela secara acak. Pada cara acak, jendela dari satu run bisa ada di train dan test sekaligus.

**Hasil** (`5_random_vs_grouped.csv`):

| Model | Metode CV | PR-AUC | Recall | FPR | Log-loss |
|---|---|---|---|---|---|
| RF | Per run (dipakai) | 0,971 | 0,862 | 0,000 | 0,075 |
| RF | Acak per jendela (bocor) | 0,998 | 0,993 | 0,000 | 0,020 |
| XGB | Per run (dipakai) | 0,958 | 0,862 | 0,005 | 0,105 |
| XGB | Acak per jendela (bocor) | 0,997 | 0,989 | 0,001 | 0,038 |

**Interpretasi:** pembagian per jendela menaikkan recall dari 0,86 ke 0,99, karena model "mengenali" run yang jendela-jendela lainnya sudah ia lihat saat latih. Angka seperti itu akan terlalu optimis. Pipeline ini memakai pembagian per run, jadi angka yang dilaporkan **tidak dibesar-besarkan oleh kebocoran**. Ini juga yang menjelaskan kenapa banyak penelitian deteksi DDoS melaporkan akurasi sekitar 99%: mereka membagi data per flow atau per jendela secara acak.

---

## 7. Uji 6: Latih di satu sesi, uji di sesi lain

**Pertanyaan:** apakah model yang dilatih dengan satu sesi testbed menghafal ciri khas sesi itu?

**Cara:** latih model dengan parameter D32 hanya pada satu sesi (S1 atau A), lalu uji di sesi lain.

**Hasil** (`6_cross_capture.csv`):

| Latih | Uji | RF recall | RF FPR | RF PR-AUC | XGB recall | XGB FPR | XGB PR-AUC |
|---|---|---|---|---|---|---|---|
| S1 | A | 0,759 | 0,014 | 0,894 | 0,964 | **0,423** | 0,574 |
| A | S1 | 0,995 | 0,039 | 0,998 | 0,995 | 0,040 | 0,996 |
| S1 | B | 0,940 | 0,019 | 0,953 | 0,810 | **0,422** | 0,634 |
| A | B | 1,000 | 0,015 | 0,987 | 1,000 | 0,017 | 0,997 |
| S1 | C | 0,960 | 0,000 | 1,000 | 0,880 | **0,237** | 0,945 |
| A | C | 0,920 | 0,053 | 0,988 | 1,000 | 0,132 | 1,000 |

**Interpretasi:**
- **RF stabil.** Dilatih dengan sesi mana pun, FPR-nya tetap rendah (0,00–0,05).
- **XGB yang dilatih hanya dengan S1 overfit pada ciri khas S1.** Di sesi lain FPR-nya melonjak ke 0,24–0,42, yaitu hampir separuh trafik normal ditandai serangan. S1 hanya memiliki satu jenis latar dan satu subnet, dan XGB mempelajari batas keputusan yang terlalu sempit untuk kondisi itu.
- Masalah ini **hilang** ketika XGB dilatih dengan S1 + A, seperti model final. Tetapi temuan ini menunjukkan XGB lebih rawan overfit terhadap kondisi testbed, dan **mendukung pilihan RF sebagai model utama**.
- Model yang dilatih dengan sesi A (lebih beragam: dua subnet, latar wide, flash, dan sweep) menggeneralisasi lebih baik daripada yang dilatih dengan S1. Keragaman data latih lebih penting daripada jumlahnya.

---

## 8. Uji 7: Adversarial validation (pergeseran distribusi)

**Pertanyaan:** seberapa mirip data uji B dan C dengan data latih? Kalau sangat mirip, skor tinggi di B dan C kurang bermakna.

**Cara:** latih classifier pembeda (RF 200 pohon, kedalaman 6, CV 5 fold) untuk menebak apakah sebuah jendela berasal dari trainval atau dari hold-out. AUC 0,5 berarti kedua data tidak bisa dibedakan (distribusinya sama). AUC 1,0 berarti keduanya mudah dibedakan.

**Hasil** (`7_adversarial.csv`):

| Hold-out | Jendela yang dibandingkan | AUC pembeda | Fitur yang paling membedakan |
|---|---|---|---|
| B | semua | 0,986 | `Flow IAT Min` (mean, std, max), `n_unique_dst`, `dst_entropy` |
| B | carpet saja | 0,999 | `concentration_ratio`, `Fwd Packet Length Std`, `Packet Length Std`, `Flow IAT Std`, `Flow Packets/s` |
| B | bukan carpet saja | 0,988 | `Flow IAT Min` (mean, std, max), `n_unique_dst`, `dst_entropy` |
| C | semua | 0,967 | `Down/Up Ratio`, `Fwd Header Length`, `Flow IAT Min` |
| C | carpet saja | 1,000 | `Flow IAT Min`, `Packet Length Std`, `n_flows` |
| C | bukan carpet saja | 0,949 | `Flow IAT Min`, `Flow IAT Std`, `Fwd Header Length`, `Down/Up Ratio` |

**Interpretasi:**
- B dan C **sangat berbeda** dari data latih (AUC 0,95–1,00). Perbedaannya terutama di fitur waktu dan ukuran flow, yang dipengaruhi kondisi sesi capture: beban testbed, latar, dan jaringan.
- Artinya B dan C adalah **uji di luar distribusi latih** yang sesungguhnya, bukan salinan data latih. Skor tinggi model di B dan C justru lebih meyakinkan karena itu.
- Model tetap bekerja walau fitur flow bergeser, karena keputusannya bertumpu pada fitur sebaran tujuan (uji 9), yang mencerminkan definisi carpet bombing dan tidak bergantung pada kondisi sesi.
- **Risiko:** fitur flow tidak stabil antar sesi. Kalau suatu saat model banyak bergantung pada fitur flow, generalisasinya bisa turun. Ini sejalan dengan temuan fase 9 bahwa fitur flow menambah sangat sedikit.

---

## 9. Uji 8: Kalibrasi probabilitas

**Pertanyaan:** apakah probabilitas yang diberikan model bisa dipercaya? Model yang overfit cenderung **terlalu yakin**: memberi probabilitas mendekati 0 atau 1, bahkan ketika salah.

**Cara:** reliability diagram (10 bin), ECE, dan porsi jendela dengan probabilitas antara 0,2 dan 0,8 (zona ragu).

**Hasil** (`8_calibration.csv`, `8_calibration.png`):

| Model | Data | ECE | Porsi jendela di zona ragu (0,2–0,8) |
|---|---|---|---|
| RF | CV | 0,019 | 6,6% |
| RF | B | 0,032 | 5,3% |
| RF | C | 0,109 | 22,2% |
| XGB | CV | 0,026 | 3,4% |
| XGB | B | 0,039 | 2,1% |
| XGB | C | 0,081 | 14,3% |

**Interpretasi:**
- Di CV dan B, kalibrasi baik (ECE 0,02–0,04). Probabilitas model kurang lebih sesuai dengan kenyataan.
- Di C, data yang paling berbeda (subnet 2, TCP volume rendah, run 5 menit), model **menjadi lebih ragu**: lebih banyak jendela di zona 0,2–0,8. Ini perilaku yang **sehat**. Model yang overfit justru akan tetap yakin, lalu salah dengan yakin.

---

## 10. Uji 9: Stabilitas feature importance antar fold

**Pertanyaan:** apakah model mempelajari hal yang sama setiap kali dilatih dengan data yang sedikit berbeda? Model yang overfit mengambil pola kebetulan yang berganti-ganti antar fold.

**Cara:** latih RF di setiap fold, ambil impurity importance dari ke-45 fitur, lalu hitung korelasi peringkat Spearman antar pasangan fold dan irisan lima fitur teratas.

**Hasil** (`9_importance_by_fold.csv`, `9_importance_stability.json`):

| Ukuran | Nilai |
|---|---|
| Korelasi Spearman antar fold, minimum | 0,76 |
| Korelasi Spearman antar fold, rata-rata | 0,85 |
| Fitur yang masuk lima besar di **semua** fold | `dst_entropy_norm`, `dst_entropy`, `n_unique_dst`, `concentration_ratio` |
| Fitur yang pernah masuk lima besar di salah satu fold | keempat fitur di atas, ditambah `n_src_dst_pairs`, `total_pkts`, `udp_ratio` |

**Interpretasi:**
- Peringkat fitur sangat konsisten antar fold (korelasi 0,76–0,85).
- Keempat fitur yang selalu teratas adalah **fitur sebaran tujuan**: berapa banyak host tujuan yang terkena dan seberapa merata trafiknya terbagi. Ini persis definisi carpet bombing. Model tidak bergantung pada artefak seperti alamat IP, port, atau ciri testbed.
- Ini sejalan dengan ablasi fase 9: membuang kelompok fitur sebaran tujuan menurunkan skor paling banyak, sedangkan membuang fitur lain hampir tidak berpengaruh.

---

## 11. Kesimpulan

| Uji | Tanda overfitting yang dicari | Ditemukan? |
|---|---|---|
| 1. Gap train, CV, hold-out | Skor hold-out jauh di bawah CV | **Tidak.** Hold-out setara atau lebih tinggi. |
| 2. Kurva belajar | Jarak train–CV tidak menyempit | **Tidak.** Jarak menyempit; model dibatasi data. |
| 3. Kurva kompleksitas | Parameter final di sisi kanan titik minimum CV | **Tidak.** Final tepat di minimum (XGB) atau di bagian datar (RF). |
| 4. Uji permutasi | Skor CV tinggi dengan label acak | **Tidak.** Turun ke tingkat tebakan, p = 0,032. |
| 5. CV per run vs acak | (cek kebocoran evaluasi) | Evaluasi kita bebas kebocoran antar run. |
| 6. Lintas sesi | FPR melonjak di sesi lain | **Ya, untuk XGB yang dilatih satu sesi.** Tidak untuk RF, dan tidak untuk model final S1+A. |
| 7. Adversarial validation | (cek seberapa berat uji B dan C) | B dan C sangat bergeser, jadi ujinya berat, dan model tetap lolos. |
| 8. Kalibrasi | Terlalu yakin di data baru | **Tidak.** Model lebih ragu di data yang bergeser. |
| 9. Stabilitas fitur | Fitur penting berganti-ganti antar fold | **Tidak.** Stabil, dan semuanya fitur sebaran tujuan. |

**Model final D32 (RF utama) tidak overfitting.** Model mempelajari pola sebaran tujuan yang memang mendefinisikan carpet bombing, menggeneralisasi ke sesi dan subnet yang tidak pernah dilihat, dan dievaluasi dengan prosedur yang terbukti mampu mendeteksi overfitting.

### Keterbatasan yang perlu ditulis

1. **Model masih dibatasi jumlah data.** Kurva belajar belum datar, jadi menambah run (terutama carpet kecil dan TCP) kemungkinan masih membantu.
2. **XGBoost rawan overfit pada kondisi satu sesi** (uji 6). Ini satu alasan RF dipilih sebagai model utama.
3. **Fitur flow bergeser kuat antar sesi** (uji 7). Generalisasi bertumpu pada fitur sebaran tujuan, sehingga klaim tidak boleh diperluas menjadi "fitur flow membantu deteksi".
4. **Uji permutasi hanya 30 kali**, sehingga p terkecil yang bisa dicapai adalah 0,032. Untuk p lebih kecil, ulangi 100 kali atau lebih (`N_PERM` di script).
5. **Hold-out C kecil** (25 jendela carpet), sehingga angka C dibaca bersama interval bootstrap di `sesiC_supplementary/metrics.csv`.
6. **Semua data berasal dari testbed.** Analisis ini membuktikan model tidak overfit terhadap data testbed yang tersedia, bukan bahwa model pasti bekerja di jaringan produksi.

---

## 12. Daftar file

| File | Isi |
|---|---|
| `1_gap.csv` | Uji 1: skor train, CV, B, dan C |
| `2_learning_curve.csv`, `2_learning_curve.png` | Uji 2: kurva belajar |
| `3_complexity.csv`, `3_complexity.png` | Uji 3: kurva kompleksitas |
| `4_permutation.csv`, `4_permutation.png` | Uji 4: uji permutasi |
| `5_random_vs_grouped.csv` | Uji 5: CV per run vs acak |
| `6_cross_capture.csv` | Uji 6: lintas sesi |
| `7_adversarial.csv` | Uji 7: adversarial validation |
| `8_calibration.csv`, `8_calibration.png` | Uji 8: kalibrasi |
| `9_importance_by_fold.csv`, `9_importance_stability.json` | Uji 9: stabilitas feature importance |
