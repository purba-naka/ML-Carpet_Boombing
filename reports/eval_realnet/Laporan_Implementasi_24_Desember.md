# Audit implementasi Suricata IDS dan Random Forest RN-D39

**Tanggal analisis:** 27 Desember 2026, dikoreksi 29 Desember 2026 · **Waktu:** UTC

**Sumber:** folder lokal `implementasi24desember/` (arsip mentah tidak diterbitkan)

**Tujuan:** menilai bukti operasi sensor, kecocokan alarm dengan catatan eksperimen, waktu respons, dan kesetaraan Suricata dengan CICFlowMeter.

## 1. Ringkasan audit

**Integrasi berhasil menghasilkan satu alarm yang sesuai waktu dan subnet eksperimen LIVE05. Kesetaraan collector belum tercapai dan kinerja klasifikasi deployment belum dapat diestimasi secara andal.** Ini tiga kesimpulan berbeda.

| Pertanyaan | Jawaban berdasarkan bukti |
|---|---|
| Apakah adapter memproses trafik dan mencatat alarm? | Ya. Ada 11 skor unik dan satu alarm yang konsisten dengan aturan RF. |
| Apakah alarm sesuai catatan serangan? | Ya, jendelanya beririsan 23 detik dengan LIVE05 pada subnet yang sama. Alarm dicatat 174,62 detik setelah awal run berdasarkan jam log. |
| Apakah seluruh sesi terukur? | Tidak. Dari 19 jendela yang beririsan dengan lima run, hanya 10 memiliki skor dan hanya satu memiliki baseline siap. |
| Apakah Suricata dan CICFlowMeter setara? | Tidak pada sampel ini. Semua flow EVE muncul dua kali. Setelah duplikasi dikeluarkan untuk diagnosis, paket, byte, dan skor masih berbeda. |
| Apakah layanan aktif terus-menerus? | Tidak terbukti. Pada snapshot 24 Desember Suricata aktif, tetapi `carpet-eve` tidak aktif dan tidak diaktifkan otomatis. |
| Apakah hasil offline D39 berubah? | Tidak. Temuan ini membatasi penerapan hasil offline pada sensor, bukan mengubah eksperimen D39. |

## 2. Bukti dan pemisahan sesi

Kesepuluh berkas hasil ekstraksi di `handoff_carpet/handoff_carpet/` identik byte demi byte dengan isi `handoff_carpet.tar.gz`. Ini memverifikasi konsistensi salinan, bukan keaslian sumber. Analisis tidak mengubah data, model, konfigurasi VM, atau adapter. Semua waktu di bawah memakai UTC; untuk WIB tambahkan tujuh jam dan sesuaikan tanggal.

| Sesi | Artefak | Cakupan |
|---|---|---|
| 22–23 Desember | `attack_log.csv`, `scores.jsonl`, `alerts.jsonl`, jurnal dan counter | Run live, keputusan RF, waktu pencatatan, kondisi proses |
| 24 Desember | `lab.pcap`, `eve.json`, `flows.csv`, `uji7_summary.json` | Uji perbandingan collector secara offline, bukan rekaman LIVE05 |
| Dokumentasi | Panduan implementasi, screenshot, `hasil_alarm_dkk.txt`, `sistem_versi.txt` | Topologi, konfigurasi yang dilaporkan, snapshot layanan dan sumber daya |

Screenshot menunjukkan R1, Fortinet, `sw-lab`, beberapa server/klien dan banyak VPC. Gambar mendukung keberadaan topologi lab, tetapi tidak membuktikan jalur mirror, jumlah host yang menerima paket, atau tidak adanya packet drop. Panduan menyebut VM Ubuntu di ESXi dan antarmuka pemantauan `ens192`. Adapter bekerja sebagai pembaca EVE eksternal; alarm RF bukan alert signature bawaan Suricata dan bukan tindakan pemblokiran.

## 3. Rekonsiliasi pengujian live 22 Desember

`attack_log.csv` memuat 33 baris eksperimen. Hanya lima run LIVE pada 22 Desember yang relevan. Dua run bernama LIVE03 dibedakan menggunakan `start_ts`. Semua berlabel carpet, satu sumber, UDP, subnet `198.51.100.0/24`, dengan 32 tujuan rancangan. Tidak ada run focused atau kontrol benign berlabel khusus dalam sesi ini.

Pencocokan menggunakan subnet yang sama dan irisan waktu positif antara `[start_ts, end_ts)` dan `[w, w+60)`. Satu detik irisan sudah dihitung untuk audit cakupan, bukan sebagai dasar klasifikasi final. Waktu `scored_at` dipakai untuk mengukur keterlambatan, bukan menentukan label jendela.

| Run | Awal–akhir UTC | Jendela beririsan | Ada skor | History siap | Skor maksimum | Alarm |
|---|---|---:|---:|---:|---:|---:|
| LIVE01 | 16:53:35–16:58:35 | 6 | 0 | 0 | — | 0 |
| LIVE02 | 17:11:39–17:12:40 | 2 | 2 | 0 | 0,4914 | 0 |
| LIVE03 pertama | 17:24:50–17:26:50 | 3 | 3 | 0 | 0,5544 | 0 |
| LIVE03 kedua | 17:41:15–17:44:15 | 4 | 4 | 0 | 0,5493 | 0 |
| LIVE05 | 18:01:37–18:04:37 | 4 | 1 | 1 | 0,7918 | 1 |
| **Total** | | **19** | **10** | **1** | | **1** |

Cakupan skor adalah 10/19 (52,63%). Hanya 1/19 (5,26%) jendela yang beririsan memenuhi syarat history. Dari 11 skor yang tersedia, satu lagi berada di luar kelima run, pukul 17:54, dengan 14 paket, skor 0,3967 dan tanpa alarm. Jendela di luar jadwal bukan otomatis kontrol benign terverifikasi.

**Jangan menyebut 1/5 sebagai recall model atau 1/1 sebagai akurasi 100%.** Secara operasional hanya satu dari lima run memiliki alarm tercatat. Empat lainnya tetap harus dilaporkan, tetapi ketiadaan skor, belum siapnya baseline, dan keputusan negatif model merupakan kondisi berbeda. Jika hanya menghitung sembilan jendela yang seluruh 60 detiknya berada di dalam run, tidak satu pun memiliki skor dengan history siap. Empat jendela penuh LIVE01 dan dua jendela penuh LIVE05 tidak mempunyai skor, sedangkan tiga jendela penuh dari kedua LIVE03 belum memiliki history.

### Bukti alarm LIVE05

| Parameter | Nilai log |
|---|---|
| Jendela | 18:01:00–18:02:00 |
| Serangan mulai | 18:01:37 |
| Waktu pencatatan skor | 18:04:31,615522 |
| Serangan selesai | 18:04:37 |
| Skor / ambang | 0,791803 / 0,5833 |
| History / alarm | Aktif / 1 |
| Tujuan / sumber unik | 7 / 1 |
| Flow / paket (kemungkinan terhitung ganda, lihat 5.2) | 19.924 / 20.314 |
| Entropi tujuan ternormalisasi / proporsi UDP | 0,9999997 / 1,0 |

Semua 11 `event_id` unik. Semua keputusan cocok dengan `has_history AND proba >= 0.5833`. Entri alarm sama dengan baris skor positif kecuali tambahan `event_type=carpet_alert`, sesuai `scripts/suricata_monitor.py:13–24`. Ini memverifikasi konsistensi keluaran, bukan reproduksi independen skor LIVE05 dari flow mentah. Data EVE mentah yang diserahkan berasal dari tanggal lain.

Jumlah tujuan aktual pada jendela alarm adalah 7, bukan 32. Penyebab selisih belum terisolasi. Jangan menyimpulkan bahwa seluruh 32 tujuan tercapai atau bahwa hanya tujuh host aktif selama keseluruhan run. Jumlah sumber yang teramati juga hanya satu. Bukti ini menunjukkan pola penyebaran tujuan pada simulasi, bukan validasi serangan terdistribusi dari banyak sumber.

### Waktu respons

| Titik acuan untuk alarm LIVE05 | Selisih hingga `scored_at` |
|---|---:|
| Awal jendela | 211,62 detik |
| Awal serangan menurut `attack_log.csv` | 174,62 detik |
| Akhir jendela | 151,62 detik |
| Sisa waktu hingga run berakhir | 5,38 detik |

Dari seluruh 11 skor, waktu sejak akhir jendela hingga pencatatan berkisar 151,62–1.007,42 detik dengan median 875,64 detik (14 menit 35,64 detik). Ini distribusi keterlambatan pencatatan skor, bukan median latensi alarm. Hanya ada satu alarm. Perbandingan lintas mesin mengasumsikan jam generator dan sensor sinkron; bukti offset NTP tidak tersedia. `scored_at` adalah waktu aplikasi menyiapkan keluaran, bukan waktu operator menerima notifikasi.

## 4. Mengapa banyak jendela tidak menghasilkan alarm?

### 4.1 Aliran data dan pelepasan jendela

Jurnal menunjukkan layanan dimulai 22 Desember pukul 16:44:54 dan pembacaan dari akhir berkas pada 16:44:57. Pada 16:59:55, setelah LIVE01 berakhir, `accepted` masih nol. Kenaikan pertama terlihat pukul 17:13:15. Data tidak cukup untuk menentukan apakah penyebab LIVE01 berada di generator, mirror, filter, atau collector.

Pada `scripts/suricata_monitor.py:50–60`, mode live memanggil pelepasan jendela hanya ketika ada flow yang lolos. `src/carpet/live.py:224–267` menggunakan waktu akhir flow terbaru sebagai penanda kemajuan waktu. Jendela 60 detik baru dapat keluar setelah penanda mencapai akhir jendela ditambah 120 detik. Ketika trafik relevan berhenti, berlalunya waktu di jam VM saja tidak memajukan penanda.

Hal ini konsisten dengan dua skor LIVE02 yang baru tertulis pukul 17:25:22 dan tiga skor LIVE03 pertama yang keluar bersamaan pukul 17:41:47. Kenaikan terakhir `accepted` tercatat 18:05:18. Tiga jendela terakhir LIVE05 tidak ditemukan di `scores.jsonl`. Jendela yang tertahan adalah penjelasan yang masuk akal, tetapi tidak dapat dipastikan tanpa EVE live dan status buffer asli.

### 4.2 Baseline dan keputusan model

`src/carpet/live.py:189–215` memulai segmen baru bila jarak antarjendela trafik **lebih dari** 600 detik. History tersedia setelah lima interval; interval yang tidak memiliki trafik di dalam segmen diisi nol. Jeda 17:44 ke 17:54 tepat 600 detik, sehingga tidak melebihi batas reset.

Pada LIVE05, `n_unique_dst_ratio=7` untuk 7 tujuan dan `total_pkts_ratio=20314` untuk 20.314 paket. Dengan rumus `X/(B+1)`, kedua nilai menyiratkan baseline nol. Jadi `has_history=true` tidak menjamin bahwa sensor telah mengamati lima menit trafik normal aktif. Klaim bahwa baseline saja menyebabkan skor naik tidak dapat dibuktikan karena kondisi trafik juga berubah. Kesembilan skor tanpa history semuanya sudah di bawah ambang.

### 4.3 Counter akhir

| Counter pada 23 Desember 10:21:54 | Nilai |
|---|---:|
| `accepted` | 413.506 |
| `outside` | 7.636 |
| `other` | 7.923 |
| `ipv6` | 106 |
| `over_timeout` | 16 |
| `invalid` / `late` | 0 / 0 |

`late=0` berarti adapter tidak menghitung flow terlambat menurut aturan tersebut. Ini bukan bukti nol packet drop di NIC, mirror, kernel, atau Suricata. Jumlah flow pada jendela yang ditulis juga tidak dapat langsung dikurangkan dari counter masukan untuk menghitung kehilangan paket.

## 5. Uji kesetaraan collector 24 Desember

### 5.1 Hasil reproduksi

Pembacaan langsung `lab.pcap` menemukan 108.309 frame dalam 257,21 detik mulai 07:25:04,872 UTC. Angka frame cocok dengan `stats.decoder.pkts`. Untuk subnet uji, terdapat 53.022 paket IPv4 menuju tujuh tujuan: 52.139 UDP, 875 ICMP tipe 3, dan 8 ICMP tipe 8. Ini jumlah paket pada PCAP, bukan jumlah flow ataupun paket arah maju menurut collector.

Analisis menjalankan kembali pembacaan CSV, decoding EVE, agregasi, baseline, dan scoring RF lokal di memori. Hasil perbandingan cocok dengan `uji7_summary.json`: **3 jendela cocok berdasarkan subnet dan waktu, tidak ada jendela eksklusif, tetapi `passed=false`.** Sebelas dari 22 fitur setidaknya sekali berbeda, dan skor berbeda pada ketiga jendela. Pembanding asli memakai toleransi absolut `1e-9` tanpa toleransi relatif (`src/carpet/eve.py:105–120`).

### 5.2 Duplikasi EVE terkonfirmasi

`eve.json` memuat 104.288 baris flow dan satu baris statistik. Terdapat 52.144 baris flow unik, masing-masing muncul tepat dua kali. Angka unik cocok dengan `stats.flow.total=52144`. Pada subnet uji terdapat 103.938 baris, tetapi hanya 51.969 baris unik dan 51.969 `flow_id` unik. Pemeriksaan menggunakan kesamaan seluruh baris, bukan `flow_id` saja.

Pada PCAP, 53.022 frame menuju subnet uji berbeda secara byte. Temuan ini lebih konsisten dengan duplikasi pada keluaran atau pengolahan EVE daripada penggandaan seluruh paket pada input. Panduan menyarankan penambahan `- flow:`. Periksa apakah konfigurasi efektif mendaftarkan tipe tersebut dua kali atau ada dua keluaran ke file yang sama. **Penyebab terverifikasi 29 Desember:** konfigurasi bawaan Suricata 7.0.3 di Ubuntu 24.04 sudah memuat `- flow`, sedangkan langkah 5 panduan menambahkan `- flow:` lagi. Replay `lab.pcap` dengan konfigurasi bawaan menghasilkan 52.144 baris flow. Dengan tambahan langkah 5 hasilnya 104.288 baris, sama dengan berkas yang diserahkan.

**Log live 22 Desember sangat mungkin juga terduplikasi.** Seluruh nilai `n_flows` dan `total_pkts` pada 11 skor live genap. Setengah jumlah paketnya juga cocok dengan laju serangan: pada menit penuh 17:25 tercatat 52.810 paket, setengahnya 26.405, sedangkan 2.000 paket/detik ke 7 dari 32 tujuan menghasilkan sekitar 26.250. EVE live tidak tersedia, jadi ini kesimpulan tidak langsung.

Dampaknya pada alarm LIVE05 diperiksa lewat rekonstruksi flow dari nilai log. Dengan salinan ganda, skor yang diperoleh sama dengan log (0,791803). Tanpa salinan, perkiraannya 9.962 flow, 10.157 paket, dan skor 0,7843, tetap di atas ambang 0,5833.

### 5.3 Pengaruh duplikasi dan definisi collector

Untuk diagnosis, analisis mempertahankan satu salinan per baris EVE identik di memori. Data asli, aturan uji, dan model tidak berubah. Ini bukan usulan menghapus semua `flow_id` berulang di produksi.

| Besaran subnet uji | CICFlowMeter | EVE asli | EVE satu salinan |
|---|---:|---:|---:|
| Flow | 51.969 | 103.938 | 51.969 |
| Paket arah maju | 51.976 | 105.702 | 52.851 |
| Byte arah maju | 3.325.952 | 11.253.284 | 5.626.642 |
| Skor RF 07:25 | 0,536125 | 0,561661 | 0,542391 |
| Skor RF 07:26 | 0,548877 | 0,554382 | 0,556797 |
| Skor RF 07:27 | 0,528983 | 0,554297 | 0,533625 |

Setelah duplikasi dikeluarkan, jumlah flow cocok pada setiap jendela. Namun, EVE masih menghitung 875 paket tambahan (+1,68%) dan 2.300.690 byte tambahan (+69,17%). Sepuluh fitur dan ketiga skor masih berbeda. Efek duplikasi pada skor tidak selalu searah.

- `flows.csv` memiliki 51.968 flow UDP masing-masing satu paket dan 64 byte arah maju, serta satu flow protokol 0 berisi delapan paket dan nol byte.
- EVE unik memiliki 51.093 flow UDP dengan satu paket dan 106 byte, 875 flow UDP dengan dua paket dan 240 byte, serta satu flow ICMP dengan delapan paket dan 784 byte.
- Ukuran 106 byte sesuai frame UDP yang terekam, sedangkan CSV mencatat 64 byte. Selisih 42 byte konsisten dengan header Ethernet, IPv4, dan UDP pada sampel ini. Sebanyak 875 paket tambahan juga cocok per menit dengan jumlah ICMP tipe 3 di PCAP (315, 420, 140). Ini mendukung dugaan perbedaan atribusi ICMP ke flow UDP, bukan bukti pemetaan setiap paket. Jangan menerapkan koreksi byte konstan ke semua protokol.

Seluruh tiga jendela mempunyai `has_history=false`, semua skor di bawah ambang dan tidak ada alarm. Delapan fitur baseline per jendela kosong pada kedua collector. Pembanding memperlakukan dua nilai kosong sebagai cocok. **Kesamaan alarm nol dan fitur kosong tidak memvalidasi kesetaraan saat baseline aktif.** Untuk menilai dampak keputusan perlu sampel dengan history siap, termasuk kasus positif dan negatif.

## 6. Status VM dan operasional

| Komponen | Temuan |
|---|---|
| OS dan CPU | Ubuntu 24.04.5 LTS, kernel 6.8.0-155-generic, 4 CPU virtual, Intel Xeon Silver 4210 |
| Suricata dan Docker | Suricata 7.0.3, Docker 29.1.3, image `carpet-scorer:rn-d39` ID pendek `78d5aca52e08` |
| Memori VM | 3,8 GiB total, 1,0 GiB terpakai saat snapshot |
| Disk root | 24 GB, 96% terpakai, sekitar 1,1 GB tersisa |
| Layanan 24 Desember | Suricata aktif sejak 04:21:27 UTC. `carpet-eve.service` berstatus `inactive (dead)` dan `disabled` saat diperiksa. |
| Sumber daya Suricata | Memori 602,2 M, puncak 602,7 M, CPU kumulatif 2 menit 10,685 detik menurut snapshot |

`hasil_alarm_dkk.txt` mencatat dua perintah status yang digabung memakai `+`, sehingga systemd juga mencari unit yang tidak ada. Status masing-masing layanan tetap terlihat. Membaca alarm lama dari file tidak membuktikan layanan sedang berjalan. Belum diketahui apakah adapter dihentikan sengaja. Disk 96% merupakan risiko pencatatan, bukan bukti penyebab hilangnya jendela. Tidak tersedia deret waktu CPU/RAM adapter maupun statistik packet drop saat pengujian live.

## 7. Tindak lanjut yang diprioritaskan

| Prioritas | Tindakan | Bukti kelulusan |
|---|---|---|
| P0 | Amankan arsip, sediakan ruang disk dan rotasi log. Periksa kedua layanan, mirror dan pertambahan counter sebelum sesi. | Status bertimestamp sebelum, selama, dan sesudah sesi. Skor baru berasal dari sesi yang sama. |
| P0 | Audit konfigurasi EVE efektif, tujuan file dan proses penulis. Ulangi pembacaan PCAP yang sama ke direktori baru. | Tidak ada penggandaan sistematis. Jelaskan hubungan antara statistik Suricata, event unik, dan baris input. |
| P0 | Simpan EVE live, PCAP dan log generator untuk rentang yang sama, termasuk pemanasan dan periode setelah run. Sinkronkan jam, catat offset, gunakan ID run unik. | Setiap alarm dan jendela yang hilang dapat ditelusuri ke input dan waktu yang sama. |
| P1 | Sediakan trafik latar terverifikasi minimal lima interval lengkap dan periksa history sebelum run. Uji jeda trafik serta penutupan sesi. | Seluruh jendela yang diharapkan memiliki skor atau alasan eksplisit. Catat kapan penanda waktu melewati akhir jendela ditambah 120 detik. |
| P1 | Bandingkan kembali definisi paket, byte, arah dan ICMP dengan baseline aktif. Bedakan uji kesamaan numerik ketat dari uji dampak terhadap keputusan. | Laporkan selisih 22 fitur, skor, dan keputusan per jendela. Tetapkan kriteria penerimaan sebelum melihat hasil baru. |
| P1 | Pisahkan run kontrol benign, focused dan carpet; ulangi setiap kondisi. Catat jumlah tujuan aktual, bukan hanya rancangan. | Tersedia denominator per kelas, cakupan history, confusion matrix, alarm per jam serta deteksi per run. |
| P2 | Rekam statistik NIC, kernel, Suricata, CPU/RAM adapter dan penggunaan disk sepanjang sesi. | Laporkan perubahan counter dan distribusi latensi beserta jumlah sampel. |

Jangan menurunkan ambang, mengubah fitur atau melatih ulang RN-D39 untuk menutupi masalah collector. Jika kesetaraan numerik tidak dapat dicapai karena definisi berbeda, perlakukan Suricata sebagai jalur pengukuran berbeda yang perlu divalidasi secara empiris.

## 8. Rumusan yang dapat dipakai untuk Bab IV

> Pengujian fungsional menunjukkan bahwa adapter Suricata EVE dapat menghasilkan skor Random Forest RN-D39 dan mencatat alarm pada subnet yang sesuai dengan skenario LIVE05. Alarm dicatat sekitar 174,62 detik setelah awal skenario berdasarkan waktu kedua log. Dari 19 jendela yang beririsan dengan lima run, 10 memiliki skor dan hanya satu memenuhi syarat riwayat. Pengujian terpisah pada PCAP tanggal 24 Desember menemukan duplikasi event EVE akibat konfigurasi pencatatan flow ganda serta perbedaan perhitungan paket dan byte antara Suricata dan CICFlowMeter. Dengan demikian, hasil ini mendukung kelayakan integrasi fungsional, tetapi belum membuktikan kesetaraan collector, akurasi deployment, atau jaminan waktu deteksi.


## 9. Uji fungsional R3 pada VM, 1 Januari 2027

**Sumber dan status bukti.** Bagian ini merangkum laporan tim testbed `Laporan_Stress_Test_RN-D39_01Jan2027.md`, bagian 2–3 dan 6. Sesi Januari terpisah dari audit Desember. Tim melaporkan hasil dari `scores.jsonl` dan GUI. Log mentah Januari belum tersedia untuk pemeriksaan silang. Waktu dalam tabel ini memakai **WIB (UTC+7)** dan menunjukkan jendela yang dinilai, bukan waktu alarm.

Tim menjalankan tujuh skenario berurutan melalui jalur mirror → Suricata → adapter R3 → Random Forest → GUI. Ambang tetap 0,5833. Tim memilih jendela yang dianggap tidak bercampur dengan skenario lain. Misalnya, jendela 15:01 tidak dipakai karena memuat transisi BC4 ke BF1. Akibatnya, tabel tidak mewakili seluruh menit selama pengujian.

| ID | Kondisi | Jendela WIB | Tujuan teramati | Skor RF | Alarm dilaporkan |
|---|---|---|---:|---:|---|
| BC1 | Tersebar, UDP | 14:53–14:54 | 32 | 0,787 | Ya |
| BC2 | Tersebar, UDP | 14:56 | 16 | 0,735 | Ya |
| BC3 | Tersebar, TCP-SYN | 14:57–14:58 | 24 | 0,540–0,544 | Tidak |
| BC4 | Tersebar, UDP | 14:59–15:00 | 48 | 0,945–0,947 | Ya |
| BF1 | Terpusat, UDP | 15:02 | 1 | 0,041 | Tidak |
| BF2 | Terpusat, TCP-SYN | 15:03 | 2 | 0,118 | Tidak |
| BC5 | Tersebar, UDP multisumber | 15:05–15:07 | 30 | 0,626–0,725 | Ya |

**Interpretasi.** Pada BC5, tim mengamati 90 alamat sumber dan 30 tujuan dari rancangan 100 sumber dan 32 tujuan. Alarm pada BC5 menunjukkan bahwa deteksi berhasil dalam contoh multisumber ini, bukan bahwa jumlah sumber tidak memengaruhi model. Pada BF1, volume yang lebih besar daripada BC4 tidak memicu alarm. Hasil ini konsisten dengan peran sebaran tujuan, tetapi pengujian tidak mengisolasi pengaruh tiap fitur.

**Batas pengukuran.** Satu-satunya skenario tersebar yang terlewat adalah BC3. Skor tertingginya 0,544, atau 0,0393 di bawah ambang. Satu kasus belum cukup untuk menetapkan penyebab kegagalan atau menilai seluruh trafik TCP-SYN. Tim memperkirakan tampilan skor tertinggal 2–3 menit. Angka tersebut bukan latensi deteksi terukur. Untuk menghitungnya, cocokkan awal setiap skenario pada `attack_log.csv` dengan alarm pertama yang sesuai pada `alerts.jsonl`, lalu periksa kesiapan riwayat dan jendela transisi pada `scores.jsonl` dalam zona waktu yang sama.

### Rumusan untuk Bab IV

> Pada uji fungsional VM tanggal 1 Januari 2027, tim melaporkan bahwa prototipe mendeteksi empat dari lima skenario carpet bombing. Keempat skenario UDP memicu alarm, termasuk satu skenario multisumber. Skenario TCP-SYN dengan 24 tujuan teramati tidak memicu alarm. Kedua skenario serangan terpusat tidak memicu alarm carpet bombing, sesuai tujuan klasifikasi. Dengan demikian, enam dari tujuh skenario memberikan hasil sesuai harapan pada jendela yang dipilih. Hasil ini mendukung kelayakan integrasi fungsional. Karena pengujian tidak mencakup sesi khusus trafik normal dan log mentah belum diverifikasi, hasil tersebut tidak digunakan untuk memperkirakan tingkat alarm latar atau akurasi operasional.
