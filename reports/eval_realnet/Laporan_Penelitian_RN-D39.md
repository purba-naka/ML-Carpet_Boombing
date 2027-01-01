# Laporan penelitian: deteksi DDoS Carpet Bombing dengan Random Forest dan XGBoost

**Versi model:** RealNet RN-D39 · **Tanggal laporan:** 23 Desember 2026

**Cakupan:** evaluasi offline, pengujian lintas dataset, dan status implementasi Suricata IDS.

## 1. Ringkasan hasil

Pada 1.975 jendela uji dengan latar trafik nyata MAWI, **Random Forest (RF) mendeteksi 714 dari 805 jendela carpet (88,70%) dan 116 dari 120 penempatan serangan (96,67%)**. XGBoost (XGB) mendeteksi 693 jendela dan 115 penempatan. Pada ambang yang dikunci, RF mendeteksi 21 jendela carpet lebih banyak, tetapi menghasilkan 13 alarm tambahan pada kelas negatif.

Dalam eksperimen validasi RF, penggunaan baseline historis menurunkan tingkat alarm latar dari 11,47% menjadi 2,16%, sementara recall turun 0,81 poin persentase. Pada rekonstruksi serangan dari CIC-DDoS2019, recall mencapai 77,03% untuk RF dan 66,89% untuk XGB. Kedua model paling sering melewatkan serangan dengan sedikit target.

RF dipilih sebagai model utama karena penelitian memprioritaskan deteksi serangan. XGB menghasilkan lebih sedikit alarm pada kelas negatif dan lebih cepat pada pengujian inferensi batch. **Hasil offline ini belum mengukur akurasi atau latensi sensor Suricata di VM.**

## 2. Tujuan dan rancangan penelitian

Penelitian menilai kemampuan RF dan XGB untuk membedakan serangan yang tersebar ke banyak tujuan dalam satu subnet (*carpet*) dari trafik latar dan serangan terpusat (*focused*). Penelitian juga menguji kontribusi baseline historis terhadap kemampuan model membedakan ketiga kondisi tersebut.

### Data dan pembagian eksperimen

| Tahap | Sumber dan fungsi | Jendela | Carpet |
|---|---|---:|---:|
| Training | 1.544 PNETLab dan 3.232 MAWI, termasuk injeksi | 4.776 | 1.576 |
| Validasi | MAWI untuk evaluasi dan pemilihan ambang | 990 | 369 |
| Uji utama | Empat hari MAWI dengan injeksi PNETLab | 1.975 | 805 |
| Uji sekunder B | PNETLab, lingkungan terkontrol | 763 | 84 |
| Uji sekunder C | PNETLab, lingkungan terkontrol | 59 | 23 |
| Uji tambahan CIC | Rekonstruksi CIC pada tiga hari MAWI D36 DEV | 222 | 148 |

Setiap baris memiliki tujuan berbeda. Hasilnya tidak digabung menjadi satu angka akurasi. CIC pernah digunakan pada jalur penelitian *Thesis-scope* dengan 45 fitur, tetapi tidak digunakan untuk melatih model RN-D39 dengan 22 fitur.

### Konfigurasi model final

- **Unit observasi:** satu subnet tujuan IPv4 `/24` per 60 detik. Metode *spread* membagi paket dan byte arah maju berdasarkan lama irisan flow dengan setiap jendela.
- **Fitur:** 12 fitur agregat, 8 fitur perubahan terhadap baseline, dan 2 fitur intensitas. Fitur mencakup jumlah tujuan dan sumber unik, distribusi tujuan, volume, serta konsentrasi trafik.
- **Baseline historis:** kuantil ke-20 dari 5–60 interval sebelumnya untuk subnet yang sama. Jendela saat ini tidak disertakan. Interval kosong dalam segmen bernilai nol. Untuk nilai saat ini `X` dan baseline `B`, rasio dihitung sebagai `X/(B+1)` dan selisih sebagai `X-B`.
- **Ambang:** RF 0,5833 dan XGB 0,7097. Ambang dipilih pada validasi dengan sasaran tingkat alarm latar sekitar 1%, lalu dikunci sebelum uji utama.

| Parameter utama | RF | XGB |
|---|---|---|
| Jumlah estimator | 200 | 100 |
| Kedalaman maksimum | 6 | 3 |
| Konfigurasi lain | `min_samples_leaf=2`, `min_samples_split=5`, `max_features=sqrt`, `class_weight=balanced` | `learning_rate=0.03`, `subsample=0.85`, `colsample_bytree=0.70`, `gamma=0.5`, `reg_lambda=0.5` |

RF menjalani penyetelan khusus RealNet, sedangkan XGB mewarisi konfigurasi D32. Perbandingan berlaku untuk konfigurasi dan ambang yang diuji, bukan untuk semua kemungkinan konfigurasi kedua algoritma.

## 3. Evaluasi utama pada MAWI

Empat hari pengujian adalah 5 Februari, 25 Maret, 10 Juni, dan 1 Agustus 2023. Dari 1.975 jendela, 805 berlabel carpet, 386 focused, dan 784 latar. Kelas positif adalah carpet. Kelas negatif mencakup focused dan latar.

| Metrik | RF | XGB |
|---|---:|---:|
| True positive (TP) | 714 | 693 |
| False negative (FN) | 91 | 112 |
| True negative (TN) | 1.138 | 1.151 |
| False positive (FP) menurut label evaluasi | 32 | 19 |
| Accuracy | 93,77% | 93,37% |
| Precision | 95,71% | 97,33% |
| Recall | 88,70% | 86,09% |
| F1-score | 92,07% | 91,36% |
| Specificity | 97,26% | 98,38% |
| False positive rate biner | 2,74% | 1,62% |
| ROC-AUC | 0,9692 | 0,9683 |
| Average precision (AP) | 0,9692 | 0,9687 |
| Alarm pada latar | 8/784 (1,02%) | 4/784 (0,51%) |
| Alarm pada focused | 24/386 (6,22%) | 15/386 (3,89%) |

AP merangkum hubungan precision dan recall, bukan luas kurva dengan aturan trapesium. Tingkat alarm latar memakai penyebut 784, sedangkan FPR biner memakai seluruh 1.170 jendela negatif. Trafik latar MAWI tidak dijamin sepenuhnya bersih, sehingga alarm latar bukan otomatis kesalahan yang terkonfirmasi.

RF memenuhi 5 dari 7 sasaran evaluasi R7. Dua sasaran yang tidak tercapai adalah alarm latar maksimal 1% dan proyeksi maksimal 0,5 alarm per `/24` per jam. Keduanya berasal dari delapan alarm yang sama. Menurut penanda MAWILab, empat alarm muncul pada 739 jendela tanpa penanda dan empat pada 45 jendela *suspicious*.

Pada ambang pembanding 0,5, recall RF adalah 91,06% dan XGB 91,68%, dengan alarm latar masing-masing 2,17% dan 3,44%. Perubahan urutan recall menunjukkan pentingnya ambang keputusan dalam membandingkan model.

### Deteksi per penempatan serangan

Satu penempatan dihitung terdeteksi apabila sedikitnya satu jendela yang memenuhi syarat memicu alarm. Setiap penempatan dirancang berlangsung tujuh menit. Semua penempatan memiliki setidaknya satu jendela yang lolos filter.

| Kondisi | Jendela yang lolos | RF | XGB |
|---|---:|---:|---:|
| Carpet terdeteksi | 805/840 | 116/120 (96,67%) | 115/120 (95,83%) |
| Focused dengan alarm | 386/399 | 10/57 (17,54%) | 8/57 (14,04%) |

RF melewatkan empat penempatan carpet dan XGB lima. Angka 96,67% tidak berarti RF mendeteksi 96,67% menit serangan. Satu run sumber juga dapat digunakan pada beberapa penempatan.

### Kesalahan dan variasi hasil

Median kenaikan jumlah tujuan unik terhadap baseline pada jendela carpet yang terlewat hanya 6 untuk kedua model. Pada jendela yang terdeteksi, mediannya 28,6 untuk RF dan 28,8 untuk XGB. Pola ini menunjukkan kaitan antara penyebaran tujuan yang terbatas dan kegagalan deteksi, tetapi tidak membuktikan sebab-akibat.

| Target rancangan injeksi MAWI | Recall RF |
|---|---:|
| Kurang dari 8 | 54,17% |
| 8–15 | 80,86% |
| 16–31 | 95,88% |
| 32 atau lebih | 96,15% |

Pada sasaran intensitas 0,5×, 2×, dan 10×, recall RF masing-masing 83,44%, 92,31%, dan 91,87%. Angka intensitas adalah sasaran desain, bukan jaminan volume aktual. Faktor skala injeksi dibatasi maksimum 1.

## 4. Kontribusi baseline dan fitur

Eksperimen berikut membandingkan RF pada **data validasi dengan ambang tetap 0,5**, bukan data uji utama pada ambang 0,5833.

| Metrik | Tanpa baseline | Dengan baseline | Perubahan |
|---|---:|---:|---:|
| Alarm latar | 11,47% | 2,16% | −9,31 poin persentase |
| Alarm focused | 45,91% | 23,90% | −22,01 poin persentase |
| Recall | 88,89% | 88,08% | −0,81 poin persentase |

Baseline mengurangi alarm latar sekitar 81,2% secara relatif dan alarm focused sekitar 47,9%. Eksperimen ini mengukur kontribusi tambahan baseline di atas fitur agregasi, bukan efek agregasi `/24` secara terpisah.

Kedua model menempatkan tiga fitur berikut pada urutan teratas:

1. `n_unique_dst_delta`: perubahan jumlah tujuan unik dibandingkan baseline.
2. `dst_entropy`: tingkat penyebaran trafik di antara tujuan.
3. `concentration_ratio`: tingkat pemusatan trafik pada tujuan tertentu.

RF menggunakan penurunan impurity, sedangkan XGB menggunakan gain ternormalisasi. Urutannya dapat dibandingkan, tetapi besar nilai kepentingan kedua model tidak berada pada skala yang sama.

## 5. Generalisasi, ketidakpastian, dan waktu inferensi

| Average precision | RF | XGB |
|---|---:|---:|
| Training | 0,9875 | 0,9760 |
| Cross-validation | 0,9407 | 0,9409 |
| Validasi | 0,9547 | 0,9531 |
| Uji utama | 0,9692 | 0,9687 |
| Selisih training dan uji utama | 0,0183 | 0,0073 |

Selisih AP relatif kecil, tetapi tidak membuktikan bahwa model bebas overfitting. Distribusi kelas berbeda dan seluruh 35 ID run sumber uji utama juga terdapat pada training PNETLab. Sebanyak 34 dari 35 ID tersebut muncul dalam injeksi MAWI training, mencakup 172 dari 177 penempatan uji. Uji utama terutama mengukur kemampuan model menghadapi latar baru.

### Interval kepercayaan eksploratif 95% untuk recall

| Unit bootstrap | RF | XGB |
|---|---:|---:|
| Empat hari MAWI | 84,33–95,11% | 82,00–92,72% |
| 21 run sumber carpet | 79,44–94,70% | 76,05–93,34% |

Analisis menggunakan 5.000 pengambilan sampel ulang per kelompok dengan seed 39. Kedua interval mencerminkan sumber variasi berbeda, bukan koreksi simultan. Empat hari uji terlalu sedikit untuk kesimpulan populasi yang kuat.

### Waktu inferensi

| Durasi satu batch 1.975 jendela | RF | XGB |
|---|---:|---:|
| Median | 37,96 ms | 1,53 ms |
| Persentil ke-95 | 41,08 ms | 2,09 ms |

Pengukuran dilakukan setelah pemanasan, sebanyak 30 pemanggilan `predict_proba` di mesin pengembangan. Waktu ini tidak mencakup pengumpulan trafik, pembentukan fitur, periode tunggu, atau pengiriman alarm.

## 6. Uji sekunder dan pengujian lintas dataset

| Lingkungan | Recall RF | Recall XGB |
|---|---:|---:|
| PNETLab B | 84/84 (100,00%) | 79/84 (94,05%) |
| PNETLab C | 22/23 (95,65%) | 21/23 (91,30%) |
| Serangan PNETLab pada MAWI D39 | 714/805 (88,70%) | 693/805 (86,09%) |
| Rekonstruksi CIC pada MAWI DEV | 114/148 (77,03%) | 99/148 (66,89%) |

PNETLab B dan C merupakan uji sekunder terkontrol. Keduanya sudah pernah digunakan untuk evaluasi D32. Hasil tersebut tidak menggantikan uji utama pada latar trafik nyata.

### Rancangan rekonstruksi CIC-DDoS2019

Pengujian tambahan menggunakan 37 menit sumber dari enam vektor CIC dan 37 subnet berbeda pada MAWI tanggal 15 Januari, 1 April, dan 1 Juli 2023. Ketiga hari D36 DEV terpisah dari fitting dan kalibrasi RN, tetapi sudah pernah dianalisis. Tidak tersedia hari MAWI lokal yang sepenuhnya baru.

Setiap menit sumber dipasangkan dengan satu latar beserta riwayat asli subnetnya. Enam kondisi yang dinilai adalah satu latar tanpa injeksi, satu focused, dan empat varian carpet dari dua jumlah target dengan distribusi uniform dan skewed. Volume paket gabungan sama antarvarian serangan dalam setiap pasangan. Rekonstruksi berlangsung offline tanpa mengirim trafik ke jaringan.

| Kondisi | Jendela | RF | XGB |
|---|---:|---:|---:|
| Latar dengan alarm | 37 | 1 (2,70%) | 0 (0,00%) |
| Focused dengan alarm | 37 | 1 (2,70%) | 0 (0,00%) |
| Carpet terdeteksi | 148 | 114 (77,03%) | 99 (66,89%) |
| Carpet uniform | 74 | 59 (79,73%) | 54 (72,97%) |
| Carpet skewed | 74 | 55 (74,32%) | 45 (60,81%) |

Uniform dan skewed adalah bagian dari 148 jendela carpet, bukan tambahan di luar total 222 jendela. Alarm focused RF muncul pada pasangan yang sudah memicu alarm tanpa injeksi.

### Recall berdasarkan jumlah target rancangan

| Target | Jendela | RF | XGB |
|---:|---:|---:|---:|
| 4 | 18 | 11,11% | 11,11% |
| 8 | 26 | 65,38% | 50,00% |
| 12 | 22 | 72,73% | 68,18% |
| 16 | 22 | 90,91% | 90,91% |
| 32 | 22 | 95,45% | 77,27% |
| 64 | 20 | 100,00% | 80,00% |
| 128 | 18 | 100,00% | 88,89% |

Pada 24 dari 148 varian, jumlah tujuan serangan yang benar-benar teramati lebih kecil daripada rancangan. Hasil di atas tidak menetapkan jumlah minimum target yang menjamin deteksi.

### Recall berdasarkan vektor CIC

| Vektor | Menit sumber | RF | XGB |
|---|---:|---:|---:|
| DNS | 6 | 70,83% | 33,33% |
| LDAP | 2 | 62,50% | 50,00% |
| NTP | 19 | 76,32% | 73,68% |
| SSDP | 3 | 83,33% | 75,00% |
| UDP | 6 | 83,33% | 75,00% |
| SYN | 1 | 100,00% | 100,00% |

NTP menyumbang 19 dari 37 menit sumber. Angka SYN berasal dari satu menit saja. Keempat varian per menit saling terkait, sehingga 148 jendela carpet tidak dapat dianggap sebagai 148 observasi independen.

Dibandingkan dengan D39, recall turun 11,67 poin persentase untuk RF dan 19,20 untuk XGB. Selain sumber serangan, latar, durasi, volume, dan komposisi target juga berubah. Median volume gabungan CIC mencapai 776.593 paket per jendela, sedangkan median latar 461 paket. Uji CIC menggunakan satu menit, bukan penempatan tujuh menit. Selisih performa tidak dapat dikaitkan hanya dengan pergantian dataset.

## 7. Implementasi Suricata IDS

Alur pemrosesan: **trafik jaringan → Suricata → flow EVE JSON → adapter Python → fitur RN-D39 → RF → skor dan alarm**.

Adapter berjalan sebagai layanan eksternal pada VM yang sama, bukan plugin native Suricata. Sistem mendeteksi dan mencatat alarm tanpa memblokir trafik. Alarm ditahan selama baseline belum tersedia. Periode tunggu 120 detik setelah akhir jendela bukan jaminan latensi maksimum dua menit.

| Tahap | Bukti dan status |
|---|---|
| Uji regresi R3 | 112 tes otomatis lulus; smoke test Docker Linux berhasil. |
| Replay sintetis terdahulu | 33.620 flow menghasilkan 84 jendela dan 22 alarm yang cocok dengan referensi. Bukti ini hanya berlaku untuk EVE sintetis. |
| VM, 22 Desember | Satu alarm LIVE05. Dari 19 jendela yang beririsan dengan skenario, 10 memiliki skor dan satu memiliki riwayat siap. |
| Uji kolektor, 24 Desember | Duplikasi keluaran EVE direproduksi. Setelah deduplikasi, paket dan byte masih berbeda dari CICFlowMeter. |
| Uji lokal R3, 29 Desember | Seluruh 16 jendela memperoleh skor dan total 76.500 paket cocok dengan catatan trafik. Tiga alarm berasal dari satu skenario tersebar. |
| [VM R3, 1 Januari 2027](Laporan_Implementasi_24_Desember.md#9-uji-fungsional-r3-pada-vm-1-januari-2027) | Menurut laporan tim, 4 dari 5 skenario tersebar terdeteksi (4 UDP terdeteksi, 1 TCP-SYN terlewat). Kedua skenario terpusat tidak memicu alarm. Hasil per skenario pada jendela pilihan ini belum diverifikasi terhadap log Januari. |
| Evaluasi operasional | Akurasi, latensi end-to-end, CPU, RAM, packet drop, serta waktu respons pada versi adapter terbaru belum terukur di VM. Pada PCAP 24 Desember, paket dan byte Suricata belum setara dengan CICFlowMeter. |

**Contoh alarm yang dilaporkan tim:** 22 Desember 2026 pukul 18.01 UTC, subnet `198.51.100.0/24`, skor 0,7918 pada ambang 0,5833. Sensor mencatat 7 tujuan unik, 1 sumber, 19.924 flow, dan 20.314 paket. Kedua jumlah terakhir kemungkinan terhitung ganda karena Suricata menulis setiap flow dua kali. Rekonstruksi tanpa salinan memberi perkiraan 9.962 flow, 10.157 paket, dan skor 0,7843, tetap di atas ambang. Rincian ada di [audit implementasi](Laporan_Implementasi_24_Desember.md). Tujuh tujuan teramati tidak sama dengan 32 target rancangan. Satu alarm menunjukkan fungsi pencatatan berjalan, bukan bukti akurasi deployment.

Untuk menuntaskan evaluasi VM, tim perlu mencocokkan `scores.jsonl`, `alerts.jsonl`, dan log layanan dengan catatan waktu serta label eksperimen. Pengujian berikutnya juga perlu membandingkan hasil collector pada PCAP yang sama dan mengukur waktu hingga `scored_at`, pemakaian sumber daya, serta packet drop.

## 8. Verifikasi dan batas klaim

Reanalisis tambahan dilakukan setelah hasil D39 diketahui (*post-hoc*). Hash kedua model dan deklarasi cocok dengan sumber lama. Pemeriksaan berhasil mencocokkan urutan 22 fitur, manifest 177 penempatan, identitas 1.975 jendela, skor RF per baris dengan toleransi absolut `1e-8`, alarm RF, dan matriks kedua model. Untuk XGB, referensi lama hanya tersedia pada tingkat agregat. Sebanyak 104 pengujian otomatis lulus pada cabang evaluasi, terpisah dari pengujian cabang integrasi.

Tidak ada pelatihan ulang, penyetelan ulang ambang, atau perubahan model final. Hasil utama, uji CIC, dan laporan VM menjawab pertanyaan berbeda:

- **MAWI D39:** kemampuan mendeteksi pola serangan PNETLab pada latar hari lain, dengan penggunaan ulang run sumber.
- **CIC:** kemampuan menghadapi sumber serangan di luar fitting RN melalui rekonstruksi trafik single-target. Pengujian ini tidak membuktikan deteksi carpet alami atau independensi penuh sepanjang penelitian.
- **Suricata:** kelayakan fungsional awal. Kinerja operasional masih memerlukan pengukuran dengan ground truth.

## 9. Kesimpulan dan tindak lanjut

Pada ambang final, RF memberikan recall dan F1 lebih tinggi, sedangkan XGB memberikan precision lebih tinggi, lebih sedikit alarm latar, dan inferensi batch lebih cepat. Temuan paling kuat tentang kontribusi metode berasal dari eksperimen validasi: baseline historis menurunkan alarm latar sebesar 9,31 poin persentase dengan penurunan recall 0,81 poin persentase.

Keterbatasan yang konsisten pada MAWI dan CIC adalah deteksi serangan dengan sedikit tujuan. Untuk Bab IV, sajikan hasil utama, kontribusi baseline, uji CIC, dan implementasi sensor secara terpisah. Untuk Bab V, tekankan batas generalisasi dan prioritaskan validasi VM sebelum menyimpulkan efektivitas operasional.

## Lampiran: lokasi bukti dan reproduksi

### Bukti yang tersedia di repositori

| Dokumen atau artefak | Isi |
|---|---|
| [Deklarasi RN-D39](../../models/rn_declaration.json) | Urutan fitur, parameter, dan ambang final |
| [Hasil uji final](../realnet/final/) | Evaluasi MAWI dan PNETLab B/C, manifest penempatan, dan sasaran R7 |
| [Metrik validasi](../realnet/train/cv_val_metrics.csv) | Validasi, validasi silang, dan perbandingan kelompok fitur |
| [Protokol tambahan](protocol.md) dan [ringkasan hasil](summary.md) | Metode reanalisis MAWI dan rekonstruksi CIC |
| [Audit implementasi](Laporan_Implementasi_24_Desember.md) | Pengujian VM dan perbandingan kolektor |

### Artefak lokal

Data mentah, cache prediksi, CSV hasil reanalisis, dan skrip reanalisis tambahan
masih berada di worktree evaluasi lokal. Lihat [cara reproduksi](summary.md#reproduksi)
untuk prasyarat. Jangan menjalankan ulang `scripts/run_rn_final.py` untuk membuat
ulang laporan ini: hasil uji final D39 sudah dibuka.
