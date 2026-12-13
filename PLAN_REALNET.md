# PLAN_REALNET.md

Rencana **perbaikan model agar siap dipakai di jaringan nyata**. Dikerjakan di branch `enhance-realnet`.
Baca `AGENT.md` dan `IMPLEMENTATION.md` dulu. Semua aturannya tetap berlaku.

Cara kerja:
- Satu tugas per sesi. Sebelum mulai, keputusan yang dibutuhkan (bagian 3) harus sudah dicentang.
- Setelah selesai: jalankan cek penerimaan dan `pytest -q`, perbarui tabel status (bagian 4), laporkan angka asli.
- Lingkungan: `PYTHONPATH=src .venv/Scripts/python.exe scripts/<nama>.py`. Docker Desktop harus menyala untuk ekstraksi.
- Jangan commit atau push kecuali diminta.

---

## 0. Masalah yang diperbaiki

Uji eksternal MAWI (D36, `reports/experiments_mawi/summary.md`) menunjukkan bahwa model D32 **tidak siap untuk jaringan nyata**.

| Temuan | Angka |
|---|---|
| Tingkat alarm RF pada jendela /24 yang ramai (≥ 20 flow per menit) | **48,3%** (518 dari 1.073 jendela, 72 dari 180 /24) |
| Alarm yang jatuh pada anomali MAWILab | hanya 22 dari 518 |
| Tingkat alarm menurut jumlah host tujuan aktif | 1–4 host: 0%, 10–19: 50%, ≥ 40: 91% |
| `n_unique_dst` jendela negatif di data latih | median 6, maksimum 50 |
| `n_unique_dst` jendela MAWI | median 18, persentil ke-90 sebanyak 63 |
| Intensitas jendela yang kena alarm | median 4,7 paket per tujuan per menit, 90% punya ≥ 20 sumber |

**Akar masalahnya adalah pergeseran domain.** Di testbed, "normal" berarti jaringan kecil, sehingga model belajar bahwa "banyak tujuan yang merata = carpet". Di internet, /24 yang ramai memang wajar diakses ke puluhan host dari banyak sumber. Model tidak tahu apa yang normal untuk subnet itu sendiri, dan tidak melihat intensitas per host.

## 1. Tujuan dan kriteria sukses

**Tujuan:** model baru (kode kerja **RN**) yang:
1. mempertahankan deteksi carpet di testbed;
2. menurunkan alarm palsu di trafik nyata ke tingkat yang bisa dipakai operator.

**Kriteria sukses** (ditetapkan sekarang, sebelum ada model RN; angka final dikunci di keputusan R7):

| Ukuran | Data | Target |
|---|---|---|
| Tingkat alarm per jendela /24 | MAWI hari uji (baru, belum pernah dilihat) | **≤ 1%** pada ambang utama |
| Alarm per /24 per jam | MAWI hari uji | ≤ 0,5 |
| Recall jendela carpet | Carpet sintetis di atas MAWI hari uji, ≥ 8 target | ≥ 0,90 |
| Recall jendela carpet | Sesi B dan C (sekunder, karena hasilnya sudah pernah dilihat) | B ≥ 0,95, C ≥ 0,90 |
| FPR | Sesi B dan C | ≤ 0,02 |

Kalau target tidak tercapai, hasilnya tetap dilaporkan apa adanya. Target **tidak** diturunkan setelah melihat hasil.

## 2. Aturan anti-bias (wajib)

1. **D32 tidak disentuh.** Model D32, hasil B, C, dan MAWI D36 tetap menjadi hasil utama skripsi. RN dilaporkan sebagai bab perbaikan.
2. **Partisi MAWI per hari.** Setiap hari MAWI masuk tepat satu peran:
   - **latih**: negatif benign dan latar untuk injeksi carpet;
   - **validasi**: pilih ambang dan parameter;
   - **uji**: dikunci dan hanya dipakai sekali.
3. **Tiga hari D36 (2023-01-15, 2023-04-01, 2023-07-01) sudah pernah dilihat.** Hari-hari itu hanya boleh menjadi data **dev/diagnostik**, tidak boleh menjadi uji akhir RN.
4. **Hari uji diunduh dan diekstrak, tapi tidak dibuka** (tidak ada statistik, tidak ada prediksi) sampai deklarasi RN dikunci.
5. **Label berasal dari desain, bukan dari fitur.** Jendela MAWI = benign. Jendela berisi carpet hasil injeksi = carpet. Jendela berisi focused hasil injeksi = focused (negatif).
6. **Jendela pada /24 yang berlabel `anomalous` di MAWILab dibuang dari data latih** (bukan dilabel ulang). Di data uji tetap dihitung dan dilaporkan terpisah, sama seperti di D36.
7. **CV dikelompokkan per hari MAWI dan per run PNETLab.** Tidak boleh ada satu hari atau satu run yang muncul di dua fold.
8. **Satu kali uji final.** Script final menolak dijalankan kedua kali, sama seperti `run_final.py`.
9. **B dan C adalah uji sekunder untuk RN.** Hasilnya sudah dikenal, sehingga tidak boleh dipakai untuk memilih fitur, parameter, atau ambang.

## 3. Keputusan yang harus disetujui manusia dulu

Setelah disetujui, salin ke tabel keputusan `IMPLEMENTATION.md` dengan nomor D berikutnya (mulai D37).

| ID | Pertanyaan | Rekomendasi | Dipakai oleh | Status |
|---|---|---|---|---|
| R1 | Definisi baseline per subnet? | Untuk setiap (/24, jendela t), baseline = **persentil ke-20 dari K = 5 jendela sebelumnya** pada /24 yang sama (t−5 sampai t−1). Persentil bawah dipakai supaya baseline tidak cepat "ikut naik" selama serangan berlangsung. Jendela yang belum punya 5 jendela riwayat ditandai `exclude_no_history`. Trace MAWI 15 menit, jadi kehilangan 5 menit pertama; PNETLab punya riwayat panjang. | RN-2 | [x] |
| R2 | Berapa hari MAWI, dan bagaimana pembagiannya? | **12 hari baru** samplepoint-F pukul 14:00, tersebar pada 2023–2024, semuanya punya label MAWILab dan tidak bertabrakan dengan hari D36: **6 latih, 2 validasi, 4 uji**. Daftar tanggal dikunci di `config` sebelum unduh. | RN-1 | [x] |
| R3 | Sampel /24 di MAWI? | Sama dengan D36 (5 bit terakhir oktet ke-3 tujuan = 0, sekitar 1/32 /24), supaya konsisten dan muat di CICFlowMeter. | RN-1 | [x] |
| R4 | Sumber carpet (positif) untuk latar nyata? | Dua sumber, dilaporkan terpisah: (a) **flow serangan PNETLab** (S1+A trainval) yang IP tujuannya ditulis ulang ke /24 MAWI hari latih; (b) **CIC-DDoS2019** (kode dari branch `exp-synthetic`). Sumber (a) dikerjakan dulu karena paling dekat dengan data asli kita. Negatif focused dibuat dari serangan yang sama dengan 1–3 target. | RN-4 | [x] |
| R5 | Set fitur RN? | `realnet` = 12 fitur agregat lama + **fitur baseline** (rasio dan selisih terhadap baseline untuk `n_unique_dst`, `dst_entropy_norm`, `total_pkts`, `n_unique_src`) + **fitur intensitas** (paket per tujuan, byte per tujuan, porsi paket ke 20% host teratas) + **fitur refleksi** (porsi flow dengan port sumber 53/123/161/389/1900/11211, entropi port sumber). Fitur flow (33) **tidak** dipakai di set utama, karena bergeser kuat antar sumber data (adversarial AUC 0,97–0,99); fitur flow hanya dipakai di ablasi. | RN-2, RN-3, RN-6 | [x] |
| R6 | Model? | RF tetap model utama, XGB sebagai pembanding, tuning kecil (10 kombinasi) dengan CV per hari/run. Sama dengan alasan di D32. | RN-6 | [x] |
| R7 | Angka target final? | Seperti bagian 1. Dikunci di deklarasi RN sebelum uji final. | RN-8 | [x] |
| R8 | Jumlah run injeksi per hari latih? | 40 carpet + 20 focused per hari, dengan target {4, 6, 8, 12, 16, 32, 64}, sebaran uniform dan skewed, intensitas {0,5×, 2×, 10×} median paket /24 tuan rumah. Grid yang sama dengan rencana `exp-synthetic`. | RN-4 | [x] |

## 4. Tabel status dan urutan

| Tugas | Isi | Butuh | Status |
|---|---|---|---|
| RN-0 | Infrastruktur: registri hari MAWI (peran latih/val/uji), loader MAWI ke format flow pipeline, tes | – | done |
| RN-1 | Unduh dan ekstrak 12 hari MAWI (`tools/mawi_extract.sh`) | R2, R3 | done |
| RN-2 | Fitur baseline per subnet di `carpet.features`, dengan tes | R1, R5 | done |
| RN-3 | Fitur intensitas dan refleksi, dengan tes (butuh kolom `Src Port`) | R5 | done |
| RN-4 | Injeksi carpet dan focused ke MAWI hari latih dan validasi; label dari desain | R4, R8 | done |
| RN-5 | Diagnostik: apakah fitur baru memisahkan carpet dari /24 MAWI yang ramai? Dikerjakan di hari dev D36 dan hari latih saja | RN-2, RN-3 | done |
| RN-6 | Tabel latih gabungan (PNETLab trainval + MAWI latih + injeksi), CV per kelompok, tuning kecil | RN-4, R6 | done |
| RN-7 | Ablasi: tanpa baseline, tanpa intensitas, tanpa refleksi, plus fitur flow | RN-6 | done |
| RN-8 | Deklarasi RN (D3x) lalu uji final sekali: MAWI hari uji + injeksi di hari uji + B + C | RN-6, RN-7, R7 | done |
| RN-9 | Laporan `reports/realnet/summary.md` dan bahan untuk naskah | RN-8 | done |

## 5. Detail tugas

### RN-0 Infrastruktur
- **Kode:** `src/carpet/mawi.py` berisi `read_trace` dan `window_table` (dipindah dari `scripts/run_mawi.py`), `mawilab_subnets`, dan registri `MAWI_DAYS = {tanggal: peran}`.
- `scripts/run_mawi.py` (D36) tetap bisa dijalankan dan menghasilkan angka yang sama.
- **Cek penerimaan:** `pytest -q` hijau, dan `run_mawi.py` memberi tingkat alarm yang identik dengan D36 kalau `metrics.csv` dihapus di folder sementara.

### RN-1 Data MAWI
- Daftar 12 tanggal ditulis di registri **sebelum** unduhan dimulai.
- Hari uji diekstrak ke `dataset/mawi/csv/`, tapi tidak dibaca oleh script mana pun kecuali script final (dicek dengan guard di loader).
- **Cek penerimaan:** setiap hari ada 3 CSV dan `.done`. Statistik jumlah flow hanya untuk hari latih dan validasi.

### RN-2 Fitur baseline
- Fitur baru per (/24, t):
  - `X_ratio = X_t / (baseline_X + 1)`
  - `X_delta = X_t − baseline_X`

  untuk X ∈ {`n_unique_dst`, `dst_entropy_norm`, `total_pkts`, `n_unique_src`}, dengan baseline sesuai R1.
- Jendela yang tidak muncul (tidak ada trafik) dihitung sebagai 0 di riwayat, tidak dilewati.
- **PNETLab:** riwayat dihitung dari tangkapan penuh. Run carpet 12 menit, sehingga jendela ke-6 dan seterusnya punya baseline yang sudah tercampur serangan. Persentil ke-20 meredam efek ini; recall per menit-ke-N dilaporkan untuk membuktikannya.
- **Sesi C:** jeda antar run hanya 2 menit, sehingga baseline bisa tercemar run sebelumnya. Ini dicatat sebagai keterbatasan.
- **Tes:**
  - jendela pertama sebuah /24 mendapat `exclude_no_history`;
  - baseline konstan menghasilkan rasio 1;
  - lonjakan 10× menghasilkan rasio sekitar 10.

### RN-3 Fitur intensitas dan refleksi
- **Intensitas:**
  - `pkts_per_dst = total_pkts / n_unique_dst`
  - `bytes_per_dst`
  - `top20_share` = porsi paket ke 20% host teratas
- **Refleksi:**
  - `reflect_sport_share` = porsi flow dengan `Src Port` ∈ {53, 123, 161, 389, 1900, 11211, 19, 17}
  - `sport_entropy_norm`
- Kolom `Src Port` sudah ada di CSV dan perlu ikut dibaca di ingest.
- **Tes:** jendela buatan dengan nilai yang diketahui.

### RN-4 Injeksi ke MAWI
- Memakai ulang `synth.inject` dari `exp-synthetic`: tulis ulang IP tujuan ke N host di /24 tuan rumah, IP sumber sesuai mode, geser waktu.
- **Sumber (a) PNETLab:** flow serangan dari run carpet/focused S1+A trainval (hanya flow dari IP penyerang). Sumber (b) CIC dikerjakan sesudahnya.
- /24 tuan rumah = /24 MAWI yang ramai (setiap jendela ≥ 20 flow) di hari yang sama. Satu run per (hari, /24).
- **Cek penerimaan:**
  - `run_facts.csv`: target yang benar-benar terkena = N;
  - laju yang tercapai berada dalam ±20% dari target;
  - tidak ada /24 tuan rumah yang dipakai dua kali.

### RN-5 Diagnostik (tidak boleh memakai hari uji)
- Di hari dev D36 dan hari latih, bandingkan distribusi fitur baru pada tiga kelompok: /24 MAWI ramai yang membuat D32 alarm, carpet injeksi, dan carpet PNETLab.
- **Cek penerimaan:** tabel dan grafik di `reports/realnet/diag/`. Kalau fitur baru tidak memisahkan kelompok-kelompok itu, berhenti dan laporkan dulu sebelum RN-6.

### RN-6 Pelatihan
- Tabel latih = PNETLab S1+A trainval + MAWI hari latih (benign) + injeksi hari latih.
- Grup CV: run PNETLab, run injeksi, dan (hari, /24) MAWI. Fold dibuat per hari MAWI supaya satu hari tidak terbelah.
- Ambang utama dipilih dari prediksi out-of-fold dan hari validasi: tingkat alarm ≤ 1% pada MAWI validasi.
- **Cek penerimaan:**
  - recall CV per sumber (PNETLab dan injeksi);
  - tingkat alarm di MAWI validasi;
  - uji permutasi singkat (10 kali) lolos.

### RN-7 Ablasi
- Set fitur: `realnet`, tanpa baseline, tanpa intensitas, tanpa refleksi, `realnet` + flow, dan fitur lama `agg_flow`, semuanya dilatih dengan data RN-6.
- **Cek penerimaan:** tabel recall dan tingkat alarm validasi per set. Hasil ini menjawab fitur mana yang benar-benar menurunkan alarm palsu.

### RN-8 Uji final sekali
- Deklarasi ditulis di `models/rn_declaration.json` dan `IMPLEMENTATION.md`: fitur, parameter, ambang, hari uji, dan target R7.
- Script `scripts/run_rn_final.py` menolak dijalankan kedua kali. Isinya:
  - MAWI hari uji: tingkat alarm per jendela dan per /24 per jam, dipisah menurut label MAWILab;
  - injeksi carpet/focused di hari uji: recall dan FPR focused;
  - B dan C: recall dan FPR, ditandai sekunder;
  - pembanding di baris data yang sama: D32 dan ambang tunggal pada `n_unique_dst_ratio`.

### RN-9 Laporan
- `reports/realnet/summary.md` dengan format yang sama seperti `overfit_analysis/summary.md`: ringkasan, metode, hasil, interpretasi, keterbatasan, daftar file.

## 6. Risiko

| Risiko | Dampak | Mitigasi |
|---|---|---|
| Trace MAWI hanya 15 menit, dan baseline butuh 5 menit riwayat | Sepertiga jendela MAWI hilang | Ini sudah diterima di R1. Kalau kurang, tambah jumlah hari. |
| Baseline ikut naik selama serangan panjang | Recall turun di menit-menit akhir run | Baseline memakai persentil bawah; recall per menit dilaporkan |
| Injeksi PNETLab ke MAWI tetap "sintetis di atas nyata" | Recall injeksi bisa terlalu optimis | Tetap ada B dan C (carpet asli) sebagai uji sekunder; ditulis terbuka |
| Scan internet asli mirip carpet bervolume rendah | Sebagian alarm di MAWI uji bisa memang serangan atau scan | Laporkan profil alarm dan kecocokannya dengan MAWILab, tanpa melabel ulang |
| Disk (55 GB kosong, sekitar 3 GB sementara per hari) | Unduhan gagal | Proses per hari, hapus pcap setelah ekstraksi (sudah dilakukan skrip) |
| Ruang lingkup skripsi membengkak | Waktu | RN dikerjakan sebagai bab perbaikan; dosen ditanya dulu (bagian 8) |

## 7. Yang tidak dikerjakan

- Deep learning atau model sekuens. RF/XGB dengan fitur yang lebih baik dulu.
- Deteksi online sungguhan (streaming). Latensi cukup diperkirakan seperti PL-7.
- Data produksi dari jaringan kampus atau ISP (butuh izin). Disebut sebagai penelitian lanjutan.
- Mengubah atau melatih ulang D32.

## 8. Yang perlu ditanyakan ke dosen

- **(terbuka, tanyakan ke dosen)** Apakah RN masuk skripsi sebagai bab perbaikan, atau cukup ditulis sebagai saran penelitian lanjutan?
- Apakah pemakaian MAWI sebagai data latih (benign) dan CIC-DDoS2019 untuk rekonstruksi carpet disetujui? Ini terkait K6.

## 9. Selesai jika

- RN-0 sampai RN-9 berstatus `done`.
- Uji final dijalankan tepat sekali, dan hasilnya dilaporkan terhadap target R7, tercapai atau tidak.
- `IMPLEMENTATION.md` memuat semua keputusan R1–R8 sebagai D37 dan seterusnya, ditambah deklarasi RN.
- `pytest -q` hijau.
