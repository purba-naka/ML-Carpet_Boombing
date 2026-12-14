# Diagnostik overfitting thesis-scope (varian `full`)

Skrip `scripts/run_thesis_overfit.py`, hanya diagnostik. Model, parameter, dan ambang final tidak diubah. Data uji tidak dipakai untuk memilih apa pun.

## Kesimpulan
Di dalam distribusi data latih tidak ada tanda overfitting klasik. Skor uji CIC dan B+C setara atau lebih tinggi dari skor CV. Learning curve, kurva kompleksitas, uji permutasi, kalibrasi, dan stabilitas fitur konsisten dengan model yang belajar pola sebaran tujuan.

Batasnya ada pada generalisasi antar domain. Skor turun bila satu vektor atau satu capture tidak pernah dilatih. Model juga masih memberi alarm pada 30% window MAWI.

## Bukti
| Uji | Hasil | Arti |
|---|---|---|
| Selisih latih–CV–uji (RF) | PR-AUC latih 1,000, CV 0,994, uji CIC 0,997, uji B+C 0,994. Log-loss 0,013 / 0,084 / 0,089 / 0,041 | Skor latih sempurna wajar untuk RF. Yang penting, uji tidak lebih rendah dari CV |
| Learning curve | CV PR-AUC RF naik dari 0,980 (20% grup) ke 0,997 (100%). Log-loss CV turun dari 0,171 ke 0,084 | Model masih bertambah baik dengan data. Tidak ada tanda menghafal |
| Kompleksitas | RF `max_depth` 2→tanpa batas: log-loss CV turun dari 0,240 lalu datar di 0,084 sejak depth 12. XGB `n_estimators` 10→800: datar di 0,066 sejak 100 | Tidak ada kurva U |
| Permutasi label (30×) | CV PR-AUC asli 0,994. Label acak rata-rata 0,456 (maks 0,494), base rate 0,343. p = 0,032 | p terkecil yang mungkin dengan 30 ulangan. PR-AUC latih tetap 1,0 saat label diacak: model mampu menghafal, tapi CV grouped menangkapnya |
| Skema split | Grouped 0,994. Acak per window (cara PDF) 0,999, recall 0,993. Leave-one-vector/capture-out 0,979, recall 0,849 | Split acak terlalu optimis. Vektor atau capture baru menurunkan recall |
| Validasi adversarial | CIC latih vs uji CIC AUC 0,654. PNETLab latih vs B+C AUC 0,930, didominasi `Flow IAT Min` | Uji CIC mirip latih. B+C bergeser dalam fitur flow-level, tapi recall tetap 1,000 |
| Kalibrasi | ECE RF CV 0,029, uji CIC 0,041, B+C 0,025. Rata-rata proba di MAWI 0,327 | Kalibrasi baik di dalam domain. MAWI tidak |
| Stabilitas importance | Spearman antar fold min 0,946. Top-5 yang selalu muncul: `dst_entropy`, `dst_entropy_norm`, `concentration_ratio`, `n_unique_dst` | Model memakai fitur yang sama di setiap fold |
| Bootstrap per grup (95%) | Recall uji CIC 0,917–1,000 (hanya 6 grup). B+C 1,000–1,000 (43 grup). FPR B+C 0–0,040 | Interval uji CIC lebar karena tiap vektor hanya satu grup uji |
| Per irisan, CV vs uji | N=4: 0,930 vs 0,889. N=8: 0,974 vs 0,885. DNS carpet 0,970 vs 0,875. Focused PNETLab: alarm 0,027 vs 0,157 (semuanya dari B-F06) | Penurunan ada pada irisan yang sulit (N kecil, satu run focused) |

## Catatan untuk tesis
- Skor latih 1,0 dengan label acak menunjukkan kapasitas model untuk menghafal. Validitas skor bergantung pada split grouped.
- Recall uji CIC dihitung dari 6 grup (satu per vektor). Intervalnya dilaporkan, jangan hanya angka titik.
- MAWI dan leave-one-capture-out adalah keterbatasan utama, akibat pergeseran domain.
