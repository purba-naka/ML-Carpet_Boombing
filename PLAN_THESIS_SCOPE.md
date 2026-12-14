# PLAN_THESIS_SCOPE.md

Branch `thesis-scope` (dari `experiment` bd1b17f). Tujuan: menjalankan penelitian sesuai Bab 3 proposal (`Final Report Pre Thesis (1).pdf`, 3.2.1–3.2.5). Scope dataset mengikuti PDF. Penyesuaian lain ditulis sebagai keputusan T1, T2, … di bawah dan baru dikerjakan setelah disetujui. Keputusan yang sudah disetujui dicatat di `IMPLEMENTATION.md` sebagai DT1, DT2, …

Hasil lama (D32, sesi B/C, MAWI D36) tidak diubah dan hanya dipakai sebagai pembanding.

## 0. Fakta data yang sudah dicek (2026-12-13)

| Sumber | Isi di disk | Catatan |
|---|---|---|
| CIC-DDoS2019 hari 01-12 | DNS 5,07 jt flow, LDAP 2,18 jt, NTP 1,20 jt, SSDP 2,61 jt, UDP 3,13 jt, Syn 1,58 jt | **Benign hanya 22.691 flow** (NTP 14.365, DNS 3.402, UDP 2.157, LDAP 1.612, SSDP 763, Syn 392). Tiap file = satu blok waktu berurutan (09:17–13:34, 1 Des 2018). Hari 03-11 belum diunduh |
| PNETLab | S1, A, B, C (CSV CICFlowMeter 4.0) | B dan C sudah dibuka sekali sebagai uji model D32 |
| MAWI | `dataset/mawi/csv/`: 7 folder, 4 dengan `.done` | 3 hari D36 sudah dipakai uji D32 |

Akibat langsung: benign CIC terlalu sedikit untuk mengisi latar banyak window 60 detik. Latar perlu sumber tambahan (lihat T3).

## 1. Gap PDF vs implementasi sekarang

| Subbab | PDF | Implementasi sekarang (`experiment`) | Gap / tindakan |
|---|---|---|---|
| 3.2.1.1 CIC-DDoS2019 | Sumber serangan berlabel untuk latih dan validasi, direkonstruksi | Tidak dipakai (D1). Versi lama di `exp-synthetic` memakai latar MAWI | **Bangun rekonstruksi baru tanpa MAWI** |
| 3.2.1.2 MAWI | Hanya uji robustness eksternal | Dipakai sebagai uji alarm palsu D32 (D36). Sesuai PDF | Ulangi untuk model baru, pakai hari yang belum dibuka (T7) |
| 3.2.1.3 PNETLab | Validasi terkontrol, boleh digabung ke latih, sebagian disisihkan untuk uji | S1+A latih, B (dan C) uji | Sudah sesuai. Status B/C sebagai uji perlu diputuskan (T5) |
| 3.2.2.1 Flow | CICFlowMeter untuk semua sumber | CIC = CICFlowMeter-V3, PNETLab/MAWI = 4.0 | **Cek nama kolom dan definisi** (mis. `Total Fwd Packets` vs `Total Fwd Packet`, `Fwd Header Length.1`), catat di laporan |
| 3.2.2.2 Pembersihan | inf→NaN, hapus/impute, hapus duplikat, IP/port bukan fitur | D10, D11, `FORBIDDEN_FEATURES` | Sudah. Terapkan juga ke CIC |
| 3.2.2.3 Normalisasi | Tidak wajib untuk model pohon | Tidak dipakai | Sesuai |
| 3.2.2.4 Pelabelan | Provenance; negatif = benign + single-target; jumlah host = parameter desain | PNETLab sesuai (D5, D26) | CIC: label dari desain konstruksi |
| 3.2.2.4 Ablation | Tanpa `n_unique_dst` dan tanpa volume | Ada (`agg_flow_no_dst_count`, `..._no_volume`) | Ulangi pada data latih baru |
| 3.2.2.5 Imbalance | class_weight / scale_pos_weight; SMOTE/undersampling hanya di latih | Pembobotan saja | Pertahankan pembobotan, resampling sebagai uji opsional (T9) |
| 3.2.3.1 Window | (/24, 60 s), flow masuk window menurut waktu mulai | `spread` utama (D22), `start` pembanding | Tetap deviasi lama (perlu persetujuan pembimbing) |
| 3.2.3.2 Fitur | Daftar fitur agregat + fitur flow | `agg` (12) + `agg_flow` (45) | Sudah. Pada data CIC, fitur flow tidak membawa sinyal carpet (fitur flow asli dipertahankan) → catat |
| 3.2.4.1 Model | RF utama, XGB pembanding | Sama | Sesuai |
| 3.2.4.2 Data latih | CIC (rekonstruksi) + PNETLab | PNETLab saja | **Gap utama** |
| 3.2.4.3 Split | 80:20 atau 70:30 stratified + stratified k-fold 5/10; uji sekali | Hold-out per sesi + StratifiedGroupKFold | Keputusan T6 |
| 3.2.4.4 Tuning | Grid/random search; RF 6 param, XGB 8 param termasuk `scale_pos_weight` | D23: 30 kombinasi, `scale_pos_weight` tidak disetel | Tambah `scale_pos_weight` ke ruang cari (T8) |
| 3.2.5 Metrik | Accuracy, precision, recall, F1, CM, ROC-AUC, FPR, inference time, feature importance (impurity + permutation untuk RF, gain untuk XGB) | Semua ada + PR-AUC, D27 | Pastikan XGB gain dan RF permutation dilaporkan di run final |

## 2. Desain rekonstruksi CIC-DDoS2019

Ide dari `exp-synthetic` yang dipakai ulang: pemetaan ulang `Dst IP`, grid jumlah target, fold per blok serangan. Yang diganti: latar MAWI.

1. **Sumber serangan.** Flow berlabel serangan dari 6 file hari 01-12. Vektor: DNS, NTP, LDAP, SSDP, UDP (amplifikasi/UDP) + Syn (vektor SYN yang disebut PDF). Waktu flow asli dipakai untuk membentuk "segmen" 60 detik per vektor.
2. **Satu /24 sintetis** (misal `10.99.0.0/24`, tidak tumpang tindih dengan PNETLab dan MAWI). Host aktif latar = sebagian kecil host /24 itu.
3. **Window carpet (label 1).** Satu segmen serangan 60 s dipetakan ke `N` host /24 target. Grid `N` = {4, 8, 12, 16, 32, 64, 128} (mengisi celah 5–12 tujuan yang tidak ada di PNETLab). Sebaran: `uniform` (round-robin per flow) dan `skewed` (Zipf, s=1). Atribut flow selain `Dst IP` tidak diubah. Volume dipertahankan sesuai segmen, tidak diskalakan.
4. **Window single-target (label 0).** Segmen dari vektor yang sama, semua flow ke satu host. Jumlah window per vektor sama dengan carpet, supaya vektor bukan jalan pintas.
5. **Latar benign.** Tanpa MAWI. Opsi di T3. Latar ditempel ke window carpet, single-target, dan benign-saja, supaya keberadaan latar juga bukan jalan pintas.
6. **Benign sulit (opsional, T4).** Window benign yang disebar ke banyak host (mirip `benign_hard` PNETLab), supaya model tidak belajar "banyak tujuan = carpet".
7. **Label.** Dari desain (`carpet`/`focused`/`benign`), disimpan bersama `N`, sebaran, vektor, id segmen. Tidak ada ambang fitur.
8. **Anti-bocor.** Satu segmen serangan dan satu blok latar dipakai hanya di satu fold. Grup = blok serangan berurutan per vektor (mis. 5 menit), sehingga flow tetangga tidak menyeberang fold. Pasangan carpet dan single-target dari blok yang sama masuk fold yang sama.
9. **Fitur.** Pipeline `features.py` yang sama dijalankan pada window rekonstruksi. Mapping kolom CIC-V3 → nama 4.0 di satu tempat (`io.py`), diuji.
10. **Parameter dilaporkan**: grid `N`, sebaran, jumlah window per sel, sumber latar, seed.

Keterbatasan yang wajib ditulis: data sintetis membuktikan model mengenali pola yang kita rancang, bukan seluruh varian carpet nyata; fitur flow-level CIC berasal dari serangan single-target sehingga tidak membawa sinyal carpet.

## 3. Susunan data latih / uji

| Peran | Isi (rekomendasi) |
|---|---|
| Latih + CV | CIC rekonstruksi (porsi latih, lihat T6) + PNETLab S1 + A |
| Uji CIC | Blok CIC yang disisihkan (20%, per blok waktu per vektor), dikunci sebelum dibuka |
| Uji PNETLab | Sesi B + C (T5) |
| Uji eksternal | MAWI, hanya hari yang belum pernah dipakai (T7), tidak pernah masuk latih/latar |

Status B/C: sudah pernah dibuka sekali untuk model D32. Hasil itu tidak dipakai untuk memilih apa pun di model baru, tapi tetap perlu ditulis jujur bahwa B/C bukan data yang sama sekali belum pernah dilihat peneliti.

## 4. Keputusan yang perlu disetujui

| ID | Pertanyaan | Opsi | Rekomendasi |
|---|---|---|---|
| T1 | Hari CIC yang dipakai | (a) 01-12 saja (sudah ada); (b) unduh 03-11 juga (vektor sama + MSSQL, NetBIOS, SNMP, TFTP, UDPLag) untuk uji vektor yang tidak dilatih | **(a)** untuk latih/uji; (b) hanya kalau waktu cukup, sebagai uji vektor baru |
| T2 | Grid `N` dan sebaran | {4,8,12,16,32,64,128} × {uniform, skewed} | Setuju grid ini |
| T3 | Latar benign rekonstruksi | (a) benign CIC saja (22,7 rb flow, tipis); (b) benign PNETLab S1+A (latih) dipetakan ke /24 sintetis + benign CIC; (c) tanpa latar | **(b)**, benign PNETLab dari porsi latih saja, tidak pernah dari B/C |
| T4 | Benign sulit sintetis (benign disebar ke banyak host) | ya / tidak | **Ya**, kalau tidak model mudah belajar "banyak tujuan = carpet" |
| T5 | Uji PNETLab | (a) B + C (sudah dibuka untuk D32); (b) sisihkan baru dari S1+A (data latih berkurang); (c) keduanya | **(a)**, catat sebagai deviasi |
| T6 | Skema split | (a) PDF apa adanya: split acak stratified 80:20 per window + stratified 5-fold; (b) grouped + stratified (per blok/run) 80:20 + StratifiedGroupKFold 5, catat sebagai deviasi | **(b)**. Window bertetangga hampir identik; split acak terbukti optimis (CV acak PR-AUC 0,998 vs grouped 0,971 di overfit_analysis). Bisa juga lapor (a) sebagai pembanding |
| T7 | Hari MAWI untuk uji | (a) hanya hari baru (`.done`, selain 3 hari D36); (b) semua termasuk D36 | **(a)**, D36 dilaporkan terpisah |
| T8 | Tuning | D23 + tambah `scale_pos_weight` (XGB) dan grid PDF 3.2.4.4 | Randomized 30 kombinasi, 5 fold grouped, skor PR-AUC |
| T9 | Imbalance | (a) pembobotan saja; (b) + uji SMOTE/undersampling di fold latih | **(a)** utama, (b) sekali di CV sebagai catatan |
| T10 | Jalur window | `spread` (D22) atau `start` (PDF) | `spread` utama, `start` pembanding (sama seperti sekarang) |
| T11 | Eksperimen tambahan | latih CIC saja → uji PNETLab (zero-shot), dan latih PNETLab saja → uji CIC | Ya, keduanya di CV/dev saja, bukan di data uji akhir |

## 5. Tahapan

| # | Tahap | Cek penerimaan | Waktu |
|---|---|---|---|
| TS-0 | Catat DT1.. di `IMPLEMENTATION.md` | Tabel keputusan + change log | 0,5 jam |
| TS-1 | Reader CIC + mapping kolom V3→4.0 | Tes mapping; laporan beda kolom; jumlah baris per vektor cocok dengan hitungan di bagian 0 | 2 jam |
| TS-2 | Profil & bersih CIC (D10, D11) | Jumlah baris dihapus dicatat per alasan | 1 jam |
| TS-3 | Desain rekonstruksi (segmen, grid, latar, grup) → tabel desain + split terkunci | Grup tidak menyeberang fold/uji; tiap fold punya semua vektor dan kelas | 3 jam |
| TS-4 | Bangun window + fitur (`data/thesis_scope/`) | Tes: carpet `N` host → `n_unique_dst ≥ N`; single-target → 1 host target; label hanya dari desain | 3 jam |
| TS-5 | Gabung dengan PNETLab S1+A, baseline + CV + tuning | Baseline satu ambang dilaporkan; alarm shuffle AUC≈0,5 | 3 jam |
| TS-6 | Ablation PDF (tanpa `n_unique_dst`, tanpa volume, keduanya) + T11 | Tabel ablation | 2 jam |
| TS-7 | Deklarasi final (json) + uji sekali: CIC uji, B+C, MAWI | Skrip menolak run kedua; semua metrik 3.2.5 + feature importance | 2 jam |
| TS-8 | Ringkasan `reports/thesis_scope/summary.md` + update README bagian 6 | Angka dari run nyata | 1,5 jam |

Total kira-kira 18 jam kerja agen, belum termasuk unduhan T1(b).
