# Perbaikan Model Menuju Jaringan Nyata (RN, D37–D39)

Dokumen ini mencatat pengembangan dan pengujian final RN-D39. Pekerjaan awal dilakukan pada branch historis `enhance-realnet`; riwayatnya tersedia di `deploy-realnet`.

- [Rencana RealNet](../../PLAN_REALNET.md) dan [catatan keputusan D37–D39](../../IMPLEMENTATION.md).
- [Deklarasi final](../../models/rn_declaration.json) untuk model RF utama dan XGBoost pembanding.
- [Laporan penelitian](../eval_realnet/Laporan_Penelitian_RN-D39.md) untuk reanalisis MAWI, pengujian CIC, dan status sensor.

---

## 0. Ringkasan singkat

Model D32 menyalakan alarm pada 48% jendela /24 yang ramai di trafik MAWI nyata (D36). Model RN memperbaikinya dengan dua hal:

1. **Trafik normal nyata ikut dalam data latih:** 6 hari MAWI, plus carpet PNETLab yang diinjeksikan ke /24 MAWI.
2. **Fitur baseline per subnet:** sebaran tujuan dan volume saat ini dibandingkan dengan kebiasaan /24 itu sendiri, yaitu persentil ke-20 dari maksimal 60 menit sebelumnya.

Pada **4 hari MAWI uji yang belum pernah dilihat** (uji sekali, ambang dikunci sebelumnya):

| | D32 (model lama) | **RN (RF)** |
|---|---|---|
| Alarm pada jendela benign MAWI | 33,3% | **1,02%** |
| Alarm per /24 per jam | 20,0 | **0,61** |
| Recall carpet injeksi | 0,882 | **0,887** |
| Recall carpet injeksi, ≥ 8 target | 0,901 | **0,909** |
| Focused yang dikira carpet | 21,8% | **6,2%** |
| Recall sesi B / C (sekunder) | 1,000 / 0,960 | **1,000 / 0,957** |
| FPR sesi B / C | 0,007 / 0 | **0 / 0** |

**Alarm palsu turun sekitar 33 kali lipat, dan deteksi carpet tetap sama.** Dari 7 target R7, **5 tercapai dan 2 meleset tipis**:
- alarm benign 1,02% vs batas 1%, selisih satu alarm;
- 0,61 alarm per /24 per jam vs batas 0,5.

Target tidak diubah setelah hasil keluar.

---

## 1. Masalah awal

Lihat `reports/experiments_mawi/summary.md`. Penyebab alarm palsu D32 adalah **pergeseran domain**. Di testbed, trafik normal paling banyak menyentuh 50 host per /24, sedangkan di internet /24 yang ramai wajar diakses ke puluhan host. Model D32 belajar bahwa "banyak tujuan yang tersebar merata = carpet", dan tidak tahu apa yang normal bagi subnet itu sendiri.

## 2. Data

| Peran | Isi |
|---|---|
| Latih | PNETLab S1 + A trainval (jendela yang punya riwayat ≥ 5 menit), plus 6 hari MAWI latih (20230110, 20230310, 20230505, 20230520, 20230625, 20240101): jendela benign dan 273 run carpet/focused injeksi. Total 4.776 jendela. |
| Validasi | 2 hari MAWI (20230225, 20230415), 990 jendela, 81 run injeksi. Dipakai untuk memilih ambang. |
| Uji (sekali) | 4 hari MAWI (20230205, 20230325, 20230610, 20230801): 1.975 jendela, terdiri dari 784 benign, 805 carpet, dan 386 focused. |
| Uji sekunder | Sesi B dan C. Hasilnya sudah pernah dilihat pada D32, jadi tidak dipakai untuk memilih apa pun. |
| Dev | 3 hari D36. Hanya untuk mencoba kode. |

Semua hari MAWI adalah trace samplepoint-F pukul 14:00, 15 menit, yang punya label MAWILab. Peran setiap hari diundi dengan seed 42 sebelum data diunduh. Hari uji dikunci di kode (`carpet.mawi.read_trace`) dan baru dibuka oleh `run_rn_final.py`.

**Injeksi.** Flow serangan dari 21 run carpet dan 14 run focused S1+A dipindahkan ke /24 MAWI yang ramai pada menit 6–12:
- IP target dipetakan ke host acak di /24 tuan rumah;
- volume diskalakan ke 0,5×, 2×, atau 10× trafik normal /24 tersebut;
- setiap /24 tuan rumah menampung 3 varian serangan.

Setiap run PNETLab hanya dipakai di satu hari latih, supaya serangan yang sama tidak muncul di dua fold CV. Label berasal dari desain injeksi, bukan dari fitur.

## 3. Fitur `realnet` (22)

- **12 fitur agregat lama:** `n_unique_dst`, entropi, volume, dan sebagainya.
- **8 fitur baseline:** rasio dan selisih terhadap baseline untuk `n_unique_dst`, `dst_entropy_norm`, `total_pkts`, dan `n_unique_src`.
- **2 fitur intensitas:** `bytes_per_dst` dan `top20_share`.

Fitur refleksi tidak dipakai di set utama (D38), karena serangan di testbed adalah banjir langsung, bukan amplifikasi. Fitur flow juga tidak dipakai, karena distribusinya bergeser kuat antar sumber data.

## 4. Pelatihan dan validasi (RN-6, RN-7)

- **CV:** 6 fold, satu fold per hari MAWI latih.
- **Tuning:** 10 kombinasi RF. Terpilih kedalaman 6, leaf 2, `sqrt`, 200 pohon, yaitu model paling sederhana yang masih dalam satu standard error dari skor terbaik.
- **Ambang utama:** 0,5833, dipilih supaya alarm pada benign MAWI validasi ≤ 1%.

Ablasi di hari validasi (ambang 0,5), semua dilatih dengan data yang sama:

| Set fitur | Alarm benign MAWI | Focused yang dikira carpet | Recall injeksi |
|---|---|---|---|
| Fitur lama `agg_flow` | 4,6% | 57,9% | 0,938 |
| `realnet` tanpa baseline | 11,5% | 45,9% | 0,889 |
| **`realnet`** | **2,2%** | **23,9%** | 0,881 |
| `realnet` + refleksi | 2,2% | 23,3% | 0,892 |
| `realnet` + fitur flow | 1,5% | 26,4% | 0,913 |

Ada tiga temuan dari ablasi:
1. **Memasukkan trafik normal nyata ke data latih** adalah perbaikan terbesar. Model dengan fitur lama saja sudah turun dari 48% ke 4,6%.
2. **Fitur baseline** memberi perbaikan terbesar berikutnya: alarm turun dari 11,5% ke 2,2%, dan focused yang dikira carpet turun hampir separuh.
3. Fitur intensitas dan refleksi hampir tidak berpengaruh.

## 5. Hasil uji final (RN-8, sekali, `reports/realnet/final/`)

### 5.1 MAWI hari uji, RF, ambang utama 0,5833

| Hari | Recall carpet | Recall ≥ 8 target | Focused dikira carpet | Alarm benign | Alarm per /24 per jam |
|---|---|---|---|---|---|
| 20230205 | 0,889 | 0,903 | 6,7% | 0,56% | 0,34 |
| 20230325 | 0,835 | 0,891 | 10,5% | 0,68% | 0,41 |
| 20230610 | 0,852 | 0,868 | 3,8% | 0,57% | 0,34 |
| 20230801 | 0,989 | 0,988 | 0,0% | 2,92% | 1,75 |
| **Gabungan** | **0,887** | **0,909** | **6,2%** | **1,02%** (8 dari 784) | **0,61** |

Pada ambang 0,5, recall naik ke 0,911, tetapi alarm benign juga naik ke 2,17%.

Recall per jumlah target:

| Jumlah target | < 8 | 8–15 | 16–31 | ≥ 32 |
|---|---|---|---|---|
| Recall | 0,54 | 0,81 | 0,96 | 0,96 |

Recall per intensitas: 0,5× → 0,83; 2× → 0,92; 10× → 0,92.

Separuh alarm benign (4 dari 8) jatuh pada /24 yang ditandai `suspicious` oleh MAWILab (8,9% dari 45 jendela). Pada /24 tanpa label, tingkat alarmnya hanya **0,54%** (4 dari 739).

### 5.2 Sesi B dan C (sekunder)

| | Recall | Focused dikira carpet | Alarm benign |
|---|---|---|---|
| B (84 jendela carpet) | 1,000 | 0 | 0 |
| C (23 jendela carpet) | 0,957 | 0 | 0 |

Alarm palsu B-F06 pada D32 (5 jendela focused) **hilang** pada RN.

### 5.3 XGBoost (pembanding, ambang 0,7097)

Alarm benign MAWI 0,51%, 0,31 alarm per /24 per jam, recall 0,861 (≥ 8 target: 0,886). B 0,940, C 0,913. XGB lebih sedikit alarm palsunya, tetapi recall-nya lebih rendah. RF tetap model utama sesuai deklarasi.

### 5.4 Target R7

| Target | Nilai | Syarat | Tercapai |
|---|---|---|---|
| Alarm benign MAWI | 1,02% | ≤ 1% | ✗ (selisih 1 alarm) |
| Alarm per /24 per jam | 0,61 | ≤ 0,5 | ✗ |
| Recall injeksi, ≥ 8 target | 0,909 | ≥ 0,90 | ✓ |
| Recall B | 1,000 | ≥ 0,95 | ✓ |
| Recall C | 0,957 | ≥ 0,90 | ✓ |
| FPR B (benign dan focused) | 0 | ≤ 0,02 | ✓ |
| FPR C (benign dan focused) | 0 | ≤ 0,02 | ✓ |

## 6. Interpretasi

1. **Masalah domain hampir teratasi.** Pada /24 internet yang sama, alarm palsu turun dari 33% (D32) ke 1%, sementara deteksi carpet tidak berkurang. Kunci perbaikannya adalah model yang tahu apa yang normal di internet dan yang menilai lonjakan relatif terhadap kebiasaan subnet itu sendiri.
2. **Masih belum siap 100% untuk operasi.** Angka 0,6 alarm per /24 per jam berarti jaringan dengan 100 /24 akan menerima sekitar 60 alarm per jam. Itu terlalu banyak tanpa penyaringan tambahan, misalnya alarm baru dianggap valid kalau muncul beberapa menit berturut-turut. Hari 20230801 juga jauh lebih buruk (2,9%) dibanding tiga hari lainnya, jadi variasi antar hari besar.
3. **Batas deteksi: carpet kecil.** Carpet dengan kurang dari 8 target di atas /24 yang ramai hanya terdeteksi 54%. Ini batas fisik: menambah beberapa host ke /24 yang sudah ramai hampir tidak mengubah sebaran tujuannya.
4. **Focused lebih jarang dikira carpet** (21,8% → 6,2%), dan alarm palsu B-F06 hilang. Fitur baseline membantu membedakan lonjakan volume ke sedikit host dari lonjakan sebaran ke banyak host.

## 7. Keterbatasan

- **Carpet di MAWI adalah injeksi**, yaitu serangan PNETLab yang ditempel ke latar nyata. Recall injeksi mengukur kemampuan model menghadapi latar baru, bukan serangan baru. Bukti untuk serangan baru tetap berasal dari B dan C.
- **Run serangan yang sama dipakai lagi** di hari uji, walaupun di /24, intensitas, dan potongan waktu yang berbeda. Semua run PNETLab juga ada di data latih.
- **Trace MAWI hanya 15 menit.** Baseline per subnet butuh 5 menit riwayat, sehingga 5 menit pertama setiap trace tidak bisa dinilai. Di jaringan sungguhan, baseline bisa memakai riwayat berjam-jam.
- **Sampel /24 (±1/32)**, hanya /24 dengan minimal 20 flow per menit, dan snaplen 96 byte. Batasan ini sama dengan D36.
- **Tidak ada data jaringan sasaran sungguhan** (kampus atau ISP).
- **Run final pertama berhenti** di tengah pembacaan hari uji karena satu potongan CSV kosong, sebelum ada prediksi apa pun. Ini diperbaiki dan dijalankan ulang, dan dicatat di D39.

## 8. Saran lanjutan

1. **Konfirmasi temporal:** alarm baru valid kalau muncul di 2–3 jendela berturut-turut. Ini cara murah untuk menurunkan alarm per jam.
2. **Riwayat baseline yang lebih panjang**, misalnya beberapa jam, kalau dipasang di jaringan sungguhan.
3. **Ambang per lokasi:** dikalibrasi dari 1–2 minggu trafik normal jaringan sasaran.
4. **Serangan dari sumber lain:** rekonstruksi CIC-DDoS2019 sebagai uji serangan baru.

## 9. File

| File | Isi |
|---|---|
| `train/tuning_rf.csv`, `train/cv_val_metrics.csv`, `train/chosen.json` | Tuning, ablasi, metrik CV dan validasi |
| `final/metrics.csv` | Semua model, cakupan (per hari, B, C), dan ambang |
| `final/targets_R7.csv` | Hasil terhadap target R7 |
| `final/recall_by_targets_rf.csv`, `final/recall_by_intensity_rf.csv` | Recall per jumlah target dan per intensitas |
| `final/benign_alarms_by_mawilab_rf.csv` | Alarm benign menurut label MAWILab |
| `final/test_runs.csv`, `final/mawi_test_pred_rf.parquet` | Fakta injeksi dan prediksi di hari uji |
