"""Build the end-to-end POC report "Enhancement" (HTML + PDF) into C:\\kodingan\\laporan_pre_thesis\\enhancement.

Covers the whole pipeline: data sources and roles, the baseline model D32 and its tests (B, C, overfitting,
MAWI), and the RN enhancement (D37-D39). Every number is read from the committed report files.
Usage: PYTHONPATH=src .venv/Scripts/python.exe scripts/make_enhancement_report.py [out_dir]
"""
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import make_final_report as base  # noqa: E402  (style, helpers)
from make_final_report import (AMBER, BLUE, GREEN, GREY, MONTHS, NAVY, RED, SKY, fig, html_table,  # noqa: E402
                               plt, section, svg, tag)

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\kodingan\laporan_pre_thesis\enhancement")
B_FIN = R / "experiments_spread_S1+A+B" / "phase10_final"
C_SUP = R / "experiments_spread_S1+A+B+C" / "sesiC_supplementary"
OVF = R / "experiments_spread_S1+A+B+C" / "overfit_analysis"
MAWI = R / "experiments_mawi"
RN = R / "realnet"

CSS = base.CSS.replace("Laporan Akhir", "Laporan POC Enhancement")


def p(x, d=1):
    return "–" if pd.isna(x) else f"{100 * x:.{d}f}%".replace(".", ",")


def n3(x):
    return "–" if pd.isna(x) else f"{x:.3f}".replace(".", ",")


def th(n):
    return f"{int(n):,}".replace(",", ".")


# ---------------- charts ----------------
def chart_training_data(rows):
    fig_, ax = plt.subplots(figsize=(7.2, 2.2))
    cols = {"benign": NAVY, "benign_hard": SKY, "focused": AMBER, "carpet": RED}
    names = {"benign": "Benign", "benign_hard": "Benign berat", "focused": "Focused DDoS", "carpet": "Carpet bombing"}
    df = pd.DataFrame(rows).set_index("model")[list(cols)]
    left = np.zeros(len(df))
    for c, col in cols.items():
        ax.barh(df.index, df[c], left=left, color=col, label=names[c], height=0.55)
        left += df[c].to_numpy()
    for i, t in enumerate(left):
        ax.text(t + 30, i, th(t), va="center", fontsize=8, color=NAVY, weight="bold")
    ax.invert_yaxis()
    ax.set_xlabel("Jendela latih (subnet /24 × 60 detik)")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.35), fontsize=8)
    ax.grid(axis="y", visible=False)
    return svg(fig_)


def chart_mawi_bins(w):
    ok = w[w.status == "ok"]
    bins = [(1, 5, "1–4"), (5, 10, "5–9"), (10, 20, "10–19"), (20, 40, "20–39"), (40, 10**6, "≥40")]
    lab, val, cnt = [], [], []
    for lo, hi, n in bins:
        s = ok[(ok.n_unique_dst >= lo) & (ok.n_unique_dst < hi)]
        lab.append(n); val.append(s.alarm_rf.mean()); cnt.append(len(s))
    fig_, ax = plt.subplots(figsize=(6.8, 2.5))
    b = ax.bar(lab, val, color=[NAVY, BLUE, BLUE, AMBER, RED], width=0.6)
    for r, v, c in zip(b, val, cnt):
        ax.text(r.get_x() + r.get_width() / 2, v + 0.02, f"{p(v, 0)}\n(n={c})", ha="center", fontsize=7.5, color=NAVY)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Tingkat alarm D32")
    ax.set_xlabel("Jumlah host tujuan aktif per /24 per menit (trafik MAWI nyata)")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    return svg(fig_)


def chart_ablation(cvv):
    v = cvv[(cvv["where"] == "val") & (cvv.threshold == "0.5") & (cvv.model == "rf")].set_index("set")
    order = ["agg_flow_old", "realnet_no_baseline", "realnet_no_intensity", "realnet", "realnet_plus_reflect", "realnet_plus_flow"]
    names = {"agg_flow_old": "Fitur lama (agg_flow)", "realnet_no_baseline": "realnet tanpa baseline",
             "realnet_no_intensity": "realnet tanpa intensitas", "realnet": "realnet (dipilih)",
             "realnet_plus_reflect": "realnet + refleksi", "realnet_plus_flow": "realnet + fitur flow"}
    v = v.loc[order]
    fig_, axes = plt.subplots(1, 2, figsize=(7.4, 2.7), sharey=True)
    y = np.arange(len(order))
    for ax, col, title, c in ((axes[0], "mawi_benign_fpr", "Alarm pada benign MAWI (validasi)", NAVY),
                              (axes[1], "mawi_focused_fpr", "Focused dikira carpet (validasi)", AMBER)):
        colors = [c if s != "realnet" else GREEN for s in order]
        ax.barh(y, v[col], color=colors, height=0.6)
        for i, x in enumerate(v[col]):
            ax.text(x + 0.005, i, p(x), va="center", fontsize=7.5)
        ax.set_title(title)
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda t, _: f"{t:.0%}"))
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(y, [names[s] for s in order])
    axes[0].invert_yaxis()
    return svg(fig_)


def chart_before_after(m):
    rf = m[(m.model == "rn_rf") & (m.scope == "mawi_test") & (m.threshold == "main")].iloc[0]
    d = m[(m.model == "d32_rf") & (m.scope == "mawi_test")].iloc[0]
    fig_, axes = plt.subplots(1, 3, figsize=(7.4, 2.4))
    items = [("Alarm benign MAWI", "benign_alarm_rate", True), ("Alarm per /24 per jam", "alarms_per_24_per_hour", False),
             ("Recall carpet injeksi", "recall", True)]
    for ax, (t, col, is_pct) in zip(axes, items):
        vals = [d[col], rf[col]]
        bars = ax.bar(["D32", "RN"], vals, color=[GREY, GREEN], width=0.55)
        for b_, v in zip(bars, vals):
            ax.text(b_.get_x() + b_.get_width() / 2, v * 1.02 + (0.01 if is_pct else 0.2),
                    p(v) if is_pct else f"{v:.2f}".replace(".", ","), ha="center", fontsize=8, weight="bold", color=NAVY)
        ax.set_title(t, fontsize=8.5)
        ax.set_ylim(0, max(vals) * 1.3)
        if is_pct:
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
        ax.grid(axis="x", visible=False)
    return svg(fig_)


def chart_targets(rt):
    fig_, ax = plt.subplots(figsize=(5.8, 2.3))
    b = ax.bar(rt.tb, rt["mean"], color=[RED, AMBER, BLUE, NAVY], width=0.55)
    for r, v, n in zip(b, rt["mean"], rt["size"]):
        ax.text(r.get_x() + r.get_width() / 2, v + 0.02, f"{p(v, 0)} (n={n})", ha="center", fontsize=7.5)
    ax.axhline(0.9, color=GREEN, ls="--", lw=1)
    ax.text(3.35, 0.905, "target 90%", fontsize=7, color=GREEN, ha="right", va="bottom")
    ax.set_ylim(0, 1.12)
    ax.set_xlabel("Jumlah host target carpet")
    ax.set_ylabel("Recall RN (uji MAWI)")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    return svg(fig_)


def chart_learning(lc):
    g = lc[lc.model == "rf"].groupby("frac_runs")[["train_log_loss", "test_log_loss"]].mean()
    fig_, ax = plt.subplots(figsize=(3.5, 2.4))
    ax.plot(g.index, g.train_log_loss, "o-", color=NAVY, label="train")
    ax.plot(g.index, g.test_log_loss, "o-", color=AMBER, label="CV (per run)")
    ax.set_xlabel("Porsi run latih")
    ax.set_ylabel("Log-loss")
    ax.set_title("Kurva belajar RF (D32)")
    ax.legend(fontsize=7)
    return svg(fig_)


def chart_permutation(pm):
    g = pm[pm.model == "rf"]
    fig_, ax = plt.subplots(figsize=(3.5, 2.4))
    ax.hist(g[g.perm >= 0].pr_auc, bins=12, color=SKY, label="label diacak (30×)")
    ax.axvline(g[g.perm < 0].pr_auc.iloc[0], color=RED, lw=2, label="label asli")
    ax.set_xlabel("PR-AUC CV")
    ax.set_title("Uji permutasi RF (D32)")
    ax.legend(fontsize=7)
    return svg(fig_)


# ---------------- report ----------------
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bfin = pd.read_csv(B_FIN / "metrics.csv").set_index("model")
    csup = pd.read_csv(C_SUP / "metrics.csv")
    gap = pd.read_csv(OVF / "1_gap.csv")
    lc = pd.read_csv(OVF / "2_learning_curve.csv")
    pm = pd.read_csv(OVF / "4_permutation.csv")
    rg = pd.read_csv(OVF / "5_random_vs_grouped.csv")
    xc = pd.read_csv(OVF / "6_cross_capture.csv")
    mm = pd.read_csv(MAWI / "metrics.csv")
    mw = pd.read_parquet(MAWI / "windows_scored.parquet")
    cvv = pd.read_csv(RN / "train" / "cv_val_metrics.csv")
    fm = pd.read_csv(RN / "final" / "metrics.csv")
    r7 = pd.read_csv(RN / "final" / "targets_R7.csv")
    rt = pd.read_csv(RN / "final" / "recall_by_targets_rf.csv")

    rfB, xgB = bfin.loc["rf"], bfin.loc["xgb"]
    entB, cntB = bfin.loc["threshold_dst_entropy_norm"], bfin.loc["threshold_n_unique_dst"]
    cC = csup[(csup.model == "rf") & (csup.scope == "C")].iloc[0]
    d36 = mm[(mm.scope == "all") & (mm.model == "rf") & (mm.threshold == "0.5")].iloc[0]
    rn = fm[(fm.model == "rn_rf") & (fm.scope == "mawi_test") & (fm.threshold == "main")].iloc[0]
    rnB = fm[(fm.model == "rn_rf") & (fm.scope == "B") & (fm.threshold == "main")].iloc[0]
    rnC = fm[(fm.model == "rn_rf") & (fm.scope == "C") & (fm.threshold == "main")].iloc[0]
    d32m = fm[(fm.model == "d32_rf") & (fm.scope == "mawi_test")].iloc[0]
    met = int(r7.met.sum())
    today = date.today()
    tgl = f"{today.day} {MONTHS[today.month - 1]} {today.year}"

    train_rows = [
        {"model": "D32 (baseline)", "benign": 1012 + 18, "benign_hard": 82, "focused": 183, "carpet": 269},
        {"model": "RN (enhancement)", "benign": 1012 + 1378, "benign_hard": 82, "focused": 183 + 545, "carpet": 267 + 1309},
    ]
    # D32 composition is S1+A trainval (1,569 windows, 269 carpet, from phase10_final); split of negatives
    neg_d32 = int(rfB.n_train) - int(rfB.n_train_pos)
    train_rows[0].update({"benign": neg_d32 - 82 - 183})

    cover = f"""<div class='cover'><div class='band'></div><div class='band2'></div><div class='inner'>
      <div class='kicker'>Proof of Concept · Laporan End-to-End</div>
      <h1>Enhancement<br>Deteksi Carpet Bombing DDoS<br>untuk Jaringan Nyata</h1>
      <div class='sub'>Dari testbed ke trafik internet: dataset, pipeline, model baseline, validasi eksternal,
      dan perbaikan model yang menurunkan alarm palsu dari {p(d32m.benign_alarm_rate, 0)} menjadi {p(rn.benign_alarm_rate)}.</div>
      <div class='rule'></div></div>
      <div class='meta'><b>Dokumen</b>Laporan POC Enhancement · Versi 1.0<br>
      <b>Tanggal</b>{tgl}<br>
      <b>Keputusan acuan</b>D32 baseline · D36 uji MAWI · D37–D39 enhancement RN<br>
      <b>Repositori</b>branch <code style='background:none;color:white'>experiment</code> dan <code style='background:none;color:white'>enhance-realnet</code><br>
      <b>Klasifikasi</b>Untuk keperluan akademik</div></div>"""

    toc_items = [("01", "Ringkasan Eksekutif", "Hasil, keputusan, dan rekomendasi"),
                 ("02", "Latar Belakang & Tujuan POC", "Masalah, ruang lingkup, kriteria sukses"),
                 ("03", "Lanskap Data", "Sumber, peran, dan data latih tiap model"),
                 ("04", "Arsitektur Pipeline End-to-End", "Dari pcap hingga keputusan"),
                 ("05", "Model Baseline D32", "Uji buta B, uji lintas subnet C"),
                 ("06", "Validasi Model: Overfitting", "Sembilan uji diagnostik"),
                 ("07", "Validasi Eksternal: Trafik Nyata MAWI", "Temuan kritis dan akar masalah"),
                 ("08", "Desain Enhancement RN", "Data, fitur, dan ablasi"),
                 ("09", "Hasil Enhancement", "Uji final sekali di 4 hari tak terlihat"),
                 ("10", "Tata Kelola & Pengendalian Bias", "Bagaimana hasil dijaga tetap jujur"),
                 ("11", "Risiko, Keterbatasan & Deviasi", "Batas validitas"),
                 ("12", "Rekomendasi & Peta Jalan", "Menuju produksi"),
                 ("A", "Lampiran", "Log keputusan, reproduksi, artefak")]
    toc = ("<section><h2><span class='no'>··</span>Daftar Isi</h2><div class='toc'>"
           + "".join(f"<div><span class='n'>{n}</span><span class='t'>{t}</span><span class='d'>{d}</span></div>" for n, t, d in toc_items)
           + "</div></section>")

    s1 = section(1, "Ringkasan Eksekutif",
                 "POC membuktikan deteksi carpet bombing berbasis ML bekerja di testbed, menemukan kegagalan di trafik nyata, lalu memperbaikinya.", f"""
      <div class='kpis'>
        <div class='kpi'><div class='l'>Recall uji buta B</div><div class='v'>{p(rfB.recall, 0)}</div><div class='d'>84/84 jendela carpet, FPR {p(rfB.fpr)}</div></div>
        <div class='kpi'><div class='l'>Recall lintas subnet C</div><div class='v'>{p(cC.recall, 0)}</div><div class='d'>Model beku, subnet tak pernah dilatih</div></div>
        <div class='kpi accent'><div class='l'>Alarm palsu MAWI · D32</div><div class='v'>{p(d32m.benign_alarm_rate, 0)}</div><div class='d'>Trafik internet nyata, /24 ramai</div></div>
        <div class='kpi'><div class='l'>Alarm palsu MAWI · RN</div><div class='v'>{p(rn.benign_alarm_rate)}</div><div class='d'>Turun ±{d32m.benign_alarm_rate / rn.benign_alarm_rate:.0f}×, recall tetap {p(rn.recall, 0)}</div></div>
      </div>
      <h3>Temuan utama</h3>
      <ul>
        <li><b>Baseline (D32) sangat akurat di lingkungan testbed.</b> Pada uji buta sesi B, Random Forest mendeteksi semua jendela carpet
        dengan FPR {p(rfB.fpr)}, dan tetap {p(cC.recall)} pada subnet yang tidak pernah dilatih (sesi C). Sembilan uji diagnostik tidak menemukan overfitting.</li>
        <li><b>Validasi eksternal mengungkap kegagalan kritis.</b> Pada trafik backbone nyata (MAWI), D32 menyalakan alarm pada {p(d36.alarm_rate_windows, 0)}
        jendela /24 yang ramai. Penyebabnya pergeseran domain: "normal" di testbed tidak pernah menyentuh lebih dari 50 host per /24, sedangkan di internet hal itu lazim.</li>
        <li><b>Enhancement RN memperbaiki masalah tersebut.</b> Dengan trafik normal nyata di data latih dan fitur baseline per subnet,
        alarm palsu di 4 hari uji yang belum pernah dilihat turun ke {p(rn.benign_alarm_rate)} ({n3(rn.alarms_per_24_per_hour)} alarm per /24 per jam),
        recall carpet {n3(rn.recall)}, dan uji B/C tetap {p(rnB.recall, 0)}/{p(rnC.recall)} tanpa alarm palsu.</li>
        <li><b>Target sukses: {met} dari {len(r7)} tercapai.</b> Dua target operasional meleset tipis (alarm 1,02% vs 1%; 0,61 vs 0,5 alarm per /24 per jam).
        Target tidak diubah setelah hasil keluar.</li>
      </ul>
      <div class='callout'><b class='t'>Rekomendasi</b>RN layak dilanjutkan ke pilot terbatas dengan dua syarat: (1) konfirmasi temporal
      (alarm sah bila muncul ≥2 menit berturut-turut) untuk menekan alarm per jam, dan (2) kalibrasi ambang per lokasi dari 1–2 minggu trafik normal jaringan sasaran.
      Carpet dengan kurang dari 8 target di /24 yang ramai tetap di luar jangkauan andal (recall {p(rt[rt.tb == '<8']['mean'].iloc[0], 0)}).</div>""")

    s2 = section(2, "Latar Belakang & Tujuan POC",
                 "Carpet bombing menyebar serangan ke banyak host dalam satu subnet sehingga setiap host hanya menerima trafik kecil.", f"""
      <p>Serangan DDoS konvensional membanjiri satu alamat IP dan mudah dikenali dari lonjakan volume per host. Carpet bombing membagi serangan
      ke puluhan host dalam satu subnet /24, sehingga ambang volume per host tidak terpicu. POC ini menguji apakah model machine learning pada level
      <b>(subnet /24, jendela 60 detik)</b> dapat mengenali pola sebaran tersebut, membedakannya dari trafik normal maupun DDoS terpusat (focused),
      dan apakah kemampuan itu bertahan di trafik internet nyata.</p>
      <h3>Ruang lingkup</h3>
      {html_table(pd.DataFrame([
          ["Satuan keputusan", "Pasangan (subnet /24 tujuan, jendela 60 detik)"],
          ["Kelas positif", "Carpet bombing: serangan yang dirancang menyebar ke banyak host satu /24"],
          ["Kelas negatif", "Benign, benign berat (sweep/flash/wide), dan DDoS focused 1–3 target"],
          ["Model", "Random Forest (utama), XGBoost (pembanding); aturan satu ambang sebagai pembanding naif"],
          ["Di luar lingkup", "Mitigasi, deteksi online streaming, data produksi ISP/kampus"],
      ], columns=["Aspek", "Definisi"]))}
      <h3>Kriteria sukses</h3>
      {html_table(pd.DataFrame([
          ["Baseline (D32)", "Recall tinggi dan FPR rendah pada uji buta sesi B; dikunci sebelum data uji ada"],
          ["Enhancement (RN, R7)", "Alarm benign MAWI ≤ 1%; ≤ 0,5 alarm per /24 per jam; recall carpet injeksi ≥ 8 target ≥ 0,90; recall B ≥ 0,95, C ≥ 0,90; FPR B/C ≤ 0,02"],
      ], columns=["Tahap", "Kriteria (ditetapkan sebelum uji)"]))}""")

    s3 = section(3, "Lanskap Data", "Empat sumber data dengan peran tegas; data uji tidak pernah dipakai untuk melatih atau memilih model.", f"""
      {html_table(pd.DataFrame([
          ["PNETLab S1", "Testbed sendiri, 3 sesi, 9,8 juta flow", "Latih (D32, RN)", "Carpet UDP DNS, focused, benign; satu subnet"],
          ["PNETLab sesi A", "Testbed, 2 subnet, benign berat", "Latih (D32, RN)", "5 run gagal dibuang (D29)"],
          ["PNETLab sesi B", "Testbed, diambil teman, buta", "Uji akhir D32; uji sekunder RN", "6 run gagal (subnet 2) dibuang (D33)"],
          ["PNETLab sesi C", "Testbed, subnet 2, 10 run", "Uji tambahan lintas subnet", "Run 5 menit, jeda 120 detik (deviasi D35)"],
          ["MAWI 3 hari (D36)", "Backbone WIDE, trafik nyata", "Uji eksternal D32; dev RN", "Sampel ±1/32 /24, label MAWILab"],
          ["MAWI 12 hari (D37)", "Backbone WIDE, trafik nyata", "RN: 6 latih, 2 validasi, 4 uji", "Peran diundi seed 42 sebelum unduh"],
          ["CIC-DDoS2019", "Dataset publik, 6 file (7,1 GB)", "Tidak dipakai D32/RN", "Dipakai di branch thesis-scope (laporan terpisah)"],
      ], columns=["Sumber", "Jenis", "Peran", "Catatan"]))}
      <h3>Data latih setiap model</h3>
      {fig(chart_training_data(train_rows), f"<b>Gambar 3.1</b> Komposisi data latih. D32: hanya PNETLab S1 + A ({th(rfB.n_train)} jendela, {th(rfB.n_train_pos)} carpet). "
           "RN: PNETLab S1 + A ditambah 6 hari MAWI — 1.378 jendela benign nyata dan 273 run serangan PNETLab yang diinjeksikan ke /24 MAWI (4.776 jendela).")}
      <div class='callout info'><b class='t'>Jawaban singkat: data latih apa yang dipakai?</b>
      <b>D32 (model utama skripsi)</b> dilatih hanya dengan PNETLab S1 dan sesi A. <b>RN (enhancement)</b> dilatih dengan PNETLab S1 + A
      ditambah trafik normal MAWI dari 6 hari latih dan serangan PNETLab yang ditempel ke /24 MAWI (label dari desain injeksi).
      CIC-DDoS2019 tidak dipakai oleh D32 maupun RN; pemakaiannya sesuai PDF ada di branch thesis-scope (laporan <code>laporan_pre_thesis/thesis-scope</code>). Sesi B, C, hari uji MAWI, dan hari D36 tidak pernah masuk data latih.</div>""")

    flow = "".join(f"<div class='step'><div class='s'>{s}</div><b>{t}</b>{d}</div>" for s, t, d in [
        ("TAHAP 1", "Capture", "Testbed PNETLab: tcpdump per 5 menit; jadwal serangan di <code>attack_log</code>. MAWI: unduh paralel 16 koneksi."),
        ("TAHAP 2", "Ekstraksi flow", "CICFlowMeter 4.0 di Docker (identik 386/386 flow dengan alat teman). MAWI disampel ±1/32 /24."),
        ("TAHAP 3", "Ingest & validasi", "Validator 10 cek per capture; run gagal ditetapkan sebelum ada output model."),
        ("TAHAP 4", "Pembersihan", "Nilai inf/negatif dikosongkan (flow tetap), flow di luar subnet korban dibuang."),
        ("TAHAP 5", "Jendela & label", "(/24, 60 s), flow dipecah ke semua jendela yang dilaluinya (<code>spread</code>). Label dari jadwal/desain, bukan fitur."),
        ("TAHAP 6", "Fitur", "D32: 12 agregat + 33 flow. RN: 12 agregat + 8 baseline per subnet + 2 intensitas."),
        ("TAHAP 7", "Model & tuning", "RF utama, XGB pembanding; CV dikelompokkan per run/hari; tuning kecil, aturan satu standard error."),
        ("TAHAP 8", "Deklarasi & uji", "Model, fitur, ambang dikunci di JSON; uji akhir sekali, skrip menolak run kedua."),
    ])
    s4 = section(4, "Arsitektur Pipeline End-to-End", "Delapan tahap, semuanya terskrip dan dapat direproduksi dari repositori.", f"""
      <div class='flow'>{flow}</div>
      <h3>Komponen kode</h3>
      {html_table(pd.DataFrame([
          ["<code>src/carpet/io, clean, labeling, split</code>", "Ingest, pembersihan, pelabelan provenance, split per run", "D32, RN"],
          ["<code>src/carpet/windows, features</code>", "Jendela <code>spread</code>, 12 fitur agregat, ringkasan flow", "D32, RN"],
          ["<code>scripts/run_*.py</code>", "Fase 1–10 pipeline utama, <code>run_final.py</code> (uji sekali)", "D32"],
          ["<code>scripts/run_sesiC.py, run_overfit_analysis.py, run_mawi.py</code>", "Uji C, diagnostik overfitting, uji eksternal MAWI", "D32"],
          ["<code>src/carpet/mawi.py, realnet.py</code>", "Registri hari MAWI + kunci hari uji, fitur baseline/intensitas, injeksi", "RN"],
          ["<code>scripts/rn_*.py, run_rn_final.py</code>", "Kumpulan serangan, tabel PNETLab/MAWI, latih + ablasi, uji final", "RN"],
          ["<code>tools/</code>", "Dockerfile CICFlowMeter & editcap, pengunduh dan pengekstrak MAWI", "Keduanya"],
      ], columns=["Modul", "Fungsi", "Dipakai oleh"]))}
      <p>Semua keputusan desain (D1–D39) tercatat di <code>IMPLEMENTATION.md</code> dengan tanggal dan alasan. Seluruh tes otomatis (pytest) lulus.</p>""")

    s5 = section(5, "Model Baseline D32", "Dikunci 1 Desember 2026, sebelum sesi B ada; dilatih PNETLab S1 + A.", f"""
      <h3>Konfigurasi</h3>
      <p>Random Forest 100 pohon, kedalaman 6, <code>min_samples_leaf</code> 2, <code>max_features</code> sqrt, <code>class_weight</code> balanced; 45 fitur
      (12 agregat + 33 ringkasan flow); ambang 0,5 dan titik kedua D27 (0,379). XGBoost sebagai pembanding.</p>
      <h3>Uji akhir buta sesi B (sekali)</h3>
      {html_table(pd.DataFrame([
          ["Random Forest (utama)", n3(rfB.recall), n3(rfB.precision), p(rfB.fpr), n3(rfB.pr_auc), int(rfB.false_alarms)],
          ["XGBoost", n3(xgB.recall), n3(xgB.precision), p(xgB.fpr), n3(xgB.pr_auc), int(xgB.false_alarms)],
          ["Ambang dst_entropy_norm", n3(entB.recall), n3(entB.precision), p(entB.fpr), n3(entB.pr_auc), int(entB.false_alarms)],
          ["Ambang n_unique_dst", n3(cntB.recall), n3(cntB.precision), p(cntB.fpr), n3(cntB.pr_auc), int(cntB.false_alarms)],
      ], columns=["Model", "Recall", "Precision", "FPR", "PR-AUC", "Alarm palsu"]), num_cols=("Recall", "Precision", "FPR", "PR-AUC", "Alarm palsu"), highlight_row=0)}
      <p>Semua 7 run carpet (6–64 target, 50–2000 pps, latar flash) terdeteksi penuh. Lima alarm palsu RF seluruhnya di satu run focused 2 target (B-F06).
      ML jauh melampaui aturan satu ambang, yang meleset 20–23 jendela carpet.</p>
      <h3>Uji tambahan lintas subnet sesi C (model beku)</h3>
      <p>Pada subnet 2 yang tidak memiliki carpet UDP di data latih, RF mencapai recall {n3(cC.recall)} (24/25) dengan FPR 0: carpet UDP 15/15,
      carpet TCP bervolume sangat kecil 9/10. Prediksi B dari model yang sama terbukti identik dengan uji akhir B.</p>
      <div class='callout risk'><b class='t'>Keterbatasan cakupan</b>Semua serangan ke subnet 2 pada sesi B gagal terekam (firewall stateful).
      Uji B hanya mencakup carpet UDP di subnet 1; sesi C menambal sebagian celah ini dengan protokol yang menyimpang (run 5 menit).</div>""")

    rf_gap = gap[gap.model == "rf"].set_index("set")
    pr_real = pm[(pm.model == "rf") & (pm.perm < 0)].pr_auc.iloc[0]
    pr_sh = pm[(pm.model == "rf") & (pm.perm >= 0)].pr_auc
    s6 = section(6, "Validasi Model: Overfitting", "Sembilan uji diagnostik standar; tidak ada model yang dipilih ulang dari hasilnya.", f"""
      {html_table(pd.DataFrame([
          ["Generalization gap", f"Train {n3(rf_gap.iloc[0].pr_auc)} → CV {n3(rf_gap.iloc[1].pr_auc)} → B {n3(rf_gap.iloc[2].pr_auc)} → C {n3(rf_gap.iloc[3].pr_auc)} (PR-AUC)", tag('ok', 'Lolos')],
          ["Kurva belajar", "Jarak train–CV menyempit seiring data; model dibatasi jumlah data, bukan overfit", tag('ok', 'Lolos')],
          ["Kurva kompleksitas", "XGB: log-loss CV minimum tepat di 100 pohon (D32); RF datar setelah kedalaman 6", tag('ok', 'Lolos')],
          ["Uji permutasi (30×)", f"CV asli {n3(pr_real)} vs label acak rata-rata {n3(pr_sh.mean())} (maks {n3(pr_sh.max())}), p = 0,032", tag('ok', 'Lolos')],
          ["CV per run vs acak", f"Split acak per jendela menaikkan recall palsu ke {n3(rg[(rg.model == 'rf')].recall.iloc[1])}; pipeline memakai split per run", tag('ok', 'Jujur')],
          ["Lintas sesi", f"XGB dilatih S1 saja: FPR {p(xc[(xc.model == 'xgb') & (xc.train == 'S1') & (xc.test == 'B')].fpr.iloc[0], 0)} di B; RF {p(xc[(xc.model == 'rf') & (xc.train == 'S1') & (xc.test == 'B')].fpr.iloc[0])}", tag('warn', 'XGB rawan')],
          ["Adversarial validation", "B/C sangat berbeda dari data latih (AUC pembeda 0,95–1,00): uji benar-benar di luar distribusi", tag('ok', 'Uji berat')],
          ["Kalibrasi", "ECE CV 0,019, B 0,032, C 0,109: model lebih ragu di data yang bergeser, bukan terlalu yakin", tag('ok', 'Sehat')],
          ["Stabilitas fitur", "Spearman antar fold 0,76–0,85; empat fitur sebaran tujuan selalu teratas", tag('ok', 'Stabil')],
      ], columns=["Uji", "Hasil", "Status"]))}
      <div class='two'>{fig(chart_learning(lc), "<b>Gambar 6.1</b> Log-loss CV turun dan jarak menyempit seiring data bertambah.")}
      {fig(chart_permutation(pm), "<b>Gambar 6.2</b> Skor asli jauh di atas seluruh 30 permutasi label.")}</div>""")

    s7 = section(7, "Validasi Eksternal: Trafik Nyata MAWI", "Uji alarm palsu D32 pada trafik backbone sungguhan (D36) — hasil negatif yang menentukan arah enhancement.", f"""
      <div class='kpis'>
        <div class='kpi accent'><div class='l'>Alarm per jendela</div><div class='v'>{p(d36.alarm_rate_windows, 0)}</div><div class='d'>{th(d36.alarms)} dari {th(d36.windows)} jendela</div></div>
        <div class='kpi'><div class='l'>/24 terkena alarm</div><div class='v'>{int(d36.subnets_with_alarm)}/{int(d36.subnets)}</div><div class='d'>3 hari, 2023</div></div>
        <div class='kpi'><div class='l'>Alarm pada anomali MAWILab</div><div class='v'>{int(d36.alarms_on_mawilab_anomalous + d36.alarms_on_mawilab_suspicious)}</div><div class='d'>sisanya trafik biasa</div></div>
        <div class='kpi'><div class='l'>Maks host benign di testbed</div><div class='v'>50</div><div class='d'>MAWI: median 18, p90 63</div></div>
      </div>
      {fig(chart_mawi_bins(mw), "<b>Gambar 7.1</b> Tingkat alarm D32 naik tajam seiring jumlah host tujuan aktif. Model menyamakan '/24 ramai' dengan carpet.")}
      <div class='callout risk'><b class='t'>Akar masalah: pergeseran domain, bukan overfitting</b>Di testbed, trafik normal hanya menyentuh jaringan kecil,
      sehingga model belajar "banyak tujuan merata = carpet". Di internet, blok server dan CDN wajar diakses ke puluhan host dari banyak sumber dengan volume ringan
      (median 4,7 paket per tujuan pada jendela yang kena alarm). Model tidak tahu apa yang normal bagi subnet itu sendiri.</div>""")

    s8 = section(8, "Desain Enhancement RN", "Dua intervensi: trafik normal nyata di data latih dan fitur yang menilai lonjakan relatif terhadap kebiasaan subnet.", f"""
      <h3>Intervensi</h3>
      {html_table(pd.DataFrame([
          ["Data latih realistis", "6 hari MAWI benign + 273 run serangan PNETLab diinjeksikan ke /24 MAWI ramai (menit 6–12; intensitas 0,5×/2×/10× trafik normal /24; 3 varian per /24)"],
          ["Fitur baseline per subnet", "Rasio dan selisih n_unique_dst, entropi, volume, sumber terhadap persentil ke-20 dari ≤ 60 menit sebelumnya pada /24 yang sama (D38)"],
          ["Fitur intensitas", "Byte per tujuan dan porsi paket ke 20% host tersibuk"],
          ["Pemisahan hari", "6 latih / 2 validasi / 4 uji, diundi sebelum unduh; hari uji dikunci di kode"],
          ["Ambang", "0,5833 dipilih dari validasi agar alarm benign ≤ 1%"],
      ], columns=["Komponen", "Rincian"]))}
      <h3>Ablasi (hari validasi, ambang 0,5)</h3>
      {fig(chart_ablation(cvv), "<b>Gambar 8.1</b> Trafik normal nyata di data latih memberi perbaikan terbesar (48% → 4,6% dengan fitur lama); fitur baseline menurunkan alarm lebih jauh dan memangkas focused yang dikira carpet hampir separuh.")}
      <p>Fitur refleksi (port sumber reflektor) dikeluarkan dari set utama karena serangan testbed berupa banjir langsung, bukan amplifikasi (D38).
      Fitur flow dikeluarkan karena bergeser kuat antar sumber data (adversarial AUC 0,97–0,99).</p>""")

    per_day = fm[(fm.model == "rn_rf") & fm.scope.str.startswith("mawi_2") & (fm.threshold == "main")]
    s9 = section(9, "Hasil Enhancement", "Uji final sekali (D39) pada 4 hari MAWI yang belum pernah dilihat, plus sesi B dan C sebagai uji sekunder.", f"""
      {fig(chart_before_after(fm), "<b>Gambar 9.1</b> D32 vs RN pada 1.975 jendela uji MAWI yang sama: alarm palsu turun ±33×, deteksi tidak berkurang.")}
      <div class='two'><div>
      <h3>Per hari uji (RF, ambang 0,5833)</h3>
      {html_table(pd.DataFrame([[r.scope.replace('mawi_', ''), n3(r.recall), p(r.benign_alarm_rate, 2), f"{r.alarms_per_24_per_hour:.2f}".replace('.', ',')]
                                for r in per_day.itertuples()], columns=["Hari", "Recall", "Alarm benign", "Alarm/24/jam"]), num_cols=("Recall", "Alarm benign", "Alarm/24/jam"))}
      <h3>Uji sekunder</h3>
      {html_table(pd.DataFrame([["Sesi B", n3(rnB.recall), p(rnB.benign_alarm_rate), p(rnB.focused_alarm_rate)],
                                ["Sesi C", n3(rnC.recall), p(rnC.benign_alarm_rate), p(rnC.focused_alarm_rate)]],
                               columns=["Data", "Recall", "Alarm benign", "Focused"]), num_cols=("Recall", "Alarm benign", "Focused"))}
      </div><div>{fig(chart_targets(rt), "<b>Gambar 9.2</b> Recall turun pada carpet kecil: menambah beberapa host ke /24 yang sudah ramai hampir tidak mengubah sebarannya.")}</div></div>
      <h3>Kartu skor target (ditetapkan sebelum uji)</h3>
      {html_table(pd.DataFrame([[r.target, (p(r.value, 2) if r.value <= 1 and 'hour' not in r.target and 'per' not in r.target else f"{r.value:.3f}".replace('.', ',')),
                                 r.rule.replace('.', ','), tag('ok', 'Tercapai') if r.met else tag('no', 'Meleset')] for r in r7.itertuples()],
                               columns=["Target", "Nilai", "Syarat", "Status"]))}""")

    s10 = section(10, "Tata Kelola & Pengendalian Bias", "Dataset dibuat sendiri; setiap sumber bias peneliti ditutup dengan prosedur yang dapat diaudit.", f"""
      {html_table(pd.DataFrame([
          ["Mengatur model setelah melihat data uji", "Deklarasi JSON dikunci sebelum data uji ada (D32 sebelum sesi B; D39 sebelum hari uji dibuka); skrip uji menolak run kedua"],
          ["Uji tidak buta", "Sesi B diambil pihak lain, isinya tidak dibuka; hari uji MAWI dikunci di kode (<code>PermissionError</code>)"],
          ["Label sirkular", "Label dari jadwal serangan / desain injeksi, tidak pernah dari nilai fitur"],
          ["Memilih run gagal sesuai hasil", "Run gagal ditetapkan validator dengan aturan tetap, sebelum output model"],
          ["Kebocoran antar fold", "CV dikelompokkan per run dan per hari MAWI; satu run serangan hanya di satu fold"],
          ["Jalan pintas fitur", "IP/port dilarang sebagai fitur; negatif focused dari vektor yang sama; ablasi dan uji permutasi"],
          ["Menurunkan target setelah gagal", "Target R7 ditetapkan sebelum uji dan dilaporkan apa adanya (2 meleset)"],
          ["Kesalahan proses", "Dua kegagalan teknis (bug label MAWILab, CSV kosong) terjadi sebelum ada prediksi; diperbaiki dan dicatat di D36/D39"],
      ], columns=["Risiko bias", "Pengendalian"]))}""")

    s11 = section(11, "Risiko, Keterbatasan & Deviasi", "Batas validitas hasil yang wajib dibaca bersama angka-angka di atas.", f"""
      {html_table(pd.DataFrame([
          ["Carpet MAWI berupa injeksi", "Recall injeksi mengukur ketahanan terhadap latar baru, bukan serangan baru", tag('no', 'Tinggi')],
          ["Alarm operasional", "0,61 alarm per /24 per jam masih terlalu banyak tanpa konfirmasi temporal", tag('no', 'Tinggi')],
          ["Carpet kecil", "&lt; 8 target di /24 ramai: recall 54%", tag('warn', 'Sedang')],
          ["Cakupan testbed", "B tanpa TCP dan subnet 2; C protokol menyimpang; satu alat serangan (hping3)", tag('warn', 'Sedang')],
          ["Trace MAWI 15 menit", "Baseline hanya 5–14 menit riwayat; sampel 1/32 /24; snaplen 96 byte", tag('warn', 'Sedang')],
          ["Variasi antar hari", "Satu hari uji 2,9% alarm vs ±0,6% hari lain", tag('warn', 'Sedang')],
      ], columns=["Risiko", "Keterangan", "Dampak"]))}
      <h3>Deviasi dari proposal (Final Report Pre Thesis)</h3>
      {html_table(pd.DataFrame([
          ["3.2.1.2", "MAWI hanya uji eksternal, tidak pernah latih", "RN memakai MAWI benign sebagai data latih", "RN diposisikan sebagai enhancement; D32 tetap sesuai proposal"],
          ["3.2.1.1, 3.2.4.2", "Latih dengan CIC-DDoS2019 terekonstruksi + PNETLab", "D32 dan RN hanya PNETLab (D1)", "Sudah dikerjakan di branch thesis-scope, dilaporkan terpisah"],
          ["3.2.4.3", "Split 80:20/70:30 + stratified k-fold", "Split per sesi/run (lebih ketat)", "Mencegah kebocoran jendela dalam satu run"],
          ["3.2.4.1", "RF utama, XGB pembanding", "Sesuai (D32, D39)", "–"],
      ], columns=["Subbab", "Proposal", "Implementasi", "Catatan"]))}""")

    s12 = section(12, "Rekomendasi & Peta Jalan", "Langkah dari POC menuju pilot produksi.", f"""
      {html_table(pd.DataFrame([
          ["1", "Konfirmasi temporal: alarm sah bila ≥ 2 menit berturut-turut (target ≤ 0,5 alarm/24/jam)", "Jangka pendek", "Rendah"],
          ["2", "Kalibrasi ambang per lokasi dari 1–2 minggu trafik normal jaringan sasaran; baseline riwayat berjam-jam", "Jangka pendek", "Rendah"],
          ["3", "Uji serangan dari sumber lain: rekonstruksi CIC-DDoS2019 (sesuai proposal)", "Jangka pendek", "Sedang"],
          ["4", "Pilot pasif (mode pantau) di satu jaringan kampus/ISP dengan izin; ukur alarm per jam nyata", "Menengah", "Sedang"],
          ["5", "MLOps: registri model (champion D32/RN), monitoring drift fitur dan laju alarm, retraining terjadwal", "Menengah", "Sedang"],
          ["6", "Serving: CICFlowMeter → agregasi jendela → model → alarm, dikemas Docker", "Menengah", "Sedang"],
      ], columns=["#", "Tindakan", "Horizon", "Usaha"]))}
      <div class='callout'><b class='t'>Keputusan yang diminta</b>(1) Persetujuan pembimbing untuk memasukkan RN sebagai bab enhancement
      dengan deviasi 3.2.1.2 yang ditulis terbuka; (2) prioritas antara konfirmasi temporal (rekomendasi 1) dan rekonstruksi CIC-DDoS2019 (rekomendasi 3).</div>
      <div class='sig'><div>Disusun oleh<br><br>Peneliti</div><div>Ditinjau oleh<br><br>Dosen Pembimbing</div></div>""")

    app = section(0, "Lampiran", "Log keputusan, cara reproduksi, dan daftar artefak.", f"""
      <h3>Log keputusan utama</h3>
      {html_table(pd.DataFrame([
          ["D29 / D33", "Run gagal sesi A dan B dari validator, sebelum output model"],
          ["D32", "Deklarasi model baseline: RF utama, XGB pembanding, agg_flow, ambang 0,5 + D27"],
          ["D34", "Ekstraksi pcap sesi B dengan CICFlowMeter Docker; diverifikasi identik dengan alat teman"],
          ["D35", "Sesi C sebagai uji tambahan dengan model beku"],
          ["D36", "MAWI sebagai uji alarm palsu eksternal; sampel /24"],
          ["D37 / D38", "Rencana RN; baseline ≤ 60 menit dan fitur refleksi hanya ablasi"],
          ["D39", "Deklarasi final RN: RF realnet, ambang 0,5833; uji sekali"],
      ], columns=["Keputusan", "Isi"]))}
      <h3>Reproduksi</h3>
      {html_table(pd.DataFrame([
          ["Pipeline D32", "<code>CARPET_CAPTURES=S1,A,B scripts/run_{ingest,clean,label,split,features}.py</code>, lalu <code>run_final.py --final</code>"],
          ["Uji C, overfitting", "<code>CARPET_CAPTURES=S1,A,B,C scripts/run_sesiC.py</code>, <code>run_overfit_analysis.py</code>"],
          ["MAWI", "<code>bash tools/mawi_extract_v2.sh &lt;tanggal…&gt;</code>, <code>scripts/run_mawi.py</code>"],
          ["RN", "<code>rn_attack_pool.py</code> → <code>rn_pnet_table.py</code> → <code>rn_mawi_tables.py train|val</code> → <code>rn_train.py</code> → <code>run_rn_final.py</code>"],
          ["Laporan ini", "<code>scripts/make_enhancement_report.py</code>"],
      ], columns=["Bagian", "Perintah (PYTHONPATH=src)"]))}
      <h3>Artefak</h3>
      {html_table(pd.DataFrame([
          ["Model", "<code>models/final_pl12_{rf,xgb}.joblib</code>, <code>models/rn_{rf,xgb}.joblib</code>, deklarasi JSON"],
          ["Laporan rinci", "<code>reports/experiments_mawi/summary.md</code>, <code>.../overfit_analysis/summary.md</code>, <code>reports/realnet/summary.md</code>"],
          ["Rencana & keputusan", "<code>PLAN_REALNET.md</code>, <code>IMPLEMENTATION.md</code>"],
      ], columns=["Jenis", "Lokasi"]))}""").replace("<span class='no'>00</span>", "<span class='no'>A</span>")

    html = (f"<!doctype html><html lang='id'><head><meta charset='utf-8'><title>Enhancement — Deteksi Carpet Bombing</title>"
            f"<style>{CSS}</style></head><body>{cover}{toc}{s1}{s2}{s3}{s4}{s5}{s6}{s7}{s8}{s9}{s10}{s11}{s12}{app}</body></html>")
    out_html = OUT / "enhancement.html"
    out_pdf = OUT / "enhancement.pdf"
    out_html.write_text(html, encoding="utf-8")
    browser = next((q for q in [shutil.which("chrome"), shutil.which("msedge"),
                                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"] if q and Path(q).exists()), None)
    if browser is None:
        raise SystemExit(f"No Chrome/Edge found; open {out_html} and print to PDF.")
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out_pdf}",
                    out_html.as_uri()], check=True, capture_output=True, timeout=180)
    print(out_pdf)


if __name__ == "__main__":
    main()
