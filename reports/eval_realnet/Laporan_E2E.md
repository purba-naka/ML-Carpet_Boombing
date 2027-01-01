# Deteksi DDoS Carpet Bombing: dari rekaman trafik hingga alarm Suricata

Laporan ini membahas eksperimen utama dengan 22 fitur. **Random Forest mendeteksi 714 dari 805 jendela serangan tersebar (88,70%) pada uji offline**, sedangkan XGBoost mendeteksi 693 (86,09%). Random Forest dipilih untuk prototipe karena cakupan deteksinya lebih tinggi, dengan konsekuensi 13 alarm tambahan pada kelas negatif. Hasil ini bukan ukuran akurasi sensor di jaringan produksi.

Dokumen ini menggunakan istilah *eksperimen utama* dan *model akhir*. `RealNet` adalah nama jalur pengembangan di repositori dan `RN-D39` adalah ID konfigurasi yang dievaluasi, bukan nama algoritma baru. Eksperimen pendahuluan 45 fitur tidak dibahas di sini.

## 1. Pertanyaan penelitian dan unit pengamatan

Bagaimana membedakan lonjakan trafik yang tersebar ke banyak alamat dalam satu subnet dari trafik yang terkonsentrasi pada satu tujuan atau aktivitas latar biasa? Jika tiap alamat diamati sendiri, peningkatan kecil pada banyak alamat dapat terlewat. Karena itu, model menilai **satu subnet tujuan IPv4 `/24` selama 60 detik**, bukan satu paket, flow, atau alamat IP.

| Kondisi | Label eksperimen | Arti alarm |
|---|---:|---|
| Carpet bombing | 1 | Model mengenali serangan tersebar. |
| Serangan terpusat (*focused*) | 0 | Model mengira serangan terpusat sebagai serangan tersebar. |
| Trafik latar tanpa penyisipan | 0 | Model menandai trafik latar. Penyebab sebenarnya perlu diperiksa. |

Serangan terpusat tetap merupakan serangan. Kelasnya negatif karena sasaran klasifikasi secara khusus adalah carpet bombing. Trafik MAWI tanpa penyisipan juga tidak dijamin bebas dari anomali alami.

Dua jalur berikut menggunakan definisi fitur yang sama, tetapi memperoleh flow dari kolektor berbeda:

- **Eksperimen offline:** rekaman trafik → CICFlowMeter → pembersihan dan pelabelan → agregasi dan riwayat → 22 fitur → pelatihan, validasi, lalu pengujian.
- **Prototipe IDS:** salinan trafik → Suricata → event flow EVE → adapter Python → agregasi dan riwayat → 22 fitur → Random Forest yang sudah dilatih → skor dan alarm.

## 2. Sumber data dan pembentukan label

### 2.1 Rekaman laboratorium PNETLab

Rekaman laboratorium menyediakan contoh trafik normal, trafik normal yang sulit dibedakan, serta serangan terpusat dan tersebar. Tim mencocokkan waktu dan subnet tujuan pada rekaman dengan catatan pelaksanaan skenario (*run*). Catatan tersebut menentukan jenis skenario. Identitas penyerang dan ID skenario membantu pemeriksaan label, tetapi tidak menjadi masukan model.

Alur pengolahan memeriksa kesesuaian tangkapan dengan catatan skenario, membaca hasil ekstraksi flow, lalu menandai jendela yang tidak layak, misalnya akibat skenario gagal atau irisan waktu yang hanya sebagian. Tabel PNETLab menggabungkan fitur, label, dan partisi melalui kunci subnet dan waktu. Jeda lebih dari 600 detik memisahkan segmen riwayat. Rekaman B dan C digunakan untuk uji sekunder, bukan untuk menghitung hasil utama MAWI.

Rujukan: [validasi dan pelabelan rekaman](../../README.md) dan [penyusunan tabel PNETLab](../../scripts/rn_pnet_table.py).

### 2.2 Trafik internet MAWI

MAWI menyediakan latar trafik internet nyata. Penelitian menyisipkan flow serangan dari laboratorium secara offline sehingga waktu, jenis, dan subnet skenario diketahui. **Yang berasal dari internet nyata adalah trafik latarnya.** Hasil gabungan ini bukan kumpulan insiden carpet bombing alami yang telah dikonfirmasi.

| Peran | Tanggal rekaman MAWI (tahun-bulan-hari) |
|---|---|
| Pelatihan | 2023-01-10, 2023-03-10, 2023-05-05, 2023-05-20, 2023-06-25, 2024-01-01 |
| Validasi | 2023-02-25, 2023-04-15 |
| Uji utama | 2023-02-05, 2023-03-25, 2023-06-10, 2023-08-01 |
| Pengembangan dan latar uji tambahan CIC | 2023-01-15, 2023-04-01, 2023-07-01 |

Pemisahan berdasarkan hari mencegah hari yang sama masuk ke beberapa partisi utama. Ini bukan pengujian kronologis yang menempatkan seluruh hari uji setelah hari pelatihan.

Pembaca CSV memilih tujuan IPv4, mengubah waktu yang valid menjadi detik sejak epoch, dan mengonversi kolom numerik. Nilai negatif atau tak hingga pada statistik flow dan durasi ditandai kosong. Jumlah paket dan byte arah maju yang hilang diisi nol dan nilai negatif dibatasi ke nol.

Status kelayakan jendela ditentukan dari latar sebelum penyisipan. Jendela dengan kurang dari 20 bagian flow, menit pertama, serta jendela yang berakhir melewati batas 120 detik sebelum akhir rekaman dikeluarkan. Analisis utama menggunakan jendela berstatus `ok` dengan riwayat siap. Pada pelatihan dan validasi, subnet bertanda `anomalous` dari MAWILab disisihkan. Penanda MAWILab bukan label kebenaran untuk carpet bombing.

### 2.3 Penyisipan pada tingkat flow

1. Pilih subnet dengan sedikitnya 20 bagian flow pada **setiap** menit ke-1 sampai ke-12, dihitung dari awal rekaman sebagai menit ke-0. Hitung median paket per menit pada menit ke-1 sampai ke-5.
2. Buat tiga varian terpisah per subnet. Untuk setiap varian, pilih skenario tersebar dengan peluang 2/3 atau terpusat dengan peluang 1/3. Peluang ini tidak menetapkan jumlah akhir masing-masing kelas.
3. Geser cuplikan sumber ke awal menit ke-6 untuk rentang tujuh menit. Petakan setiap tujuan berbeda ke alamat berbeda dalam subnet yang dipilih agar pola sebarannya tetap terwakili.
4. Pilih sasaran intensitas 0,5, 2, atau 10 kali median latar. Jika volume sumber lebih besar, kurangi flow atau skala jumlah paket dan byte sesuai karakteristik flow. Sumber yang lebih lemah tidak digandakan. Intensitas aktual karena itu dapat lebih rendah dari sasaran.
5. Gabungkan flow varian dengan latar asli, lalu hitung ulang fitur dan riwayat. Label berasal dari rancangan skenario, bukan batas jumlah tujuan atau nilai entropy. Simpan juga latar tanpa penyisipan sebagai pembanding.

Tiga varian berbagi latar, sehingga bukan tiga rekaman internet independen. Lihat [pembaca MAWI](../../src/carpet/mawi.py), [pembentukan varian](../../scripts/rn_mawi_tables.py), dan [aturan penyisipan](../../src/carpet/realnet.py).

## 3. Dari flow menjadi satu baris model

### 3.1 Pembagian waktu dan agregasi

Setiap flow menyumbang paket dan byte arah maju ke subnet tujuan. Metode *spread* membagi jumlah tersebut secara proporsional terhadap lama irisan flow dengan setiap menit, sambil mempertahankan total bilangan bulat. Flow tanpa durasi yang dapat digunakan tetap berada di menit awal.

Contoh ilustratif: flow 40 detik dari 10:00:50 hingga 10:01:30 membawa 400 paket dan 40.000 byte. Menit pertama menerima 100 paket dan 10.000 byte, menit kedua 300 paket dan 30.000 byte. Ini perkiraan berdasarkan durasi, bukan pengukuran waktu kedatangan tiap paket. Satu flow tersebut menyumbang satu bagian pada masing-masing menit.

Sistem mengelompokkan bagian flow menurut subnet, waktu, sumber, dan tujuan. Dari pasangan sumber–tujuan itu sistem menghitung jumlah paket per tujuan, distribusi paket, dan statistik subnet. Alamat mentah tidak masuk ke vektor model.

### 3.2 Kamus 22 fitur

Tabel ini mengelompokkan fitur menurut fungsi. Saat inferensi, urutan kolom harus mengikuti [deklarasi model](../../models/rn_declaration.json), bukan urutan tampilan tabel.

| Fitur agregat | Definisi dalam satu subnet-menit |
|---|---|
| `n_unique_dst` | Jumlah alamat tujuan berbeda. |
| `dst_entropy` | Entropy Shannon dalam bit dari proporsi paket per tujuan. Nilai meningkat ketika paket lebih merata pada banyak tujuan. |
| `dst_entropy_norm` | Entropy dibagi log₂ jumlah tujuan, atau nol untuk satu tujuan. |
| `concentration_ratio` | Paket pada tujuan tersibuk dibagi total paket. |
| `total_pkts` | Total paket arah maju. |
| `total_bytes` | Total byte arah maju. |
| `mean_pkts_per_dst` | Total paket dibagi jumlah tujuan berbeda. |
| `max_pkts_per_dst` | Jumlah paket terbesar yang diterima satu tujuan. |
| `n_unique_src` | Jumlah alamat sumber berbeda. |
| `n_src_dst_pairs` | Jumlah pasangan sumber dan tujuan berbeda. |
| `udp_ratio` | Paket UDP dibagi seluruh paket, bukan proporsi flow UDP. |
| `n_flows` | Jumlah bagian flow yang berkontribusi. |

Untuk setiap besaran berikut, sistem menghitung nilai acuan `B` berupa persentil ke-20 dari **5 hingga 60 interval sebelumnya** pada subnet dan segmen yang sama. Interval kosong di dalam segmen bernilai nol. Menit yang sedang dinilai tidak ikut dalam acuan. Dengan nilai saat ini `X`, rasio adalah `X/(B+1)` dan delta adalah `X-B`. Penambahan satu menjaga penyebut tetap positif ketika acuan nol.

| Besaran | Rasio | Selisih |
|---|---|---|
| Tujuan unik | `n_unique_dst_ratio` | `n_unique_dst_delta` |
| Entropy ternormalisasi | `dst_entropy_norm_ratio` | `dst_entropy_norm_delta` |
| Total paket | `total_pkts_ratio` | `total_pkts_delta` |
| Sumber unik | `n_unique_src_ratio` | `n_unique_src_delta` |

Dua fitur intensitas melengkapi 12 fitur agregat dan delapan fitur riwayat:

- `bytes_per_dst`: total byte dibagi jumlah tujuan berbeda.
- `top20_share`: proporsi paket menuju 20% alamat tujuan tersibuk. Jumlah alamat dibulatkan ke atas, sehingga untuk 37 tujuan digunakan delapan tujuan tersibuk.

Implementasi: [pembagian flow](../../src/carpet/windows.py), [agregasi](../../src/carpet/features.py), serta [riwayat dan intensitas](../../src/carpet/realnet.py).

### 3.3 Mengapa menggunakan riwayat?

Sebaran yang luas dapat terjadi pada subnet yang memang sibuk. Riwayat menunjukkan seberapa jauh kondisi sekarang berbeda dari aktivitas subnet itu sendiri. Untuk mengukur kontribusinya, eksperimen ablation membandingkan konfigurasi RF pada **validasi dengan ambang tetap 0,5**, bukan pada data uji akhir.

| Konfigurasi | Carpet terdeteksi | Alarm latar | Alarm terpusat |
|---|---:|---:|---:|
| 14 fitur tanpa riwayat | 328/369 | 53/462 | 73/159 |
| 22 fitur dengan riwayat | 325/369 | 10/462 | 38/159 |

Penambahan riwayat mengurangi 78 alarm kelas negatif dengan konsekuensi tiga deteksi positif lebih sedikit. Manfaat dua fitur intensitas lebih kecil. Pemilihan 22 fitur mempertimbangkan konsistensi data antarsumber dan kelayakan penerapan, bukan klaim bahwa jumlah ini optimal untuk semua jaringan. Konsep hubungan antar-flow sejalan dengan DoLLM, tetapi daftar fitur dan aturan riwayat merupakan rancangan penelitian ini.

## 4. Pelatihan, validasi, dan penguncian model

| Tahap | Jumlah jendela | Positif | Fungsi |
|---|---:|---:|---|
| Pelatihan | 4.776 | 1.576 | Mempelajari pola dari 1.544 jendela PNETLab dan 3.232 jendela MAWI termasuk varian. |
| Validasi | 990 | 369 | Membandingkan konfigurasi dan menentukan ambang. |
| Uji utama | 1.975 | 805 | Mengukur hasil pada empat hari MAWI yang terpisah. |

Pelatihan menggunakan enam lipatan validasi silang berkelompok. Setiap hari MAWI pelatihan ditempatkan pada satu lipatan. Rekaman serangan PNETLab mengikuti lipatan hari yang menerima penyisipannya. Kelompok latar PNETLab lainnya dibagikan antarlipatan. Pemeriksaan menemukan bahwa tidak ada satu hari MAWI atau ID rekaman serangan yang muncul di lebih dari satu lipatan. Aturan ini berlaku **di dalam validasi silang**, bukan jaminan bahwa sumber serangan uji utama sepenuhnya baru.

| Parameter | Random Forest (RF) | XGBoost (XGB) |
|---|---|---|
| Estimator; kedalaman maksimum | 200; 6 | 100; 3 |
| Pengaturan lain | `min_samples_leaf=2`, `min_samples_split=5`, `max_features=sqrt`, `class_weight=balanced` | `learning_rate=0.03`, `subsample=0.85`, `colsample_bytree=0.70`, `gamma=0.5`, `reg_lambda=0.5` |
| Ambang alarm akhir | 0,5833 | 0,7097 |

RF menggabungkan estimasi probabilitas dari banyak pohon. XGB menambahkan pohon secara bertahap untuk memperbaiki prediksi sebelumnya. Keduanya menerima 22 fitur yang sama, tetapi proses penyetelan berbeda. Dari sepuluh kandidat RF, kandidat pertama terpilih karena masih berada dalam satu galat baku dari rata-rata *average precision* (AP) terbaik. XGB memakai konfigurasi sebelumnya tanpa pencarian ulang khusus eksperimen ini.

Untuk setiap model, ambang dipilih sedikit di atas persentil ke-99 skor **462 jendela latar validasi**, dengan batas bawah 0,5. Tujuannya membatasi alarm latar pada validasi sekitar 1%. Ambang kemudian dikunci. Pencapaian sasaran pada validasi tidak menjamin hasil yang sama pada data uji.

Bukti: [kode pelatihan](../../scripts/rn_train.py), [kandidat RF](../realnet/train/tuning_rf.csv), [pilihan RF](../realnet/train/chosen.json), dan [metrik validasi](../realnet/train/cv_val_metrics.csv).

## 5. Hasil uji utama dan keputusan pemilihan model

Empat hari uji menghasilkan 805 jendela carpet, 386 jendela terpusat, dan 784 jendela latar. Tabel berikut menggunakan ambang akhir tiap model.

| Ukuran | RF | XGB |
|---|---:|---:|
| Positif benar / terlewat (TP / FN) | 714 / 91 | 693 / 112 |
| Negatif benar / alarm negatif (TN / FP) | 1.138 / 32 | 1.151 / 19 |
| Akurasi | 93,77% | 93,37% |
| Presisi | 95,71% | 97,33% |
| Recall | 88,70% | 86,09% |
| F1-score | 92,07% | 91,36% |
| ROC-AUC | 0,9692 | 0,9683 |
| Average precision | 0,9692 | 0,9687 |
| Alarm latar | 8/784 (1,02%) | 4/784 (0,51%) |
| Alarm terpusat | 24/386 (6,22%) | 15/386 (3,89%) |
| Penempatan carpet terdeteksi | 116/120 (96,67%) | 115/120 (95,83%) |

Pada RF, 32 alarm negatif terdiri atas delapan alarm latar dan 24 alarm terpusat. Angka 1,02% menggunakan penyebut 784, bukan seluruh 1.170 jendela negatif. Delapan alarm latar itu belum semuanya terkonfirmasi sebagai kesalahan pada trafik normal.

Satu penempatan dianggap terdeteksi jika sedikitnya satu menit yang memenuhi syarat menghasilkan alarm. Dari 120 penempatan selama tujuh menit, 805 dari 840 menit rancangan lolos penyaringan. Karena itu, **96,67% penempatan terdeteksi tidak sama dengan recall per menit 88,70%**.

RF mendeteksi 23 jendela positif yang dilewatkan XGB, sedangkan XGB mendeteksi dua yang dilewatkan RF. Selisih bersihnya 21 jendela. RF dipilih karena penelitian mengutamakan cakupan deteksi. XGB menghasilkan lebih sedikit alarm negatif dan presisi lebih tinggi. Perbandingan ini berlaku untuk konfigurasi dan ambang yang diuji.

### 5.1 Pemeriksaan tujuh kriteria RF

| Kriteria | Hasil | Status |
|---|---:|---|
| Alarm latar ≤ 1% | 1,02% | Belum tercapai |
| Alarm latar per subnet per jam ≤ 0,5 | 0,612 | Belum tercapai |
| Recall untuk sedikitnya delapan target ≥ 90% | 90,89% | Tercapai |
| Recall PNETLab B ≥ 95% | 84/84 | Tercapai |
| Recall PNETLab C ≥ 90% | 22/23 | Tercapai |
| Alarm negatif B ≤ 2% | 0/679 | Tercapai |
| Alarm negatif C ≤ 2% | 0/36 | Tercapai |

Dua kriteria yang tidak tercapai berasal dari delapan alarm latar yang sama. Nilai per jam merupakan normalisasi `8/784 × 60`, bukan pengamatan satu jam penuh pada VM. B dan C masing-masing mencakup 763 dan 59 jendela laboratorium. Keduanya tidak ditambahkan ke penyebut uji utama.

### 5.2 Fitur yang banyak digunakan model

Tiga nilai kepentingan fitur tertinggi pada RF adalah perubahan jumlah tujuan (`n_unique_dst_delta`, 21,60%), entropy tujuan (`dst_entropy`, 10,48%), dan konsentrasi paket (`concentration_ratio`, 7,48%). Ketiganya menggambarkan perubahan cakupan, pemerataan, dan dominasi satu tujuan. Nilai ini merangkum model secara keseluruhan, bukan hubungan sebab-akibat atau alasan pasti satu alarm.

Bukti: [metrik menurut ambang dan hari](../realnet/final/metrics.csv), [kriteria keberhasilan](../realnet/final/targets_R7.csv), [penempatan uji](../realnet/final/test_runs.csv), dan [analisis kesalahan](Laporan_Penelitian_RN-D39.md).

![Kurva ROC dan precision-recall pada pengujian utama](roc_pr.png)

## 6. Generalisasi dan pengujian lintas dataset

| Tahap | AP RF | AP XGB |
|---|---:|---:|
| Pelatihan | 0,9875 | 0,9760 |
| Validasi silang berkelompok | 0,9407 | 0,9409 |
| Validasi | 0,9547 | 0,9531 |
| Uji utama | 0,9692 | 0,9687 |

AP turun dari pelatihan ke validasi silang. Uji utama tidak memperlihatkan penurunan sebesar itu, tetapi **hari latar yang baru tidak berarti sumber serangannya baru**. Seluruh 35 rekaman sumber serangan uji pernah muncul pada bagian PNETLab pelatihan. Sebanyak 34 juga digunakan untuk penyisipan pada MAWI pelatihan, mencakup 172 dari 177 penempatan uji. Kesamaan sumber tidak membuktikan baris fitur identik, tetapi membatasi klaim bahwa model bebas overfitting.

Untuk memeriksa perubahan sumber, reanalisis setelah pengujian akhir menggunakan model dan ambang tetap. Sebanyak 37 menit sumber CIC-DDoS2019 dari enam vektor direkonstruksi menjadi empat varian tersebar per menit pada latar MAWI pengembangan. Setiap menit juga memiliki pembanding terpusat dan latar, menghasilkan 222 observasi. CIC tidak digunakan untuk melatih model akhir.

| Kondisi rekonstruksi | RF | XGB |
|---|---:|---:|
| Carpet terdeteksi | 114/148 (77,03%) | 99/148 (66,89%) |
| Alarm terpusat | 1/37 | 0/37 |
| Alarm latar | 1/37 | 0/37 |

Empat varian per menit berbagi sumber dan latar. Jumlah sumber efektif bukan 148 insiden independen. Penurunan recall menunjukkan keterbatasan pada skenario berbeda, tetapi desain ini tidak mengisolasi pengaruh pergantian sumber saja. Hasilnya bukan jaminan performa pada serangan baru. Lihat [protokol reanalisis](protocol.md) dan [rincian per vektor](Laporan_Penelitian_RN-D39.md).

## 7. Dari salinan trafik hingga alarm

Pada prototipe, port mirror atau SPAN mengirim salinan trafik ke Suricata. Sensor mencatat event flow ke `eve.json`. Adapter Python R3 berjalan sebagai layanan terpisah. Model tidak ditanam langsung di mesin aturan Suricata.

1. Adapter membaca event flow, memeriksa kelengkapan data, dan menyaring duplikat dengan cache sidik event berkapasitas 4.096 entri.
2. Adapter membentuk bagian flow per menit dan mengelompokkannya menurut subnet tujuan. Masa tunggu 120 detik memberi kesempatan bagi event terlambat. Pada kondisi idle, finalisasi memperhitungkan tambahan waktu ekspor 60 detik.
3. Adapter membentuk riwayat per subnet. Jeda lebih dari 600 detik memulai segmen baru. Alarm ditahan sampai sedikitnya lima interval riwayat tersedia. Tidak adanya alarm selama masa ini bukan bukti bahwa model mengklasifikasikan trafik sebagai normal.
4. Adapter menyusun 22 fitur sesuai deklarasi dan menjalankan RF tanpa pelatihan ulang. Skor dicatat di `scores.jsonl`; keputusan positif yang memenuhi syarat dicatat di `alerts.jsonl`.
5. GUI HTTPS menampilkan status dan hasil secara baca-saja. Sensor tidak memblokir trafik.

**Contoh dari uji lokal R3.** Jendela 07:45 UTC memuat 15.599 paket, 1.653.559 byte, lima sumber dan 37 tujuan. Acuan jumlah tujuan adalah lima, sehingga `n_unique_dst_delta = 37 − 5 = 32` dan `n_unique_dst_ratio = 37/6 ≈ 6,17`. RF memproses seluruh 22 fitur dan menghasilkan skor 0,986480, di atas 0,5833. Alarm tercatat pukul 07:49 UTC. Selisih waktu dari awal jendela tidak sama dengan latensi sejak awal skenario atau waktu komputasi model. Log mentah contoh lokal tidak disertakan dalam repositori.

Rujukan: [adapter EVE](../../src/carpet/eve.py), [monitor](../../scripts/suricata_monitor.py), [pemasangan sensor](../../docs/PANDUAN_PEMASANGAN_SENSOR.md), dan [GUI](../../tools/sensor/README_GUI.md).

## 8. Bukti integrasi dan batas pengujian

| Sesi | Hasil yang diamati | Batas kesimpulan |
|---|---|---|
| VM, 22 Desember 2026 | Dari 19 jendela yang beririsan dengan serangan, 10 menghasilkan skor dan hanya satu memiliki riwayat siap. Alarm LIVE05 tercatat 174,62 detik setelah awal skenario. | Satu alarm tidak cukup untuk menghitung akurasi operasional. Ini bukan uji R3 terbaru. |
| Audit kolektor, 24 Desember 2026 | Setiap satu dari 52.144 event flow unik muncul dua kali. Konfigurasi ekspor flow ganda berhasil mereproduksi masalah tersebut. | Menghapus duplikasi tidak membuktikan bahwa dua kolektor menghasilkan nilai yang sama. |
| Integrasi lokal R3, 29 Desember 2026 | Seluruh 16 jendela menghasilkan skor; total 76.500 paket cocok dengan catatan pembangkit. Alarm pertama sekitar 231 detik sejak awal skenario. | Pengujian fungsional lokal, bukan pengukuran performa VM. |
| VM R3, 1 Januari 2027 | Tim melaporkan hasil sesuai harapan pada 6 dari 7 skenario. | Berdasarkan jendela pilihan dalam laporan tim, belum diverifikasi terhadap log mentah sesi Januari. |

Pada bagian data yang dibandingkan setelah deduplikasi, CICFlowMeter dan EVE masing-masing mencatat 51.969 flow. Namun, jumlah paket berbeda (51.976 dibanding 52.851) dan jumlah byte berbeda (3.325.952 dibanding 5.626.642). Perbedaan ini dapat memengaruhi fitur volume dan intensitas. Koreksi byte konstan tidak dapat diasumsikan berlaku untuk semua protokol.

| Kondisi uji lokal R3 | Jendela berskor | Alarm |
|---|---:|---:|
| Normal | 10 | 0 |
| Terpusat | 3 | 0 |
| Tersebar | 3 | 3 |

Tiga alarm berasal dari **satu skenario** tersebar. Uji ini menunjukkan bahwa rantai pembacaan event, ekstraksi fitur, pemberian skor, dan pencatatan alarm berfungsi pada skenario lokal. Jangan melaporkannya sebagai akurasi deployment 100%.

### 8.1 Uji fungsional R3 pada VM, 1 Januari 2027

Pada ambang RF 0,5833, tim melaporkan alarm pada **4 dari 5 skenario carpet bombing**. Keempatnya menggunakan UDP, termasuk satu skenario dengan 90 sumber dan 30 tujuan teramati. Satu skenario TCP-SYN dengan 24 tujuan terlewat (skor 0,540–0,544). Kedua skenario terpusat tidak memicu alarm, sesuai tujuan klasifikasi.

Hasil ini dihitung per skenario pada jendela yang dipilih tim, bukan per menit seperti recall offline 88,70%. Jendela transisi dapat memuat dua skenario. Sesi ini tidak menyediakan pengukuran alarm pada trafik normal saja. Lihat [tabel tujuh skenario dan rumusan Bab IV, bagian 9](Laporan_Implementasi_24_Desember.md#9-uji-fungsional-r3-pada-vm-1-januari-2027).

Untuk menyelesaikan evaluasi VM, catat waktu mulai dan akhir skenario, kesiapan riwayat, waktu skor dan alarm, event terlambat, CPU, RAM, serta paket yang hilang. Cocokkan setiap jendela dengan log skenario dan bedakan jendela tanpa skor dari prediksi negatif. Ulangi perbandingan kolektor pada rekaman yang sama. [Audit implementasi](Laporan_Implementasi_24_Desember.md) memuat bukti dan rincian sesi VM.

## 9. Kesimpulan dan cara memeriksa hasil

Pada uji utama, RF memberikan recall lebih tinggi dan XGB memberikan presisi lebih tinggi. Riwayat subnet mengurangi alarm negatif pada validasi. Batas terpenting hasil ini adalah penggunaan ulang sumber serangan, penurunan recall pada rekonstruksi CIC, serta perbedaan pengukuran antara kolektor offline dan sensor. Uji lokal dan laporan tim VM mendukung fungsi deteksi prototipe. Akurasi operasional dan latensi end-to-end R3 pada VM belum dapat disimpulkan.

Untuk memeriksa hasil dari salinan branch `deploy-realnet`:

1. Cocokkan nama fitur, model, dan ambang dengan [deklarasi](../../models/rn_declaration.json). Gunakan [ringkasan pengembangan](../realnet/summary.md) untuk menelusuri keputusan sebelum pengujian akhir.
2. Pada [CSV hasil akhir](../realnet/final/metrics.csv), pilih `scope=mawi_test` dan `threshold=main`. Jangan mencampur baris ambang 0,5 atau menjumlahkan hasil gabungan dengan hasil per hari.
3. Cocokkan kelas dan penyebut dengan [laporan evaluasi](Laporan_Penelitian_RN-D39.md). Untuk sesi sensor, gunakan waktu dan versi adapter dari masing-masing sesi, bukan angka evaluasi offline.
4. Periksa [daftar artefak lokal dan syarat reproduksi](summary.md). Clone menyediakan referensi penelitian, tetapi tidak seluruh rekaman mentah, log VM, skrip reanalisis, atau cache evaluasi lokal.

Jangan menjalankan ulang `scripts/run_rn_final.py` untuk memeriksa angka. Skrip tersebut melatih dan menyimpan model dalam prosedur uji akhir satu kali. Setelah hasil dibuka, analisis tambahan harus memakai model tetap dan dilaporkan sebagai analisis *post-hoc*, tanpa menyetel ulang ambang pada data uji.
