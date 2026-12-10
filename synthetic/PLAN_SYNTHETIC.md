# Rekonstruksi Data Sintetis Carpet Bombing (CIC-DDoS2019 + MAWI)

Folder ini adalah eksperimen **terpisah** dari pipeline utama. Ia tidak mengubah `src/carpet`, deklarasi D32, model final, maupun hold-out sesi B. Kode utama hanya di-*import* (penetapan jendela `spread`, 45 fitur, model RF/XGBoost dengan parameter D32), sehingga jendela sintetis dihitung persis sama dengan jendela PNETLab.

Status: kode jadi dan dites dengan data palsu (8 tes lulus). Data asli belum diunduh. **K6 (CIC-DDoS2019 masuk ruang lingkup atau tidak) belum disetujui dosen.**

## 1. Tujuan

Data PNETLab punya celah yang tidak bisa ditutup dengan capture tambahan:
- jumlah target terbatas (subnet 1 hanya 64 host);
- satu alat serangan (hping3);
- trafik normal buatan.

Data sintetis dipakai untuk tiga pertanyaan:

1. **Kurva jumlah target.** Apakah model bisa mengenali carpet pada 4, 6, 8, 12, 16, 32, 64, dan 128 target? Ini mengisi celah 4–12 target, yang menjadi titik buta di sesi A.
2. **Vektor yang tidak pernah dilihat (zero-shot).** Model dilatih pada DNS, NTP, SYN, dan UDP, lalu diuji pada SSDP, LDAP, MSSQL, NetBIOS, SNMP, TFTP, Portmap, UDP-lag, dan WebDDoS, mengikuti cara DoLLM.
3. **Lintas sumber.** Model dilatih di data sintetis lalu diuji di PNETLab (S1 + A, data latih saja), dan sebaliknya. Pertanyaannya: apakah pola yang dipelajari berpindah antarsumber data?

Data sintetis **tidak** dicampur ke data latih model utama, dan **tidak** dipakai untuk mengklaim bahwa model mendeteksi carpet bombing sungguhan.

## 2. Referensi dan apa yang diambil

- **DoLLM (Li dkk., 2024), bagian 6.1.**
  - Diambil: flow serangan CIC-DDoS2019 dicampur dengan flow benign MAWI; IP tujuan serangan ditulis ulang ke IP di dalam subnet yang dipilih secara acak; IP sumber ditulis ulang.
  - Diambil juga: uji zero-shot per vektor (Dataset A ke Dataset B) dan skenario tidak seimbang.
  - **Bedanya:** DoLLM mengklasifikasikan per flow dengan waktu datang acak. Di sini unitnya jendela (subnet /24, 60 detik), jadi urutan dan jarak waktu antarflow dipertahankan (hanya digeser). Waktu acak akan meratakan laju per menit.
- **NetRadar (Pan dkk.).** Benign diduplikasi dengan waktu mulai acak; carpet direkonstruksi dari pola trace nyata (32 server SYN, target berganti setiap 2 detik). Diambil: rekonstruksi adalah pilihan desain yang harus dilaporkan terbuka.
- **Heinrich dkk. (New Kids on the DRDoS Block).** Dipakai untuk rentang parameter yang realistis:
  - carpet rata-rata mengenai 6,2% alamat satu blok (sekitar 16 host /24), dan 1,7% serangan mengenai 90% blok atau lebih;
  - contoh nyata: 43 IP dalam 14 menit;
  - semakin banyak target, semakin sedikit request per host. Inilah alasan grid intensitas memuat nilai rendah.
- **MAWILab (Fontugne dkk.).** Label anomali MAWI. Di sini MAWI hanya dipakai sebagai latar benign. Jendela yang ditandai anomali oleh MAWILab sebaiknya dibuang dari pool benign (lihat bagian 6).
- **Breiman (RF) dan Chen & Guestrin (XGBoost).** Dasar kedua model. Parameternya diambil dari D32 tanpa tuning ulang.
- Paper lain (Lightweight ML pada NSL-KDD, Applied Sciences, Scientific Reports, SOAR4DER, DigiSecForensics) hanya menjadi latar belakang Bab 2 dan tidak dipakai dalam rekonstruksi.

## 3. Alur

```
raw/cic_ddos2019/*.csv  ─┐
                         ├─ s1_pools ─> attack_pool, segments ─┐
raw/mawi/*.csv  ─────────┘             benign_pool, host_subnets ├─ s2_design ─> scenarios ─ s3_build ─> table ─ s4_experiments ─> reports/
```

### Langkah 0: unduh data (manual)

1. **CIC-DDoS2019, versi CSV (bukan pcap).** Dari https://www.unb.ca/cic/datasets/ddos-2019.html, unduh `CSV-01-12.zip` dan `CSV-03-11.zip`, lalu ekstrak ke `synthetic/raw/cic_ddos2019/`. Ukurannya puluhan GB setelah diekstrak, jadi siapkan ruang disk.
2. **MAWI samplepoint-F.** Dari https://mawi.wide.ad.jp/mawi/, ambil beberapa trace 15 menit dari **hari yang berbeda**. Setiap trace diproses dengan **CICFlowMeter 4.0 yang sama** (timeout 120 detik), lalu CSV-nya disimpan ke `synthetic/raw/mawi/<nama_trace>.csv`. Nama file dipakai sebagai ID trace.
3. **Jumlah trace:** setiap (trace, /24) hanya menampung satu run, dan fold dibagi per trace. Butuh minimal 5 trace (5 fold). Total /24 yang cukup ramai harus melebihi jumlah run (bawaan 550).

### Langkah 1: `s1_pools.py`

- **CIC:**
  - nama kolom CICFlowMeter-V3 (berawalan spasi, misalnya `Total Fwd Packets`) dipetakan ke nama 4.0 milik kita;
  - kolom duplikat `Fwd Header Length.1` dibuang;
  - baris BENIGN dibuang;
  - label dinormalkan menjadi vektor (`DrDoS_DNS` menjadi `dns`).
- **Segmen serangan:** serangan dipotong per blok. Satu blok adalah satu serangan kontinu: file dan vektor sama, tanpa jeda lebih dari 60 detik. Blok dipotong menjadi segmen 10 menit, dan **fold diberikan per blok**, sehingga dua potongan dari serangan yang sama tidak pernah berada di fold berbeda.
- **MAWI:** hanya tujuan IPv4. Sebuah /24 layak menjadi "tuan rumah" run kalau setiap jendela, dari satu menit sebelum t0 sampai akhir run, punya minimal 20 flow (aturan bergaya P9). **Fold diberikan per trace.**

### Langkah 2: `s2_design.py`

Satu baris per run, diacak dengan seed 42, dan ditulis **sekali sebelum fitur apa pun ada**. Script menolak menimpa file desain tanpa `--overwrite`.

- **Pasangan segmen dan tuan rumah:** setiap run memasangkan satu segmen dan satu (trace, /24) dari **fold yang sama**.
- **Grid parameter:**
  - target carpet: 4, 6, 8, 12, 16, 32, 64, 128;
  - target focused: 1, 2, 3;
  - sebaran: `uniform`, atau `skewed` (20% host menerima separuh flow, definisi yang sama dengan skema PNETLab);
  - sumber: 1 IP, pool 100 IP di `100.64.0.0/10`, atau IP CIC asli;
  - intensitas: 0,5×, 2×, atau 10× median paket per menit benign /24 tersebut.
- **Jumlah run:** bawaan 400 carpet dan 150 focused. Bisa diubah lewat `SYNTH_N_CARPET` dan `SYNTH_N_FOCUSED`.

### Langkah 3: `s3_build.py`

Per trace MAWI:

1. **Injeksi** (`inject.py`), untuk setiap run:
   - flow segmen dikurangi secara acak (flow utuh, tidak pernah dipotong) sampai laju target tercapai. Serangan yang lebih lemah dari target dibiarkan, tidak digandakan;
   - IP tujuan ditulis ulang ke N host /24 sesuai bobot sebaran;
   - IP sumber ditulis ulang sesuai mode;
   - waktu digeser ke t0.

   **Kolom per-flow lainnya tidak diubah.**
2. **Fitur:** flow benign trace digabung dengan flow injeksi, lalu dibersihkan (sel inf atau negatif dikosongkan), lalu `carpet.windows.assign` (`spread`), `carpet.features` (12 fitur agregat), dan `flow_summary` (33 fitur).
3. **Label dari desain:**
   - jendela di dalam run carpet: 1;
   - jendela di dalam run focused: 0, subclass `focused`;
   - jendela setelah run, selama 120 + 60 detik: `exclude_tail`, karena ekor `spread` dan timeout masih membawa paket serangan;
   - jendela benign dengan kurang dari 20 flow: `exclude_quiet`.
4. **Sampel negatif:** semua jendela run disimpan, ditambah 5 jendela benign per jendela carpet, per fold.

Keluaran: `data/table.parquet` dan `reports/run_facts.csv` (porsi yang dipertahankan, laju tercapai, dan jumlah host yang benar-benar terkena untuk setiap run).

### Langkah 4: `s4_experiments.py`

Model dan parameter diambil apa adanya dari `models/pl12_declaration.json`. Pembanding: aturan satu ambang `dst_entropy_norm` dan `n_unique_dst`. Setiap eksperimen dijalankan dua kali, dengan set fitur `agg_flow` (45, D32) dan `agg` (12).

- **E1, CV per fold:** metrik keseluruhan, recall per jumlah target, vektor, intensitas, sebaran, dan sumber, serta laju alarm pada focused.
- **E2, zero-shot per vektor:** latih pada vektor bawaan dan fold lain, uji pada vektor baru di fold sisanya.
- **E3, lintas sumber:** sintetis ke PNETLab, dan PNETLab ke sintetis. PNETLab dibaca hanya lewat `carpet.table.trainval`, dan script menolak berjalan kalau `CARPET_CAPTURES` bukan `S1,A`. **Sesi B tidak pernah dibaca.**

Perintah:
```
.venv/Scripts/python.exe synthetic/scripts/s1_pools.py
.venv/Scripts/python.exe synthetic/scripts/s2_design.py
.venv/Scripts/python.exe synthetic/scripts/s3_build.py
.venv/Scripts/python.exe synthetic/scripts/s4_experiments.py e1 e2
CARPET_CAPTURES=S1,A .venv/Scripts/python.exe synthetic/scripts/s4_experiments.py e3
.venv/Scripts/python.exe -m pytest synthetic/tests
```

## 4. Aturan anti-bias (wajib ditulis di skripsi)

1. **Sintetis di atas sintetis.** Hasilnya membuktikan model menemukan pola carpet yang **kita definisikan**, bukan carpet bombing sungguhan. Kalimat kesimpulan harus berbunyi "pada data rekonstruksi ...".
2. **Pola sebaran menentukan hasil.** Sebaran rata membuat entropi mendekati 1, sehingga satu ambang sudah cukup. Karena itu sebaran `skewed` wajib ada, dan hasil dilaporkan per sebaran.
3. **Fitur per-flow tidak membawa sinyal carpet.** Fitur per-flow berasal dari serangan satu korban. Klaim proposal bahwa "flow dan agregat saling melengkapi" tidak bisa diuji di data ini. Karena itu E1 sampai E3 juga dijalankan dengan set `agg` saja.
4. **Jalan pintas vektor.** Negatif focused memakai **segmen dan vektor yang sama** dengan carpet, sehingga satu-satunya beda adalah sebaran, bukan jenis serangan.
5. **Kebocoran data.** Fold dibagi per blok serangan dan per trace MAWI. Satu run tidak pernah muncul di dua fold.
6. **Volume bisa membocorkan jawaban.** Serangan CIC jauh lebih besar dari trafik /24 MAWI. Pengurangan flow ke 0,5–10× laju benign mencegah model menang hanya karena volume. Laporkan recall per intensitas.
7. **Beda CICFlowMeter-V3 dan 4.0.** Kolom flow CIC dihitung dengan versi berbeda dari PNETLab dan MAWI. Hasil lintas sumber dengan `agg_flow` bisa terpengaruh perbedaan ini. Angka `agg` lebih bersih.
8. **Parameter adalah pilihan desain.** Grid target, sebaran, sumber, dan intensitas dilaporkan di samping setiap angka.

## 5. Dampak ke rencana lain

- **MAWI sebagai uji eksternal (PL-13):** karena MAWI dipakai sebagai latar di sini, uji alarm palsu PL-13 **harus memakai trace MAWI dari hari yang berbeda** dari trace di `raw/mawi/`. Daftar trace di kedua tempat harus dicatat dan tidak boleh beririsan.
- **D32 dan sesi B tidak berubah.** Data sintetis tidak masuk ke model final.

## 6. Yang masih terbuka

- **K6:** persetujuan dosen bahwa rekonstruksi CIC-DDoS2019 masuk ruang lingkup, sebagai eksperimen pelengkap, bukan data latih utama.
- **Trace MAWI:** hari dan jumlah trace yang dipakai di sini, terpisah dari trace PL-13.
- **Penyaringan MAWILab:** buang jendela benign yang ditandai `anomalous` oleh MAWILab sebelum menjadi negatif. Belum diimplementasikan; butuh file label MAWILab per trace.
- **Cek kualitas label CIC-DDoS2019:** pastikan flow berlabel serangan memang dari IP penyerang testbed CIC, dan cek di laporan bahwa setiap blok memang satu serangan.
