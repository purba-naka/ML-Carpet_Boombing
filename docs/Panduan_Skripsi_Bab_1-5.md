# Panduan revisi skripsi Bab I–V: Deteksi DDoS Carpet Bombing

**Fokus penelitian:** deteksi serangan tersebar pada subnet IPv4 `/24` per 60 detik. Random Forest (RF) adalah model utama, XGBoost pembanding. Integrasi Suricata merupakan prototipe pendukung, bukan penelitian mitigasi serangan.

## Bab I — Pendahuluan

- **1.1 Latar belakang:** jelaskan mengapa jumlah tujuan saja tidak cukup. Subnet normal yang sibuk bisa menyerupai serangan di testbed. Perbedaan distribusi trafik ini disebut *domain shift*.
- **1.2 Rumusan masalah:** pertahankan dua pertanyaan di bawah dan konfirmasikan revisinya kepada pembimbing.
  1. Bagaimana performa dan generalisasi RF dan XGBoost pada trafik terkontrol dan latar jaringan nyata?
  2. Bagaimana agregasi trafik `/24` per menit dan baseline historis membantu membedakan carpet bombing dari trafik normal dan serangan terpusat?
- **1.3–1.5 Ruang lingkup, tujuan, dan metode:** selaraskan dengan dua pertanyaan tersebut. Kelas positif adalah carpet bombing. Kelas negatif mencakup trafik normal dan serangan terpusat (*focused*). Tidak ada pemblokiran otomatis.

## Bab II — Landasan teori

Pertahankan teori DDoS, RF, XGBoost, entropy, dan agregasi flow. Tambahkan referensi tentang *domain shift*, baseline historis per subnet, rekonstruksi sintetis, validasi berbasis kelompok, pemilihan ambang, dan generalisasi lintas dataset. Jelaskan singkat Suricata dan event `flow` pada EVE JSON. SIEM/SOAR cukup sebagai konteks.

## Bab III — Metodologi (prioritas revisi)

**Bedakan dua eksperimen.** Keduanya berkembang setelah evaluasi awal D36. Jangan menulis bahwa hasil akhir Thesis-scope memicu pengembangan RealNet.

| Komponen | Thesis-scope full | RealNet RN-D39 |
|---|---|---|
| Data latih | Rekonstruksi CIC-DDoS2019 + PNETLab | PNETLab + latar MAWI dengan dan tanpa injeksi PNETLab |
| Jumlah jendela latih | 2.449 | 4.776 |
| Peran MAWI | Uji eksternal saja | 6 hari latih, 2 validasi, 4 uji terpisah |
| Fitur | 12 agregat + 33 statistik flow | 12 agregat + 2 intensitas + 8 historis |
| Validasi silang | 5 fold: blok waktu CIC dan grup PNETLab | 6 fold: hari MAWI; satu run PNETLab terikat pada satu fold |
| Ambang utama RF / XGB | 0,5 / 0,5 | 0,5833 / 0,7097 |

- **3.2.1–3.2.2 Data dan preprocessing:** jelaskan sumber label, pembersihan, dan filter. Metode `spread` membagi paket dan byte arah maju menurut proporsi durasi flow di setiap menit. Ini estimasi, bukan waktu paket aktual.
- **3.2.3 Fitur:** baseline memakai persentil ke-20 dari 5–60 interval sebelumnya, tanpa menit saat ini. Hitung rasio `X/(baseline+1)` dan selisih `X−baseline` untuk jumlah tujuan, entropy tujuan ternormalisasi, total paket, dan jumlah sumber.
- **3.2.4 Pemodelan:** jelaskan pemisahan data, tuning, dan pemilihan ambang sebelum uji. RF RN menjalani tuning khusus; XGB mewarisi parameter D32. Gunakan tabel parameter PDF revisi halaman 10–11.
- **3.2.5 Evaluasi:** bedakan FPR seluruh kelas negatif, laju alarm latar tanpa injeksi, dan laju alarm focused. Nilai 0,5×, 2×, dan 10× adalah sasaran intensitas, bukan jaminan volume aktual.
- **3.2.6 Implementasi:** Suricata → EVE JSON → adapter Python → 22 fitur → RF RN-D39 → alarm JSON terpisah. Adapter berjalan di luar engine Suricata pada VM yang sama.

## Bab IV — Hasil dan pembahasan

| Subbab | Isi yang perlu ditulis |
|---|---|
| 4.1 Dataset dan preprocessing | Rekap flow, jendela sebelum/sesudah filter, distribusi kelas, dan dampak `spread`. Median tujuan normal PNETLab 6, MAWI 18. |
| 4.2 Evaluasi awal dan Thesis-scope | D36: D32 memicu 518/1.073 alarm latar (48,28%). Thesis-scope RF: recall CIC 96,62%, B+C 100%, alarm MAWI 655/2.176 (30,10%). Penyebutnya berbeda. |
| 4.3 Pelatihan dan validasi RN | Tampilkan hasil CV dan pemilihan ambang. Pada validasi, keduanya memicu 5/462 alarm latar (1,08%); recall RF 85,09% dan XGB 80,49%. |
| 4.4 Uji final RN | Sajikan confusion matrix dan tabel di bawah. Bahas mengapa RF dipilih untuk recall, sedangkan XGB lebih sedikit memicu alarm. Lima dari tujuh sasaran RF tercapai. |
| 4.5 Kontribusi baseline | Validasi RF, ambang 0,5: alarm latar 11,47% → 2,16%; alarm focused 45,91% → 23,90%; recall 88,89% → 88,08%. |
| 4.6 Robustness | Bahas variasi antarhari, intensitas, jumlah target dan sesi B/C. Recall RF 54,17% untuk kurang dari 8 target dan di atas 95% untuk kelompok minimal 16 target. |
| 4.7 Perbandingan berpasangan | Pada **784 jendela latar yang sama**, ambang 0,5: D32 261 alarm, Thesis-scope 219, RN 17. Penurunan 219 → 17 sebesar 92,24% membandingkan dua konfigurasi lengkap, bukan efek baseline saja. |
| 4.8 Prototipe IDS dan keterbatasan | Replay EVE sintetis: 33.620 flow, 84 jendela, 22 alarm sesuai referensi. Pisahkan hasil ini dari uji Suricata asli yang belum tersedia. |

**Uji final RealNet:** 1.975 jendela MAWI, terdiri dari 805 carpet, 386 focused dan 784 latar tanpa injeksi.

| Model | TP / FP / TN / FN | Recall | Presisi | F1 | Alarm latar |
|---|---|---:|---:|---:|---:|
| RF 0,5833 | 714 / 32 / 1.138 / 91 | 88,70% | 95,71% | 92,07% | 1,02% |
| XGB 0,7097 | 693 / 19 / 1.151 / 112 | 86,09% | 97,33% | 91,36% | 0,51% |

**Batas klaim:** seluruh 35 ID run asal injeksi uji muncul dalam pelatihan PNETLab. Uji RN menilai latar baru, bukan sumber serangan sepenuhnya baru. Alarm latar bukan otomatis false positive terkonfirmasi. Dua ablasi RN dengan statistik flow bersifat eksploratif karena 33 kolom flow kosong pada semua baris PNETLab sebelum imputasi.

## Bab V — Kesimpulan dan saran

1. **Jawab RM1:** RF mendeteksi 21 jendela carpet lebih banyak, tetapi menghasilkan 13 false positive lebih banyak daripada XGB pada ambang masing-masing. Jangan menyimpulkan RF selalu lebih unggul.
2. **Jawab RM2:** baseline mengurangi alarm pada validasi dengan penurunan recall 0,81 poin persentase. Dua sasaran RF belum tercapai: alarm latar 1,02% (batas 1%) dan proyeksi 0,61 alarm per `/24` per jam paparan latar (batas 0,5).
3. **Saran:** uji RN beku pada rekonstruksi CIC dengan latar independen, ukur deteksi per kejadian, dan validasi collector Suricata asli. Jika belum dilakukan, jangan tulis sebagai hasil.

## Checklist sebelum finalisasi

- [ ] Konfirmasi perubahan peran MAWI dan metode `spread` dengan pembimbing.
- [ ] Lengkapi ROC-AUC, Average Precision, feature importance, dan waktu inferensi RN sesuai tujuan proposal.
- [ ] Tim VM: bandingkan EVE asli dan CSV CICFlowMeter dari PCAP yang sama. Catat selisih fitur, alarm, keterlambatan, flow ditolak, CPU dan RAM.
- [ ] Cocokkan angka dengan `reports/Laporan_Evaluasi_Carpet_Revisi.pdf`, termasuk lampiran `pasangan_784.csv` dan `overlap_35.csv`.
