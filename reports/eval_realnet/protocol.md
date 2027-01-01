# Protokol evaluasi tambahan RN-D39

**Tanggal:** 23 Desember 2026

Bekukan sebelum menghitung hasil tambahan. Gunakan bundle RF 0,5833 dan XGB 0,7097, urutan 22 fitur deklarasi, spread 60 detik serta baseline lama. Tidak ada fitting, pemilihan ulang ambang, perubahan sensor, atau penulisan ke sumber. Eksperimen ini post-hoc.

## E01–E10: MAWI

Baca ulang empat hari yang sudah dibuka D39 hanya dengan izin eksplisit, gunakan builder dan filter D39. Batalkan analisis bila manifest penempatan, 1.975 identitas dan skor RF (toleransi absolut 1e-8), alarm RF atau matriks kedua model berbeda. Tidak ada referensi skor per baris XGB.

Hitung matriks, accuracy, precision, recall, F1, ROC-AUC, AP, kurva, importance bawaan (RF penurunan impurity, XGB gain ternormalisasi), dan alarm per kelas. Bandingkan AP train, CV lama, validasi, test secara deskriptif. Ukur hanya predict_proba untuk satu batch test setelah pemanasan, median dan p95 dari 30 pengulangan. Laporkan kesalahan per baris dan hari; alarm background bukan FP terkonfirmasi.

CI persentil 95% eksploratif: 5.000 bootstrap hari utuh dengan pengembalian, seed 39. Hanya empat hari dan run lintas hari berulang. Tambahkan sensitivitas recall dengan klaster run sumber. Event adalah satu penempatan dengan sedikitnya satu alarm di window yang lolos. Laporkan cakupan terhadap 7 window per penempatan dan pisahkan focused.

## R01–R06: CIC pada D36 DEV

Gunakan 37 pasangan vektor-menit test rekonstruksi thesis, bukan fitur atau latar thesis. Pasangkan terurut secara siklik dengan tiga hari DEV dan subnet aktif terurut tanpa penanda anomali, menit ke-6 dari awal trace, status ok. Ambil history subnet asli sebelum menit itu. Gunakan seluruh potongan flow serangan CIC yang masuk menit sumber setelah spread. Pertahankan volume dan sumber, petakan ulang tujuan per flow dengan seed 39. Bandingkan background tanpa injeksi, satu focused dan empat varian carpet sesuai desain test (dua jumlah target, uniform dan Zipf eksponen 1). Jangan gandakan focused identik. Catat jumlah tujuan aktual. Tidak ada trafik yang dikirim.

Laporkan alarm per kelas, vektor, target dan distribusi. Unit sumber berulang, bukan 148 sampel independen. Ini uji satu menit volume asli tanpa kalibrasi intensitas, bukan event tujuh menit. Kontras dengan D39 hanya deskriptif. DEV pernah dianalisis, CIC pernah dipakai di jalur thesis, dan carpet adalah rekonstruksi. Jangan gabungkan dengan deployment atau klaim generalisasi ke carpet alami.
