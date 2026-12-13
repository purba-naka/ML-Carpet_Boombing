"""Build the corporate-style end-to-end report (reports/final_report_e2e.pdf).

Reads existing outputs only (no training, hold-out untouched). Charts are matplotlib SVG embedded in HTML,
then printed to PDF with headless Chrome/Edge.
Run: PYTHONPATH=src .venv/Scripts/python.exe scripts/make_final_report.py
"""
import ast
import io
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports"
FIN = R / "experiments_spread_S1+A+B" / "phase10_final"
CV = R / "experiments_spread_S1+A"
TAB = R / "tables_spread_S1+A+B"
DATA = ROOT / "data" / "processed_spread_S1+A+B"
OUT_HTML = R / "final_report_e2e.html"
OUT_PDF = R / "final_report_e2e.pdf"
DECL = json.loads((ROOT / "models" / "pl12_declaration.json").read_text())

NAVY, BLUE, SKY, GREY, LIGHT, RED, AMBER, GREEN = ("#0B2545", "#1F5F99", "#8DB3D9", "#6B7785", "#E8EDF3",
                                                   "#B3261E", "#D98E04", "#2E7D32")
SUB = {"benign": NAVY, "benign_hard": SKY, "focused": AMBER, "carpet": RED}
SUB_ID = {"benign": "Benign", "benign_hard": "Benign berat", "focused": "Focused DDoS", "carpet": "Carpet bombing"}
MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#C9D1DA", "axes.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#EEF1F5",
    "grid.linewidth": 0.8, "axes.axisbelow": True, "axes.titleweight": "bold", "axes.titlesize": 10,
    "axes.titlelocation": "left", "axes.labelcolor": "#3A4654", "xtick.color": "#3A4654",
    "ytick.color": "#3A4654", "legend.frameon": False,
})


def svg(fig):
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    s = buf.getvalue()
    return s[s.find("<svg"):]


def f3(x):
    return "–" if pd.isna(x) else f"{x:.3f}"


def pct(x):
    return f"{100 * x:.1f}%".replace(".", ",")


def html_table(df, num_cols=(), highlight_row=None):
    head = "".join(f"<th class='{'num' if c in num_cols else ''}'>{c}</th>" for c in df.columns)
    rows = []
    for i, r in enumerate(df.itertuples(index=False)):
        tds = "".join(f"<td class='{'num' if c in num_cols else ''}'>{v}</td>" for c, v in zip(df.columns, r))
        rows.append(f"<tr class='{'hl' if highlight_row == i else ''}'>{tds}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


# ---------------- charts ----------------
def chart_dataset(ok):
    fig, ax = plt.subplots(figsize=(7.0, 2.4))
    left = pd.Series(0, index=ok.index)
    for c in ok.columns:
        ax.barh(ok.index, ok[c], left=left, color=SUB[c], label=SUB_ID[c], height=0.55)
        left += ok[c]
    for i, tot in enumerate(left.values):
        ax.text(tot + 8, i, f"{tot:,}".replace(",", "."), va="center", fontsize=8, color=NAVY, weight="bold")
    ax.invert_yaxis()
    ax.set_xlabel("Jumlah jendela 60 detik (status valid)")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.3), fontsize=8)
    ax.grid(axis="y", visible=False)
    return svg(fig)


def chart_feature_space(df):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.5, 1]})
    ax = axes[0]
    for sc in ["benign", "benign_hard", "focused", "carpet"]:
        s = df[df.subclass == sc]
        ax.scatter(s.n_unique_dst, s.dst_entropy_norm, s=7, alpha=0.55, c=SUB[sc], label=SUB_ID[sc], lw=0)
    ax.set_xscale("log")
    ax.set_xlabel("Jumlah IP tujuan unik per jendela (log)")
    ax.set_ylabel("Entropi tujuan ternormalisasi")
    ax.set_title("A. Ruang fitur utama")
    ax.legend(fontsize=7, loc="lower right", markerscale=2)
    ax = axes[1]
    order = ["benign", "benign_hard", "focused", "carpet"]
    bp = ax.boxplot([df[df.subclass == s].dst_entropy_norm.dropna() for s in order], patch_artist=True,
                    widths=0.55, medianprops={"color": "white", "lw": 1.5}, flierprops={"ms": 2, "alpha": 0.4})
    for p, s in zip(bp["boxes"], order):
        p.set_facecolor(SUB[s])
        p.set_edgecolor(SUB[s])
    ax.set_xticks(range(1, 5), ["Benign", "Benign\nberat", "Focused", "Carpet"], fontsize=7.5)
    ax.set_title("B. Entropi per subkelas")
    fig.tight_layout()
    return svg(fig)


def chart_ablation(abl):
    a = abl[abl.model == "rf"].set_index("set")["pr_auc_mean"].sort_values()
    names = {"agg_flow": "agg_flow (dipilih)", "agg_flow_artifact": "+ kolom artefak", "agg": "agregat saja",
             "flow": "flow saja", "agg_flow_no_src": "tanpa source", "agg_flow_no_udp": "tanpa protokol",
             "agg_flow_no_volume": "tanpa volume", "agg_flow_dst_only": "hanya fitur tujuan",
             "agg_flow_no_dst_count": "tanpa dst_count", "agg_flow_no_dst_count_no_volume": "tanpa dst_count+volume",
             "agg_flow_no_entropy": "tanpa entropi", "agg_flow_no_dst_spread": "tanpa dst_spread"}
    fig, ax = plt.subplots(figsize=(3.6, 3.4))
    cols = [RED if k == "agg_flow" else (AMBER if a[k] < 0.96 else BLUE) for k in a.index]
    ax.barh([names.get(k, k) for k in a.index], a.values, color=cols, height=0.6)
    for i, v in enumerate(a.values):
        ax.text(v + 0.003, i, f"{v:.3f}", va="center", fontsize=7)
    ax.set_xlim(0.8, 1.04)
    ax.set_xlabel("PR-AUC rata-rata 5-fold (RF)")
    ax.tick_params(axis="y", labelsize=7.5)
    ax.grid(axis="y", visible=False)
    return svg(fig)


def chart_importance(imp):
    im = imp.pivot(index="group", columns="model", values="pr_auc_drop_mean").sort_values("rf")
    fig, ax = plt.subplots(figsize=(3.4, 3.4))
    y = range(len(im))
    ax.barh([i + 0.2 for i in y], im.rf, 0.38, color=NAVY, label="Random Forest")
    ax.barh([i - 0.2 for i in y], im.xgb, 0.38, color=SKY, label="XGBoost")
    ax.set_yticks(list(y), im.index)
    ax.set_xlabel("Penurunan PR-AUC saat grup diacak")
    ax.legend(fontsize=7, loc="lower right")
    ax.grid(axis="y", visible=False)
    return svg(fig)


def chart_confusion(name, cm):
    fig, ax = plt.subplots(figsize=(2.8, 2.4))
    ax.imshow([[1, 0], [0, 1]], cmap=matplotlib.colors.ListedColormap([LIGHT, NAVY]))
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{cm[i][j]}", ha="center", va="center", fontsize=15, weight="bold",
                    color="white" if i == j else (RED if cm[i][j] else GREY))
    ax.set_xticks([0, 1], ["Prediksi\nnormal", "Prediksi\ncarpet"], fontsize=7.5)
    ax.set_yticks([0, 1], ["Aktual\nnormal", "Aktual\ncarpet"], fontsize=7.5)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(name, fontsize=9)
    return svg(fig)


def chart_holdout_compare(met):
    m = met.set_index("model").loc[["rf", "xgb", "threshold_dst_entropy_norm", "threshold_n_unique_dst"]]
    lab = ["Random Forest", "XGBoost", "Aturan entropi", "Aturan jml tujuan"]
    metrics = [("recall", "Recall"), ("precision", "Precision"), ("f1", "F1"), ("pr_auc", "PR-AUC")]
    fig, ax = plt.subplots(figsize=(5.0, 2.7))
    w = 0.2
    for i, (row, c, l) in enumerate(zip(m.itertuples(), [NAVY, BLUE, AMBER, GREY], lab)):
        xs = [k + (i - 1.5) * w for k in range(len(metrics))]
        ax.bar(xs, [getattr(row, k) for k, _ in metrics], w * 0.92, color=c, label=l)
    ax.set_xticks(range(len(metrics)), [n for _, n in metrics])
    ax.set_ylim(0, 1.1)
    ax.legend(ncol=2, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, 1.25))
    ax.grid(axis="x", visible=False)
    return svg(fig)


def chart_fpr(met):
    m = met.set_index("model").loc[["rf", "xgb", "threshold_dst_entropy_norm", "threshold_n_unique_dst"]]
    fig, ax = plt.subplots(figsize=(2.4, 2.7))
    ax.bar(["RF", "XGB", "Entropi", "Jml\ntujuan"], m.fpr * 100, color=[NAVY, BLUE, AMBER, GREY], width=0.6)
    for i, v in enumerate(m.fpr * 100):
        ax.text(i, v + 0.2, f"{v:.1f}%", ha="center", fontsize=7.5)
    ax.set_ylabel("False positive rate (%)")
    ax.tick_params(axis="x", labelsize=7.5)
    ax.grid(axis="x", visible=False)
    return svg(fig)


def chart_per_run(rf, xg):
    pr = rf.merge(xg[["group", "mean_proba"]], on="group", suffixes=("_rf", "_xgb"))
    pr = pr[~pr.group.str.match(r"^B\d")].iloc[::-1]
    fig, ax = plt.subplots(figsize=(7.0, 3.9))
    y = range(len(pr))
    ax.barh([i + 0.19 for i in y], pr.mean_proba_rf, 0.36, color=[SUB[s] for s in pr.subclass], label="Random Forest")
    ax.barh([i - 0.19 for i in y], pr.mean_proba_xgb, 0.36, color="#C9D1DA", label="XGBoost")
    ax.set_yticks(list(y), [f"{g}  ·  {SUB_ID[s]}  ·  {f}/{n}" for g, s, f, n in
                            zip(pr.group, pr.subclass, pr.flagged, pr.n)], fontsize=7.5)
    ax.axvline(0.5, ls="--", c=NAVY, lw=1)
    ax.set_xlim(0, 1)
    ax.set_xlabel("Rata-rata probabilitas carpet per run  (label: run · subkelas · jendela terdeteksi RF / total)")
    ax.legend(fontsize=7.5, loc="lower right")
    ax.grid(axis="y", visible=False)
    return svg(fig)


def chart_cross(cross):
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    lab = [f"{a}→{b}\n{m.upper()}" for a, b, m in zip(cross.train, cross.test, cross.model)]
    x = range(len(cross))
    ax.bar([i - 0.2 for i in x], cross.recall, 0.38, color=NAVY, label="Recall")
    ax.bar([i + 0.2 for i in x], cross.fpr, 0.38, color=RED, label="FPR")
    ax.set_xticks(list(x), lab, fontsize=7)
    ax.set_ylim(0, 1.05)
    ax.legend(fontsize=7)
    ax.grid(axis="x", visible=False)
    return svg(fig)


# ---------------- html ----------------
CSS = f"""
@page {{ size: A4; margin: 20mm 18mm 18mm 18mm;
  @bottom-left {{ content: "Deteksi Carpet Bombing DDoS  ·  Laporan Akhir"; font: 7.5pt 'Segoe UI', Arial; color: {GREY}; }}
  @bottom-right {{ content: "Halaman " counter(page) " / " counter(pages); font: 7.5pt 'Segoe UI', Arial; color: {GREY}; }}
  @top-right {{ content: "UNTUK KEPERLUAN AKADEMIK"; font: 7pt 'Segoe UI', Arial; letter-spacing: 1.5px; color: {GREY}; }} }}
@page cover {{ margin: 0; @bottom-left {{ content: none; }} @bottom-right {{ content: none; }} @top-right {{ content: none; }} }}
* {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{ font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; color: #1D2733; font-size: 9.4pt; line-height: 1.5; margin: 0; }}
code {{ font-family: Consolas, monospace; font-size: 8.3pt; background: {LIGHT}; padding: 0 1mm; }}
.cover {{ page: cover; height: 297mm; width: 210mm; background: {NAVY}; color: white; position: relative; overflow: hidden; }}
.cover .band {{ position: absolute; right: -60mm; top: -40mm; width: 190mm; height: 190mm; border-radius: 50%; background: {BLUE}; opacity: .35; }}
.cover .band2 {{ position: absolute; right: 20mm; top: 60mm; width: 90mm; height: 90mm; border-radius: 50%; border: 1.5px solid {SKY}; opacity: .5; }}
.cover .inner {{ position: absolute; left: 22mm; right: 22mm; top: 100mm; }}
.cover .kicker {{ font-size: 9pt; letter-spacing: 3px; text-transform: uppercase; color: {SKY}; }}
.cover h1 {{ font-size: 32pt; line-height: 1.12; margin: 6mm 0 5mm; font-weight: 600; }}
.cover .sub {{ font-size: 12pt; color: #D7E3F0; max-width: 140mm; }}
.cover .rule {{ width: 30mm; height: 3px; background: {AMBER}; margin: 10mm 0 6mm; }}
.cover .meta {{ position: absolute; left: 22mm; bottom: 22mm; font-size: 8.5pt; color: #B9CBE0; line-height: 1.8; }}
.cover .meta b {{ color: white; font-weight: 600; display: inline-block; width: 34mm; }}
section {{ break-before: page; }}
h2 {{ font-size: 17pt; color: {NAVY}; margin: 0 0 1mm; font-weight: 600; }}
h2 .no {{ color: {AMBER}; margin-right: 3mm; }}
.lead {{ color: {GREY}; font-size: 10pt; margin: 0 0 4mm; border-bottom: 1px solid #DCE2E9; padding-bottom: 3mm; }}
h3 {{ font-size: 9.5pt; color: {BLUE}; margin: 4mm 0 2mm; text-transform: uppercase; letter-spacing: .6px; break-after: avoid; }}
p {{ margin: 0 0 2.5mm; text-align: justify; }}
.kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 3mm; margin: 3mm 0 4mm; }}
.kpi {{ background: {LIGHT}; border-top: 3px solid {NAVY}; padding: 3mm 3.5mm; }}
.kpi.accent {{ border-top-color: {AMBER}; }}
.kpi .v {{ font-size: 19pt; font-weight: 600; color: {NAVY}; line-height: 1.15; }}
.kpi .l {{ font-size: 7.5pt; color: {GREY}; text-transform: uppercase; letter-spacing: .5px; }}
.kpi .d {{ font-size: 7.6pt; color: #3A4654; margin-top: 1mm; }}
table {{ width: 100%; border-collapse: collapse; font-size: 8.2pt; margin: 1.5mm 0 3.5mm; break-inside: avoid; }}
th {{ background: {NAVY}; color: white; font-weight: 600; text-align: left; padding: 1.6mm 2.2mm; }}
td {{ padding: 1.4mm 2.2mm; border-bottom: 1px solid #E3E8EE; vertical-align: top; }}
tbody tr:nth-child(even) td {{ background: #F7F9FB; }}
tr.hl td {{ background: #FFF4DC !important; font-weight: 600; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6mm; align-items: start; }}
.fig {{ margin: 1mm 0 3mm; break-inside: avoid; }}
.fig svg {{ width: 100%; height: auto; }}
.cm svg {{ width: 62%; height: auto; display: block; margin: 0 auto; }}
.cap {{ font-size: 7.6pt; color: {GREY}; margin-top: 1mm; }}
.cap b {{ color: {NAVY}; }}
.callout {{ border-left: 3px solid {AMBER}; background: #FFF8EA; padding: 2.5mm 4mm; margin: 2.5mm 0 3.5mm; font-size: 8.8pt; break-inside: avoid; }}
.callout.info {{ border-left-color: {BLUE}; background: #EEF4FA; }}
.callout.risk {{ border-left-color: {RED}; background: #FBEDEC; }}
.callout b.t {{ display: block; color: {NAVY}; margin-bottom: 1mm; }}
ul {{ margin: 0 0 3mm; padding-left: 5mm; }} li {{ margin-bottom: 1.2mm; }}
.toc {{ margin-top: 4mm; }} .toc div {{ display: flex; border-bottom: 1px dotted #C9D1DA; padding: 2.4mm 0; font-size: 10.5pt; }}
.toc .n {{ width: 12mm; color: {AMBER}; font-weight: 600; }} .toc .t {{ flex: 1; color: {NAVY}; }}
.toc .d {{ color: {GREY}; font-size: 8.5pt; }}
.flow {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 3mm; margin: 3mm 0 4mm; }}
.step {{ background: white; border: 1px solid #DCE2E9; border-top: 3px solid {BLUE}; padding: 3mm; font-size: 8pt; break-inside: avoid; min-height: 30mm; }}
.step .s {{ font-size: 7pt; color: {AMBER}; font-weight: 700; letter-spacing: 1px; }}
.step b {{ display: block; color: {NAVY}; font-size: 9.2pt; margin: .5mm 0 1mm; }}
.tag {{ display: inline-block; font-size: 7pt; padding: .3mm 2mm; border-radius: 2mm; background: {LIGHT}; color: {NAVY}; font-weight: 600; white-space: nowrap; }}
.tag.ok {{ background: #E3F1E4; color: {GREEN}; }} .tag.warn {{ background: #FCEFD5; color: #8A5A00; }} .tag.no {{ background: #FBE3E1; color: {RED}; }}
.sig {{ margin-top: 12mm; display: grid; grid-template-columns: 1fr 1fr; gap: 15mm; font-size: 8.5pt; color: {GREY}; }}
.sig div {{ border-top: 1px solid #9AA5B1; padding-top: 2mm; }}
"""


def section(no, title, lead, body):
    return f"<section><h2><span class='no'>{no:02d}</span>{title}</h2><p class='lead'>{lead}</p>{body}</section>"


def fig(svg_s, cap, cls="fig"):
    return f"<div class='{cls}'>{svg_s}<div class='cap'>{cap}</div></div>"


def tag(kind, text):
    return f"<span class='tag {kind}'>{text}</span>"


def main():
    met = pd.read_csv(FIN / "metrics.csv")
    m = met.set_index("model")
    rf, xg = m.loc["rf"], m.loc["xgb"]
    ent, cnt = m.loc["threshold_dst_entropy_norm"], m.loc["threshold_n_unique_dst"]
    lab = pd.read_csv(TAB / "label_per_capture.csv")
    dq = pd.read_csv(TAB / "dq_summary.csv", index_col=0)["value"]
    feats = pd.read_parquet(DATA / "features_agg.parquet")
    win = pd.read_parquet(DATA / "windows_labeled.parquet")
    df = win.merge(feats.drop(columns=["n_flows"]), on=["subnet", "w"])
    df = df[df.status.isin(["ok", "ok_weak"])]
    abl = pd.read_csv(CV / "phase9_ablation" / "summary.csv")
    imp = pd.read_csv(CV / "phase9_robustness" / "importance_groups.csv")
    cross = pd.read_csv(CV / "pl11_analysis" / "cross_capture.csv")
    per_rf = pd.read_csv(FIN / "per_run_rf.csv")
    per_xg = pd.read_csv(FIN / "per_run_xgb.csv")
    fpr_kind = pd.read_csv(FIN / "fpr_by_kind_rf.csv")
    cond = pd.read_csv(FIN / "recall_by_condition_rf.csv")
    cm_rf = pd.read_csv(FIN / "confusion_rf.csv", index_col=0).values.tolist()
    cm_xg = pd.read_csv(FIN / "confusion_xgb.csv", index_col=0).values.tolist()

    ok = (lab[lab.status.isin(["ok", "ok_weak"])].groupby(["capture", "subclass"]).windows.sum()
          .unstack(fill_value=0).reindex(["S1", "A", "B"])[["benign", "benign_hard", "focused", "carpet"]])
    excl = int(lab[~lab.status.isin(["ok", "ok_weak"])].windows.sum())
    sessions = ast.literal_eval(dq["rows_per_capture_session"])
    per_cap = {c: sum(v for k, v in sessions.items() if k.startswith(c + "/")) for c in ["S1", "A", "B"]}
    role = {"S1": "Pengembangan", "A": "Pengembangan", "B": "Hold-out"}
    n_tr = int(rf.n_train)
    n_tr_pos = int(rf.n_train_pos)
    th = lambda n: f"{n:,}".replace(",", ".")  # noqa: E731
    today = date.today()
    tgl = f"{today.day} {MONTHS[today.month - 1]} {today.year}"

    cover = f"""<div class='cover'><div class='band'></div><div class='band2'></div><div class='inner'>
      <div class='kicker'>Laporan Akhir · End-to-End</div>
      <h1>Deteksi Serangan<br>Carpet Bombing DDoS<br>Berbasis Machine Learning</h1>
      <div class='sub'>Dari capture jaringan hingga evaluasi hold-out: dataset, rekayasa fitur, konfigurasi model,
      validasi, dan hasil akhir Random Forest dan XGBoost pada level subnet /24.</div>
      <div class='rule'></div></div>
      <div class='meta'><b>Dokumen</b>Laporan Akhir Penelitian Skripsi · Versi 1.0<br>
      <b>Tanggal</b>{tgl}<br>
      <b>Keputusan acuan</b>D32 deklarasi model · D33 run gagal · D34 sumber ekstraksi<br>
      <b>Klasifikasi</b>Untuk keperluan akademik</div></div>"""

    toc_items = [("Ringkasan Eksekutif", "Hasil utama dan keputusan"),
                 ("Latar Belakang & Ruang Lingkup", "Masalah, tujuan, batas"),
                 ("Arsitektur Pipeline", "Alur data end-to-end dan kontrol kebocoran"),
                 ("Profil Dataset", "Volume, kelas, komposisi"),
                 ("Rekayasa Fitur", "45 fitur dan ruang fitur"),
                 ("Konfigurasi Model", "Parameter final yang dideklarasikan"),
                 ("Validasi Pengembangan", "Cross-validation, ablation, importance"),
                 ("Hasil Hold-out", "Kinerja final pada sesi B"),
                 ("Analisis Kesalahan", "Pola alarm palsu dan cakupan kondisi"),
                 ("Tata Kelola & Integritas Data", "Keputusan terdokumentasi dan verifikasi"),
                 ("Keterbatasan & Rekomendasi", "Batas validitas dan langkah lanjut")]
    toc = "<section><h2>Daftar Isi</h2><p class='lead'>Struktur laporan</p><div class='toc'>" + "".join(
        f"<div><span class='n'>{i + 1:02d}</span><span class='t'>{t}</span><span class='d'>{d}</span></div>"
        for i, (t, d) in enumerate(toc_items)) + "</div></section>"

    s1 = section(1, "Ringkasan Eksekutif", "Hasil utama pada data hold-out sesi B yang diuji satu kali.", f"""
      <div class='kpis'>
        <div class='kpi'><div class='l'>Recall</div><div class='v'>{pct(rf.recall)}</div><div class='d'>{int(rf.tp)} dari {int(rf.n_test_pos)} jendela carpet terdeteksi</div></div>
        <div class='kpi'><div class='l'>Precision</div><div class='v'>{pct(rf.precision)}</div><div class='d'>{int(rf.fp)} alarm palsu dari {int(rf.tp + rf.fp)} alarm</div></div>
        <div class='kpi'><div class='l'>False positive rate</div><div class='v'>{pct(rf.fpr)}</div><div class='d'>0% pada trafik benign</div></div>
        <div class='kpi accent'><div class='l'>PR-AUC</div><div class='v'>{rf.pr_auc:.3f}</div><div class='d'>Random Forest, model utama</div></div>
      </div>
      <h3>Temuan kunci</h3>
      <ul>
        <li><b>Model utama (Random Forest) mendeteksi seluruh {int(rf.n_test_pos)} jendela carpet bombing</b> pada sesi B, yang tidak pernah dilihat selama pengembangan, dengan FPR {pct(rf.fpr)}.</li>
        <li><b>Machine learning unggul jelas atas aturan threshold.</b> Aturan entropi tujuan: recall {pct(ent.recall)}, FPR {pct(ent.fpr)}. Aturan jumlah tujuan: recall {pct(cnt.recall)}, FPR {pct(cnt.fpr)}.</li>
        <li><b>Sinyal utama adalah sebaran tujuan</b> (entropi dan konsentrasi trafik per IP). Mengacak grup ini menurunkan PR-AUC sekitar 0,52; fitur flow saja hanya mencapai PR-AUC 0,84.</li>
        <li><b>Seluruh alarm palsu RF berasal dari satu run</b> (B-F06, serangan focused ke 2 target). Trafik benign dan benign berat: nol alarm palsu.</li>
        <li><b>XGBoost (pembanding) setara</b>: recall {pct(xg.recall)}, precision {pct(xg.precision)}, FPR {pct(xg.fpr)}.</li>
      </ul>
      <div class='callout'><b class='t'>Interpretasi yang dianjurkan</b>
      Hasil diperoleh pada testbed PNETLab terkontrol. Carpet bombing di hold-out hanya mencakup UDP pada satu subnet
      (7 run). Interval kepercayaan 95% (bootstrap per run) untuk precision RF adalah {rf.precision_q025:.2f}–{rf.precision_q975:.2f}.
      Recall 100% dibaca sebagai "tidak ada yang terlewat pada kondisi yang diuji", bukan jaminan di jaringan produksi.</div>
      <h3>Keputusan yang dihasilkan</h3>
      {html_table(pd.DataFrame([
          ["Model kandidat produksi", "Random Forest, set fitur agg_flow (45 fitur), ambang 0,5"],
          ["Model pembanding", "XGBoost, set fitur dan protokol evaluasi yang sama"],
          ["Mode operasi alternatif", f"Ambang D27 = {DECL['models']['rf']['d27_threshold']:.3f}: recall diutamakan, FPR {pct(rf.d27_fpr)}"],
      ], columns=["Aspek", "Keputusan"]))}""")

    s2 = section(2, "Latar Belakang & Ruang Lingkup", "Masalah, tujuan, dan batas penelitian.", f"""
      <p><b>Carpet bombing</b> adalah varian DDoS yang menyebarkan trafik serangan ke banyak alamat dalam satu subnet,
      sehingga volume per alamat tetap rendah dan lolos dari deteksi berbasis threshold per host. Penelitian ini membangun
      detektor yang bekerja pada level <b>subnet /24 per jendela waktu 60 detik</b>, sehingga pola sebaran serangan
      dikenali sebagai satu kesatuan.</p>
      <h3>Tujuan</h3>
      <ul><li>Membedakan carpet bombing dari trafik normal <i>dan</i> dari DDoS terfokus (focused) yang menyerang sedikit target.</li>
      <li>Membandingkan Random Forest (model utama) dengan XGBoost (pembanding) serta aturan threshold sederhana.</li>
      <li>Mengukur kinerja secara jujur pada sesi capture terpisah yang tidak digunakan selama pengembangan.</li></ul>
      <h3>Ruang lingkup</h3>
      {html_table(pd.DataFrame([
          ["Lingkungan", "Testbed PNETLab, 2 subnet korban /24 (198.51.100.0/24 dan 203.0.113.0/24)"],
          ["Sesi data", "S1 dan A untuk pengembangan; B sebagai hold-out final"],
          ["Ekstraksi flow", "CICFlowMeter 4.0, flow timeout 120 detik, 84 kolom"],
          ["Unit prediksi", "Satu subnet /24 dalam satu jendela 60 detik"],
          ["Kelas", "Carpet (positif) vs benign, benign berat, focused (negatif)"],
          ["Di luar lingkup", "Trafik produksi nyata; CIC-DDoS2019 dan MAWI (direncanakan sebagai eksperimen terpisah)"],
      ], columns=["Dimensi", "Cakupan"]))}""")

    steps = [("Capture", "tcpdump di PNETLab; serangan dijadwalkan dan dicatat di attack_log."),
             ("Ekstraksi", "CICFlowMeter menghasilkan CSV flow; validator memeriksa cakupan tiap run."),
             ("Kualitas data", "Flow di luar subnet korban dibuang, nilai tak valid dikosongkan."),
             ("Windowing", "Jendela 60 s per subnet /24; paket flow disebar sesuai durasinya."),
             ("Labeling", "Label dari jadwal serangan (subnet + waktu), bukan dari nilai fitur."),
             ("Fitur", "12 fitur agregat sebaran tujuan + 33 statistik flow = 45 fitur."),
             ("Split", "Per run, bukan per jendela. S1+A: 5-fold berkelompok. B: hold-out."),
             ("Evaluasi", "Baseline → tuning → ablation → deklarasi D32 → uji final satu kali.")]
    s3 = section(3, "Arsitektur Pipeline", "Alur end-to-end dari paket jaringan hingga keputusan model.",
                 "<div class='flow'>" + "".join(
                     f"<div class='step'><div class='s'>LANGKAH {i + 1}</div><b>{a}</b>{b}</div>"
                     for i, (a, b) in enumerate(steps)) + "</div>" + """
      <h3>Kontrol anti-kebocoran</h3>
      <ul><li><b>Split per run:</b> semua jendela dari satu run berada di satu sisi split; tidak ada jendela kembar di train dan test.</li>
      <li><b>Hold-out dikunci:</b> sesi B tidak digunakan untuk tuning, seleksi fitur, maupun pemilihan model.</li>
      <li><b>Deklarasi sebelum uji:</b> model, fitur, parameter, dan ambang ditetapkan dalam <code>pl12_declaration.json</code> sebelum hold-out dijalankan; skrip final menolak dijalankan ulang.</li>
      <li><b>Pengecualian ditetapkan lebih dulu:</b> run gagal ditentukan dari validator data mentah, sebelum output model tersedia.</li></ul>
      <div class='callout info'><b class='t'>Mengapa level subnet?</b>Pada carpet bombing, setiap host hanya menerima
      trafik kecil. Sinyalnya baru terlihat bila trafik satu subnet dilihat bersama: banyak tujuan, sebaran merata, entropi tinggi.</div>""")

    dtab = pd.DataFrame([[c, role[c], th(per_cap[c]), *[th(int(v)) for v in r], th(int(r.sum())), pct(r.carpet / r.sum())]
                         for c, r in ok.iterrows()],
                        columns=["Sesi", "Peran", "Flow", "Benign", "Benign berat", "Focused", "Carpet", "Jendela", "% carpet"])
    ok_plot = ok.copy()
    ok_plot.index = [f"{c} · {role[c]}" for c in ok.index]
    s4 = section(4, "Profil Dataset", "Volume flow, jendela, dan komposisi kelas per sesi.", f"""
      <div class='kpis'>
        <div class='kpi'><div class='l'>Flow mentah</div><div class='v'>{f"{int(dq['rows_raw']) / 1e6:.2f}".replace('.', ',')} jt</div><div class='d'>3 sesi capture</div></div>
        <div class='kpi'><div class='l'>Flow bersih</div><div class='v'>{f"{int(dq['rows_out']) / 1e6:.2f}".replace('.', ',')} jt</div><div class='d'>{th(int(dq['rows_dropped_outside_victim']))} dibuang (di luar subnet)</div></div>
        <div class='kpi'><div class='l'>Jendela valid</div><div class='v'>{th(int(ok.values.sum()))}</div><div class='d'>{excl} jendela dikeluarkan</div></div>
        <div class='kpi accent'><div class='l'>Jendela carpet</div><div class='v'>{int(ok.carpet.sum())}</div><div class='d'>{pct(ok.carpet.sum() / ok.values.sum())} dari jendela valid</div></div>
      </div>
      {fig(chart_dataset(ok_plot), "<b>Gambar 1.</b> Komposisi jendela valid per sesi dan subkelas.")}
      {html_table(dtab, num_cols={"Flow", "Benign", "Benign berat", "Focused", "Carpet", "Jendela", "% carpet"}, highlight_row=2)}
      <h3>Definisi subkelas</h3>
      {html_table(pd.DataFrame([
          ["Carpet bombing", "1", "Serangan ke 4–64 host dalam satu /24 (UDP/TCP, sebaran uniform atau skewed)"],
          ["Focused DDoS", "0", "Serangan ke 1–3 host; negatif sulit karena volume tinggi"],
          ["Benign berat", "0", "Trafik normal yang menyentuh banyak host (scan layanan, burst klien)"],
          ["Benign", "0", "Trafik latar normal"],
      ], columns=["Subkelas", "Label", "Deskripsi"]))}""")

    feat_tab = pd.DataFrame([
        ["dst_spread", "dst_entropy, dst_entropy_norm, concentration_ratio, mean/max_pkts_per_dst", "5"],
        ["dst_count", "n_unique_dst, n_src_dst_pairs", "2"],
        ["volume", "total_pkts, total_bytes, n_flows", "3"],
        ["source", "n_unique_src", "1"],
        ["protocol", "udp_ratio", "1"],
        ["flow", "11 kolom CICFlowMeter (durasi, IAT, panjang paket, rate) × mean/std/max", "33"],
    ], columns=["Grup", "Fitur", "Jumlah"])
    s5 = section(5, "Rekayasa Fitur", "Fitur dihitung per subnet per jendela 60 detik.", f"""
      {html_table(feat_tab, num_cols={'Jumlah'})}
      {fig(chart_feature_space(df), "<b>Gambar 2.</b> Carpet bombing menempati wilayah entropi tinggi dengan banyak tujuan; "
           "benign berat dan focused tumpang tindih sebagian, sehingga satu threshold tidak cukup.")}
      <div class='callout info'><b class='t'>Kolom yang sengaja dibuang</b>9 kolom artefak CICFlowMeter (antara lain
      Bwd IAT, Bwd Bulk, SYN Flag Count) dikeluarkan karena merekam artefak alat, bukan perilaku serangan (D19).
      Ablation menunjukkan menambahkannya tidak meningkatkan kinerja.</div>""")

    def ptab(k):
        rows = [[a, str(b)] for a, b in DECL["models"][k]["params"].items()]
        rows += [["ambang utama", str(DECL["main_threshold"])],
                 ["ambang D27", f"{DECL['models'][k]['d27_threshold']:.3f}"], ["random seed", str(DECL["seed"])]]
        return html_table(pd.DataFrame(rows, columns=["Parameter", "Nilai"]), num_cols={"Nilai"})

    s6 = section(6, "Konfigurasi Model", "Konfigurasi final yang dideklarasikan (D32) sebelum uji hold-out.", f"""
      <div class='two'><div><h3>Random Forest {tag('ok', 'UTAMA')}</h3>{ptab('rf')}</div>
      <div><h3>XGBoost {tag('', 'PEMBANDING')}</h3>{ptab('xgb')}</div></div>
      <h3>Proses pemilihan</h3>
      {html_table(pd.DataFrame([
          ["Set fitur", f"{DECL['feature_set']} ({len(DECL['features'])} fitur)", "Ablation 12 set fitur, 5-fold CV (S1+A)"],
          ["Hyperparameter", "Random search fase 8", "PR-AUC rata-rata 5-fold; kompleksitas terendah bila setara"],
          ["Jendela lemah", "Disertakan di training", "Ketahanan terhadap jendela serangan bervolume rendah"],
          ["Ambang", "0,5 + operating point D27", "D27 dari kurva CV untuk prioritas recall"],
          ["Data training final", f"S1 + A, {th(n_tr)} jendela ({n_tr_pos} carpet)", "Dilatih ulang pada seluruh train/val"],
      ], columns=["Komponen", "Pilihan", "Dasar"]))}
      <p>Artefak: <code>models/final_pl12_rf.joblib</code>, <code>models/final_pl12_xgb.joblib</code>,
      <code>models/pl12_declaration.json</code>. Waktu inferensi RF sekitar {rf.ms_per_window:.3f} ms per jendela.</p>""")

    cvt = abl[abl.set == "agg_flow"][["model", "recall_mean", "precision_mean", "fpr_mean", "pr_auc_mean"]].copy()
    cvt["model"] = cvt.model.map({"rf": "Random Forest", "xgb": "XGBoost"})
    for c in cvt.columns[1:]:
        cvt[c] = cvt[c].map(f3)
    cvt.columns = ["Model", "Recall", "Precision", "FPR", "PR-AUC"]
    s7 = section(7, "Validasi Pengembangan", "Cross-validation 5-fold berkelompok per run pada S1+A (set agg_flow).", f"""
      {html_table(cvt, num_cols={'Recall', 'Precision', 'FPR', 'PR-AUC'})}
      <div class='two'><div>{fig(chart_ablation(abl), "<b>Gambar 3.</b> Ablation set fitur. Membuang entropi atau sebaran tujuan menurunkan kinerja paling besar.")}</div>
      <div>{fig(chart_importance(imp), "<b>Gambar 4.</b> Permutation importance per grup. dst_spread mendominasi kedua model.")}</div></div>
      <div class='two'><div>{fig(chart_cross(cross), "<b>Gambar 5.</b> Uji silang antar sesi. XGBoost dari S1 ke A menghasilkan FPR 42%.")}</div>
      <div><div class='callout'><b class='t'>Pelajaran dari uji silang</b>Model yang dilatih pada satu sesi saja
      tidak stabil di sesi lain, terutama XGBoost. Karena itu model final dilatih pada gabungan S1+A, dan
      Random Forest dipilih sebagai model utama karena lebih konservatif terhadap alarm palsu.</div>
      <div class='callout info'><b class='t'>Catatan recall CV</b>Recall CV rata-rata 0,858 dipengaruhi run sesi A
      bertarget sedikit dan bervolume rendah yang sulit dibedakan dari focused. Kondisi ini tidak muncul di hold-out B.</div></div></div>""")

    res = pd.DataFrame([[n, f3(r.recall), f3(r.precision), f3(r.f1), f3(r.fpr), f3(r.pr_auc), f3(r.roc_auc),
                         int(r.tp), int(r.fp), int(r.fn)]
                        for n, r in [("Random Forest", rf), ("XGBoost", xg), ("Aturan entropi", ent),
                                     ("Aturan jumlah tujuan", cnt), ("Selalu negatif", m.loc["all_negative"])]],
                       columns=["Model", "Recall", "Precision", "F1", "FPR", "PR-AUC", "ROC-AUC", "TP", "FP", "FN"])
    s8 = section(8, "Hasil Hold-out", f"Sesi B: {int(rf.n_test)} jendela, {int(rf.n_test_pos)} carpet. Dijalankan satu kali sesuai deklarasi D32.", f"""
      <div class='two'>{fig(chart_confusion('Random Forest (utama)', cm_rf), '', 'cm')}{fig(chart_confusion('XGBoost (pembanding)', cm_xg), '', 'cm')}</div>
      <div class='two' style='grid-template-columns: 2fr 1fr'><div>{fig(chart_holdout_compare(met), "<b>Gambar 6.</b> Model ML vs aturan threshold pada hold-out.")}</div>
      <div>{fig(chart_fpr(met), "<b>Gambar 7.</b> Tingkat alarm palsu.")}</div></div>
      {html_table(res, num_cols={"Recall", "Precision", "F1", "FPR", "PR-AUC", "ROC-AUC", "TP", "FP", "FN"}, highlight_row=0)}
      <h3>Ketidakpastian (bootstrap per run, interval 95%)</h3>
      {html_table(pd.DataFrame([[n, f"{r.recall_q025:.3f} – {r.recall_q975:.3f}", f"{r.precision_q025:.3f} – {r.precision_q975:.3f}",
                                 f"{r.fpr_q025:.3f} – {r.fpr_q975:.3f}"] for n, r in [("Random Forest", rf), ("XGBoost", xg)]],
                               columns=["Model", "Recall", "Precision", "FPR"]))}""")

    ft = fpr_kind.copy()
    ft["subclass"] = ft.subclass.map(SUB_ID)
    ft["fpr"] = ft.fpr.map(pct)
    ft["fpr_d27"] = ft.fpr_d27.map(pct)
    ft.columns = ["Subkelas negatif", "Jendela", "FPR (0,5)", "FPR (D27)"]
    cd = cond[cond.slice.isin(["cond_dst", "cond_vector", "cond_background"])].copy()
    cd["slice"] = cd.slice.map({"cond_dst": "Jumlah target", "cond_vector": "Vektor", "cond_background": "Latar"})
    cd["value"] = cd.value.astype(str).str.replace(".0", "", regex=False)
    cd["recall"] = cd.recall.map(pct)
    cd = cd[["slice", "value", "runs", "windows", "recall"]]
    cd.columns = ["Dimensi", "Nilai", "Run", "Jendela", "Recall RF"]
    s9 = section(9, "Analisis Kesalahan", "Di mana model salah, dan mengapa.", f"""
      {fig(chart_per_run(per_rf, per_xg), "<b>Gambar 8.</b> Probabilitas carpet rata-rata per run pada hold-out. 16 blok benign biasa tidak ditampilkan (semua 0 alarm RF).")}
      <div class='two'><div><h3>Alarm palsu per subkelas (RF)</h3>{html_table(ft, num_cols={'Jendela', 'FPR (0,5)', 'FPR (D27)'})}
      <div class='callout risk'><b class='t'>Pola kesalahan: B-F06</b>Kelima alarm palsu RF berasal dari B-F06, serangan
      focused UDP/53 ke 2 target (5 dari 12 jendela, probabilitas 0,55–0,61). Serangan multi-target kecil berada di
      perbatasan definisi carpet; ini batas operasional model, bukan kesalahan acak.</div></div>
      <div><h3>Recall per kondisi (RF)</h3>{html_table(cd, num_cols={'Run', 'Jendela', 'Recall RF'})}</div></div>""")

    s10 = section(10, "Tata Kelola & Integritas Data", "Keputusan metodologis yang terdokumentasi dan pemeriksaan data.", f"""
      {html_table(pd.DataFrame([
          ["D29", "Run gagal sesi A (A-C04, C08, C10, C11, C12) dikeluarkan", tag('ok', 'Sebelum model')],
          ["D32", "Deklarasi model final: RF utama, XGB pembanding, agg_flow, parameter fase 8, ambang 0,5 + D27", tag('ok', 'Sebelum hold-out')],
          ["D33", "Run gagal sesi B: B-C03, C06, C10, F02, F05 (subnet 2, 0 flow serangan) dan B-F03 (126 dari ±36 ribu paket)", tag('ok', 'Sebelum model')],
          ["D34", "Ekstraksi flow internal dipakai sebagai sumber utama sesi B", tag('ok', 'Diverifikasi')],
      ], columns=["Kode", "Keputusan", "Waktu"]))}
      <h3>Verifikasi silang ekstraksi sesi B</h3>
      {html_table(pd.DataFrame([
          ["Header", "84 kolom", "Identik", tag('ok', 'Cocok')],
          ["Jumlah flow", "2.423.347", "2.423.782 (+0,018%)", tag('ok', 'Setara')],
          ["Total paket forward", "7.472.395", "7.472.387", tag('ok', 'Setara')],
          ["Menit dengan selisih > 2%", "–", "0 dari 461", tag('ok', 'Cocok')],
          ["Flow serangan pada run gagal", "0 / 126", "0 / 126", tag('warn', 'Gagal saat capture')],
      ], columns=["Pemeriksaan", "Ekstraksi internal", "Ekstraksi independen", "Status"]))}
      <div class='callout info'><b class='t'>Integritas pcap</b>Seluruh 92 pcap sesi B valid (14.898.596 paket, 0 dropped).
      Run gagal disebabkan serangan tidak mencapai subnet 2 saat capture, bukan kerusakan file atau ekstraksi.
      Kegagalan memori CICFlowMeter pada 2 pcap terbesar diatasi dengan memecah pcap.</div>""")

    s11 = section(11, "Keterbatasan & Rekomendasi", "Batas validitas hasil dan langkah lanjutan.", f"""
      <h3>Keterbatasan</h3>
      {html_table(pd.DataFrame([
          ["Data testbed", "Pola trafik lebih bersih dari produksi; hasil sempurna belum tentu berulang", tag('no', 'Tinggi')],
          ["Cakupan hold-out", "Carpet di B hanya UDP pada subnet 1; TCP dan subnet 2 tidak teruji", tag('no', 'Tinggi')],
          ["Jumlah run", "30 grup di hold-out; interval precision RF lebar (0,75–1,00)", tag('warn', 'Sedang')],
          ["Granularitas waktu", "Jendela 60 s dan timeout flow 120 s memengaruhi jendela bervolume rendah", tag('warn', 'Sedang')],
          ["Dataset publik", "CIC-DDoS2019 dan MAWI dari proposal belum digunakan dalam hasil ini", tag('warn', 'Sedang')],
      ], columns=["Area", "Keterangan", "Dampak"]))}
      <h3>Rekomendasi</h3>
      {html_table(pd.DataFrame([
          ["1", "Rekam ulang 6 run gagal sesi B sebagai uji tambahan (bukan hold-out baru)", "Jangka pendek"],
          ["2", "Uji eksternal dengan CIC-DDoS2019 terekonstruksi dan MAWI (kerangka sudah ada di synthetic/)", "Jangka pendek"],
          ["3", "Registrasi model di MLflow (parameter, metrik, artefak, commit) dengan alias champion/challenger", "Menengah"],
          ["4", "Serving: CICFlowMeter → agregasi jendela → model → alarm, dikemas dalam Docker", "Menengah"],
          ["5", "Monitoring drift distribusi fitur dan laju alarm palsu, khususnya pola focused multi-target", "Menengah"],
      ], columns=["#", "Tindakan", "Horizon"]))}
      <div class='sig'><div>Disusun oleh<br><br>Peneliti</div><div>Ditinjau oleh<br><br>Dosen Pembimbing</div></div>""")

    html = (f"<!doctype html><html lang='id'><head><meta charset='utf-8'><title>Laporan Akhir Carpet Bombing</title>"
            f"<style>{CSS}</style></head><body>{cover}{toc}{s1}{s2}{s3}{s4}{s5}{s6}{s7}{s8}{s9}{s10}{s11}</body></html>")
    OUT_HTML.write_text(html, encoding="utf-8")

    browser = next((p for p in [shutil.which("chrome"), shutil.which("msedge"),
                                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
                    if p and Path(p).exists()), None)
    if browser is None:
        raise SystemExit(f"No Chrome/Edge found; open {OUT_HTML} and print to PDF.")
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={OUT_PDF}", OUT_HTML.as_uri()], check=True, capture_output=True, timeout=180)
    print(OUT_PDF)


if __name__ == "__main__":
    main()
