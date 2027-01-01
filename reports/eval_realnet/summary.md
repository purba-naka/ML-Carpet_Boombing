# Evaluasi tambahan RN-D39

## Hasil offline pada empat hari MAWI

Rekonstruksi cocok dengan manifest 177 penempatan, identitas 1.975 window, skor RF per baris (toleransi absolut 1e-8), alarm RF dan kedua matriks D39. Untuk XGB, pembanding lama hanya tersedia pada tingkat agregat. Evaluasi ini tidak mengulang fitting atau pemilihan threshold.

| Metrik | RF 0,5833 | XGB 0,7097 |
|---|---:|---:|
| TN / FP / FN / TP | 1.138 / 32 / 91 / 714 | 1.151 / 19 / 112 / 693 |
| Accuracy | 93,77% | 93,37% |
| Precision | 95,71% | 97,33% |
| Recall | 88,70% | 86,09% |
| F1 | 92,07% | 91,36% |
| ROC-AUC | 0,9692 | 0,9683 |
| AP train / CV lama | 0,9875 / 0,9407 | 0,9760 / 0,9409 |
| AP validasi / test | 0,9547 / 0,9692 | 0,9531 / 0,9687 |
| Alarm background | 8/784 | 4/784 |
| Alarm focused | 24/386 | 15/386 |
| Penempatan carpet terdeteksi | 116/120 | 115/120 |
| Penempatan focused dengan alarm | 10/57 | 8/57 |
| Inference batch median / p95 (ms) | 37,96 / 41,08 | 1,53 / 2,09 |

Pada ambang terkunci, RF mendeteksi 21 window carpet lebih banyak dengan 13 alarm negatif tambahan. Delapan alarm background RF (1,02%) sedikit melebihi target 1%. Label background bukan bukti trafik pasti bersih. Seluruh penempatan memiliki window layak: 805/840 carpet dan 386/399 focused. Satu alarm cukup untuk menghitung deteksi penempatan. Angka ini bukan recall per run sumber.

CI eksploratif 95% recall berdasarkan hari adalah 84,33–95,11% untuk RF dan 82,00–92,72% untuk XGB. Dengan klaster 21 run carpet, interval menjadi 79,44–94,70% dan 76,05–93,34%. Keduanya mengukur sumber variasi berbeda, bukan koreksi simultan. Empat hari terlalu sedikit untuk inferensi populasi yang kuat.

AP train melebihi AP test sebesar 0,0183 (RF) dan 0,0073 (XGB). Prevalensi dan distribusi berbeda; semua 35 run sumber uji ada di PNETLab training. Selisih kecil tidak menyingkirkan overfitting. AP adalah average precision, bukan luas trapesium.

Tiga fitur teratas kedua model adalah `n_unique_dst_delta`, `dst_entropy` dan `concentration_ratio`. RF memakai penurunan impurity dan XGB memakai gain ternormalisasi. Bandingkan urutannya, bukan besaran lintas model. Median kenaikan tujuan unik pada carpet yang terlewat hanya 6 untuk kedua model, dibandingkan 28,6 (RF) dan 28,8 (XGB) pada deteksi benar. Ini asosiasi, bukan bukti kausal.

Benchmark mengukur 30 pemanggilan `predict_proba` atas 1.975 window pada mesin pengembangan setelah pemanasan. Tidak termasuk koleksi, pembentukan fitur atau waktu tunggu sensor.

![Kurva ROC dan precision-recall MAWI](roc_pr.png)

## Rekonstruksi CIC pada latar D36 DEV

Setiap menit sumber menggunakan satu dari 37 subnet berbeda dengan history asli. Kelima varian serangan per menit memiliki jumlah paket gabungan yang sama. Median volume gabungan 776.593 paket, sedangkan median background 461 paket. Ini pengujian volume asli CIC, bukan intensitas yang disetarakan dengan D39.

| Kondisi | RF | XGB |
|---|---:|---:|
| Carpet | 114/148 (77,03%) | 99/148 (66,89%) |
| Uniform | 59/74 | 54/74 |
| Skewed | 55/74 | 45/74 |
| Empat target | 2/18 | 2/18 |
| Focused | 1/37 | 0/37 |
| Background | 1/37 | 0/37 |

Alarm RF focused terjadi pada pasangan yang sudah memicu alarm tanpa injeksi. Pada 24 dari 148 varian carpet, jumlah tujuan aktual lebih kecil daripada rancangan. Gunakan `actual` untuk jumlah tujuan injeksi yang teramati, bukan `targets` atau `n_unique_dst` gabungan.

Dibandingkan MAWI D39, recall lebih rendah 11,67 poin persentase untuk RF dan 19,20 untuk XGB. Perubahan sumber, latar, volume, durasi dan komposisi target terjadi bersamaan. Selisih ini tidak dapat diatribusikan hanya ke pergantian dataset. Ada 37 menit sumber, bukan 148 observasi independen. NTP menyumbang 19 menit, SYN hanya satu, LDAP dua dan SSDP tiga. Jangan menyimpulkan keunggulan per vektor dari sampel kecil.

CIC tidak masuk fitting RN, tetapi pernah dipakai di jalur thesis. Ketiga hari DEV pernah dianalisis. Hasil ini tidak membuktikan deteksi carpet alami atau performa deployment Suricata.

## Reproduksi

Perintah berikut membutuhkan skrip dan data pada worktree evaluasi lokal. Salinan laporan di GitHub tidak cukup untuk menjalankannya. Gunakan Git Bash dari worktree evaluasi. Perintah pertama khusus reanalisis post-hoc data D39 yang sudah dibuka. Cache lokal `verified.parquet` tidak masuk Git. Skrip kedua dan ketiga menulis hasil tambahan di direktori ini.

```bash
PY=../skripsyit_part2/.venv/Scripts/python.exe
"$PY" -B scripts/eval_d39.py ../skripsyit_part2 --reanalyse-opened-test
"$PY" -B scripts/eval_metrics.py ../skripsyit_part2
"$PY" -B scripts/eval_cic.py ../skripsyit_part2
```

Lihat [protokol](protocol.md) untuk aturan analisis, `metrics.csv`, `rates.csv`, `events.csv`, `errors.csv` dan `importance.csv` untuk MAWI, serta `cic_rates.csv` dan `cic_windows.csv` untuk rincian CIC. Kolom RF dan XGB di `cic_rates.csv` adalah proporsi alarm; rincian selain `kind` hanya mencakup carpet.
