# Ringkasan thesis-scope (DT1–DT19)

Uji akhir dijalankan sekali (2026-12-13) dengan `scripts/run_thesis_final.py --final` berdasarkan `models/thesis_declaration.json`. Run pertama gagal saat memuat MAWI hari 20230610 (kolom object pada `np.isinf`), sebelum ada prediksi pada data uji. Loader diperbaiki lalu dijalankan ulang. Angka di sini diambil dari `final/metrics.csv` dan `final/breakdown.csv`.

## Data latih (trainval)
CIC rekonstruksi: 1.144 window (572 carpet). PNETLab S1+A: 1.305 window (269 carpet), dikurangi 20% blok benign yang dipakai sebagai latar uji CIC.

## Hasil uji (ambang 0,5)

| Varian | Model | Uji | Recall | Precision | FPR | PR-AUC |
|---|---|---|---|---|---|---|
| full | RF (utama) | CIC (296, 148 carpet) | 0,966 | 0,993 | 0,007 | 0,997 |
| full | RF | PNETLab B+C (836, 109 carpet) | 1,000 | 0,932 | 0,011 | 0,994 |
| full | RF | MAWI 7 hari (2.176 window) | – | – | 0,301 | – |
| full | XGB | CIC | 0,953 | 0,979 | 0,020 | 0,996 |
| full | XGB | PNETLab B+C | 1,000 | 0,965 | 0,006 | 0,999 |
| full | XGB | MAWI | – | – | 0,314 | – |
| matched | RF | CIC / B+C / MAWI | 0,926 / 1,000 / – | 0,932 / 0,916 / – | 0,068 / 0,014 / 0,317 | 0,984 / 0,997 / – |

Ambang FPR ≤ 1% dari OOF (RF full 0,527): MAWI FPR turun ke 0,250. Recall CIC dan B+C tidak berubah.

## Rincian (RF, full)
- **CIC per N:** 4 → 16/18, 8 → 23/26, 12 sampai 128 → semua terdeteksi. Recall uniform 72/74, skewed 71/74.
- **CIC per vektor:** DNS 21/24, NTP 74/76, LDAP, SSDP, UDP, Syn semua terdeteksi. Ada 1 alarm palsu, yaitu 1 dari 37 window benign sulit. Focused 0/74.
- **PNETLab:** carpet 109/109, benign 0/620, benign sulit 0/56. Focused 8/51, dan semuanya dari B-F06 (8 dari 12 window; run yang sama juga menimbulkan alarm palsu pada D32).
- **MAWI:** 116 dari 376 /24 punya alarm. Tingkat alarm per hari 18–36%, lebih rendah dari D36 (48%), tapi masih tinggi.
- **Feature importance:** permutasi RF teratas adalah `dst_entropy`, `dst_entropy_norm`, `concentration_ratio`. Gain XGB teratas adalah `dst_entropy`, `mean_pkts_per_dst`.
- **Waktu inferensi:** RF 0,2–0,5 ms per window, XGB < 0,06 ms.

## Catatan untuk tesis
- B+C sudah pernah dibuka untuk D32 (DT5). Hasil itu tidak dipakai untuk memilih apa pun di branch ini.
- MAWI tetap menunjukkan pergeseran domain. Penambahan CIC mengurangi alarm palsu, tapi tidak menyelesaikannya.
- Rekonstruksi CIC: N besar tidak selalu tercapai pada menit dengan sedikit flow (NTP). Fitur flow-level CIC berasal dari serangan single-target.
