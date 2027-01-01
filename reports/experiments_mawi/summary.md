# Uji eksternal MAWI: alarm latar model D32 (D36)

Tanggal: 2026-12-13
Script: `tools/mawi_extract.sh` (unduh dan ekstraksi), `scripts/run_mawi.py` (penilaian)
Perintah: `bash tools/mawi_extract.sh 20230115 20230401 20230701`, lalu `PYTHONPATH=src .venv/Scripts/python.exe scripts/run_mawi.py`
Deklarasi: `IMPLEMENTATION.md` D36, ditulis sebelum ada data MAWI di disk

---

## 0. Ringkasan singkat

Pada uji D36, RF D32 memicu alarm pada sekitar 48% jendela `/24` yang ramai di backbone MAWI, mencakup 72 dari 180 subnet. Ini adalah tingkat alarm latar, bukan persentase alarm palsu terkonfirmasi. Hasil tersebut menunjukkan bahwa uji lab tidak cukup untuk mendukung penggunaan langsung pada trafik internet nyata.

Uji ini tidak mengisolasi overfitting. Hasilnya konsisten dengan pergeseran distribusi dari laboratorium ke jaringan nyata:

- Di testbed, jaringan korban hanya punya sekitar 10 host aktif. Di data latih, jendela benign paling banyak menyentuh 50 tujuan (median 6).
- Di internet, /24 yang ramai memang wajar menerima trafik ke puluhan host sekaligus (median 18, persentil ke-90 sebanyak 63).
- Model belajar bahwa "banyak tujuan dan merata = carpet". Itu benar di testbed, tapi tidak cukup di jaringan nyata.

Temuan D36 menjadi salah satu alasan pengembangan baseline historis per subnet. Lihat [ringkasan RN-D39](../realnet/summary.md) untuk rancangan dan hasil lanjutan. Jangan gabungkan penyebut kedua pengujian.

---

## 1. Tujuan

Menjawab pertanyaan bias: *"Karena dataset dibuat sendiri, apakah model hanya bekerja di testbed?"*

Caranya, model yang sudah dikunci (D32) dijalankan pada trafik nyata yang **tidak pernah** dipakai untuk melatih atau memilih model. Semua jendela MAWI dianggap benign, sehingga setiap alarm adalah calon alarm palsu.

## 2. Data

| | Isi |
|---|---|
| Sumber | MAWI Working Group Traffic Archive, samplepoint-F: link transit Jepang–AS milik WIDE |
| Trace | 2023-01-15, 2023-04-01, 2023-07-01, pukul 14:00 JST, 15 menit per trace |
| Alasan memilih tanggal itu | Label anomali MAWILab v1.1 tersedia untuk ketiganya |
| Anonimisasi | IP dianonimkan dengan cara yang mempertahankan prefix, sehingga pengelompokan per /24 tetap bermakna |
| Snaplen | 96 byte per paket (payload terpotong) |

## 3. Metode

1. **Ekstraksi** memakai CICFlowMeter Docker yang sama dengan sesi B (D34). Setiap pcap dipotong per 5 menit, seperti pcap sesi B.
2. **Sampel /24 (amandemen D36, sebelum ada output).**
   - CICFlowMeter hanya sanggup memproses sekitar 3.200 flow per menit pada trafik backbone penuh, sehingga satu trace butuh berhari-hari.
   - Karena itu, hanya paket IPv4 yang **5 bit terakhir oktet ke-3 tujuannya bernilai 0** yang disimpan. Ini setara sekitar 1 dari 32 /24, dan setiap /24 yang terpilih disimpan **utuh**.
   - Satuan analisis adalah /24, dan alamatnya teranonimkan, jadi ini sampel acak per /24, bukan sampel per paket.
3. **Jendela.** Setiap /24 tujuan dibagi per 60 detik dengan metode `spread` dan kode fitur yang sama dengan pipeline utama (45 fitur `agg_flow`). Aturan penyaringan:
   - jendela disimpan kalau punya **minimal 20 flow**;
   - jendela pertama dan 2 menit terakhir setiap trace dibuang, karena flow-nya terpotong tepi trace.
4. **Penilaian.** Model beku `final_pl12_rf/xgb.joblib` dipakai dengan ambang 0,5 dan ambang D27. Tidak ada tuning.
5. **Pencocokan MAWILab.**
   - Sebuah alarm dianggap jatuh pada anomali MAWILab kalau /24-nya memuat IP tujuan dari salah satu kejadian `anomalous` atau `suspicious`.
   - CSV MAWILab tidak punya kolom waktu, jadi pencocokan berlaku untuk seluruh trace 15 menit.

## 4. Hasil

### 4.1 Tingkat alarm (`metrics.csv`)

| Model | Ambang | Jendela | /24 | Alarm | Tingkat alarm per jendela | /24 yang kena alarm |
|---|---|---|---|---|---|---|
| **RF (utama)** | 0,5 | 1.073 | 180 | 518 | **48,3%** | 72 (40,0%) |
| RF | D27 (0,379) | 1.073 | 180 | 571 | 53,2% | 75 (41,7%) |
| XGB | 0,5 | 1.073 | 180 | 501 | 46,7% | 75 (41,7%) |
| XGB | D27 (0,413) | 1.073 | 180 | 535 | 49,9% | 77 (42,8%) |

Hasilnya mirip di ketiga hari: tingkat alarm RF 50,3% (Januari), 48,3% (April), dan 46,9% (Juli). Artinya ini bukan kejadian khusus satu hari.

### 4.2 Pencocokan dengan MAWILab

| Penanda MAWILab | Jendela | /24 | Alarm RF |
|---|---|---|---|
| `anomalous` | 15 | 3 | 12 |
| `suspicious` | 48 | 4 | 10 |
| tanpa label | 1.010 | 173 | **496** |

Hanya 22 dari 518 alarm yang jatuh pada /24 berlabel MAWILab. Tingkat alarm pada jendela tanpa label adalah **49,1%**. Jadi sebagian besar alarm **tidak** bisa dijelaskan sebagai anomali yang sudah dikenal.

### 4.3 Kapan model menyalakan alarm

Tingkat alarm RF naik tajam seiring jumlah host tujuan aktif dalam satu /24:

| Host tujuan unik per jendela | Jendela | Tingkat alarm RF |
|---|---|---|
| 1–4 | 296 | 0% |
| 5–9 | 69 | 25% |
| 10–19 | 215 | 50% |
| 20–39 | 317 | 74% |
| ≥ 40 | 176 | 91% |

Profil jendela yang kena alarm:
- median 26 tujuan, entropi tujuan ternormalisasi 0,88, median 54 sumber;
- 90% jendela alarm punya **≥ 20 sumber**, dengan median hanya **4,7 paket per tujuan**;
- protokol dominan: TCP pada 313 alarm, ICMP/lainnya pada 199, UDP hanya 5.

Pola ini adalah trafik **banyak-ke-banyak bervolume ringan**. Yang cocok dengan pola itu antara lain blok server atau CDN yang diakses banyak klien, ping/traceroute, dan pemindaian latar internet yang menyapu seluruh /24. Itu ciri trafik internet biasa, bukan serangan volumetrik.

### 4.4 Perbandingan dengan rentang data latih

| | Negatif di data latih (S1+A) | Carpet di data latih | Jendela MAWI yang disimpan |
|---|---|---|---|
| Median `n_unique_dst` | 6 | 31 | 18 |
| Persentil ke-99 / maksimum | 42 / 50 | persentil ke-5 = 16 | persentil ke-90 = 63, maksimum 186 |

Separuh jendela MAWI berada di rentang jumlah tujuan yang di data latih **hanya** dimiliki carpet. Model tidak pernah melihat trafik benign dengan sebaran tujuan seluas ini.

## 5. Interpretasi

1. **Penyebab: pergeseran domain, bukan overfitting.**
   - Model belajar membedakan carpet dari benign **di testbed**. Di sana, benign tidak pernah menyentuh puluhan host sekaligus, karena jaringan korban kecil.
   - Analisis adversarial validation sudah menunjukkan bahwa data dari sesi atau tempat lain bisa sangat berbeda distribusinya.
   - MAWI memperlihatkan perbedaan itu dalam bentuk yang paling ekstrem: trafik internet nyata.
2. **Fitur sebaran tujuan bermakna relatif terhadap jaringannya.** "Banyak tujuan" adalah tanda carpet di jaringan korban kecil, tapi kondisi normal di /24 yang ramai. Detektor untuk jaringan nyata perlu membandingkan sebaran saat ini dengan **baseline normal subnet itu sendiri**, misalnya lonjakan relatif terhadap jam-jam sebelumnya. Model kita tidak punya informasi itu.
3. **Lokasi pengukuran berbeda.** MAWI adalah link transit backbone yang hanya melihat sebagian trafik setiap /24. Model dirancang untuk diletakkan di tepi jaringan korban. Jadi uji ini lebih keras dari kondisi pemakaian sebenarnya, tetapi tetap menunjukkan bahwa ambang testbed tidak bisa dipindahkan begitu saja.
4. **Ambang kedua tidak menolong.** Ambang D27 yang lebih rendah malah menambah alarm. Masalahnya ada di definisi "normal", bukan di pemilihan ambang.

## 6. Dampak pada klaim skripsi

**Yang tetap berlaku:**
- Di lingkungan testbed, model mendeteksi carpet bombing dengan baik pada data buta (B: recall 1,000, FPR 0,007) dan lintas subnet (C: recall 0,960).
- Model tidak overfit terhadap data latih (`overfit_analysis/summary.md`).

**Yang harus dibatasi:**
- Model belum terbukti bisa dipakai langsung di jaringan nyata.
- Pada trafik backbone nyata, tingkat alarm palsunya sekitar 48% untuk /24 yang ramai.

**Kalimat yang disarankan:**

> *"Pada uji eksternal dengan trafik nyata MAWI (3 trace, 180 /24, 1.073 jendela), model menghasilkan alarm pada 48% jendela /24 yang ramai, terutama /24 dengan puluhan host aktif yang diakses banyak sumber. Penyebabnya adalah perbedaan domain: di testbed, trafik normal tidak pernah menyentuh lebih dari 50 host per /24, sedangkan di internet hal ini lazim. Dengan demikian, fitur sebaran tujuan efektif membedakan carpet bombing dari trafik normal pada jaringan korban yang profilnya serupa dengan testbed, tetapi penerapan di jaringan nyata memerlukan baseline per subnet atau pelatihan ulang dengan trafik normal dari jaringan sasaran."*

## 7. Saran penelitian lanjutan

1. **Fitur relatif terhadap baseline:** perubahan `n_unique_dst` dan entropi dibanding rata-rata subnet yang sama pada periode sebelumnya.
2. **Benign nyata di data latih:** latih ulang dengan trafik normal dari jaringan sasaran, misalnya MAWI dari **hari lain**, dan tetap uji di hari yang berbeda.
3. **Fitur intensitas:** carpet bombing adalah serangan volumetrik. Fitur seperti paket per tujuan atau lonjakan volume dibanding baseline bisa memisahkannya dari trafik banyak-ke-banyak yang ringan. Di MAWI, jendela yang kena alarm rata-rata hanya membawa 4,7 paket per tujuan per menit.

## 8. Keterbatasan uji ini

- **Semua jendela MAWI diasumsikan benign.** Sebagian alarm bisa saja serangan atau pemindaian sungguhan yang tidak tercatat MAWILab. Tapi dengan 49% jendela tanpa label kena alarm, sebagian besar jelas bukan serangan.
- **Sampel 1/32 /24**, dan hanya /24 dengan minimal 20 flow per menit yang dinilai, yaitu /24 yang ramai. Pada /24 yang sepi, alarmnya praktis 0 (jendela dengan 1–4 tujuan: 0% alarm).
- **Snaplen 96 byte** bisa membuat fitur ukuran payload bias. Fitur sebaran tujuan, yang paling menentukan keputusan model, tidak terpengaruh.
- **Kesalahan baca label MAWILab di run pertama.** Run pertama membaca label MAWILab dari kolom yang salah: CSV MAWILab punya satu nilai lebih sedikit daripada header, sehingga semua jendela tercatat "tanpa label". Ini diperbaiki dan dijalankan ulang. Probabilitas model terbukti sama (selisih maksimum 2e-16), dan hasil run pertama disimpan di `_first_run_mawilab_bug/`.
- **Trace MAWI 2023-01-15, 2023-04-01, dan 2023-07-01 sudah terpakai di sini.** Eksperimen sintetis (CIC + MAWI) harus memakai hari yang lain.

## 9. Daftar file

| File | Isi |
|---|---|
| `metrics.csv` | Tingkat alarm per trace, model, dan ambang, beserta pencocokan MAWILab |
| `alarms.csv` | Semua jendela yang kena alarm RF atau XGB: fitur utama, protokol/port dominan, label MAWILab |
| `windows_scored.parquet` | Semua jendela, termasuk yang dibuang, beserta status dan probabilitasnya |
| `kept_windows_profile.csv`, `kept_windows_by_rf_alarm.csv` | Profil jendela yang dinilai |
| `_first_run_mawilab_bug/` | Run pertama yang salah membaca label MAWILab, disimpan sebagai jejak |
