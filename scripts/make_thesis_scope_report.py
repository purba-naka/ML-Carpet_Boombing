"""Corporate POC-style end-to-end report for the thesis-scope branch.

Reads existing outputs only (no training; final test is not re-run). Charts are matplotlib SVG embedded in
HTML, printed to PDF with headless Chrome/Edge.
Run: PYTHONPATH=src .venv/Scripts/python.exe scripts/make_thesis_scope_report.py [out_dir]
"""
import io
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports" / "thesis_scope"
CVF, CVM, FIN, OVF, MAW = R / "cv_full", R / "cv_matched", R / "final", R / "overfit", R / "mawi_fair_compare"
DATA = ROOT / "data" / "thesis_scope"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else R
OUT_HTML, OUT_PDF = OUT / "laporan_poc_thesis_scope.html", OUT / "laporan_poc_thesis_scope.pdf"
DECL = json.loads((ROOT / "models" / "thesis_declaration.json").read_text())

NAVY, BLUE, SKY, GREY, LIGHT, RED, AMBER, GREEN = ("#0B2545", "#1F5F99", "#8DB3D9", "#6B7785", "#E8EDF3",
                                                   "#B3261E", "#D98E04", "#2E7D32")
ROLE = {"benign": NAVY, "benign_hard": SKY, "focused": AMBER, "carpet": RED}
ROLE_ID = {"benign": "Benign", "benign_hard": "Benign berat", "focused": "Focused DDoS", "carpet": "Carpet bombing"}
VEC = ["DrDoS_DNS", "DrDoS_LDAP", "DrDoS_NTP", "DrDoS_SSDP", "DrDoS_UDP", "Syn"]
MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#C9D1DA", "axes.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#EEF1F5",
    "grid.linewidth": 0.8, "axes.axisbelow": True, "axes.titleweight": "bold", "axes.titlesize": 9.5,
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
    return "–" if pd.isna(x) else f"{x:.3f}".replace(".", ",")


def pct(x):
    return "–" if pd.isna(x) else f"{100 * x:.1f}%".replace(".", ",")


def th(n):
    return f"{int(n):,}".replace(",", ".")


def html_table(df, num_cols=(), highlight_row=None):
    head = "".join(f"<th class='{'num' if c in num_cols else ''}'>{c}</th>" for c in df.columns)
    rows = []
    for i, r in enumerate(df.itertuples(index=False)):
        tds = "".join(f"<td class='{'num' if c in num_cols else ''}'>{v}</td>" for c, v in zip(df.columns, r))
        rows.append(f"<tr class='{'hl' if highlight_row == i else ''}'>{tds}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def nobar_x(ax):
    ax.grid(axis="x", visible=False)


# ---------------- charts ----------------
def chart_pipeline():
    fig, ax = plt.subplots(figsize=(7.4, 4.1))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 60)
    ax.axis("off")

    def box(x, y, w, h, title, body, color):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2", fc="white",
                                    ec=color, lw=1.3))
        ax.add_patch(FancyBboxPatch((x, y + h - 3.2), w, 3.2, boxstyle="round,pad=0.3,rounding_size=1.2",
                                    fc=color, ec=color, lw=1.3))
        ax.text(x + w / 2, y + h - 1.6, title, ha="center", va="center", color="white", fontsize=7.2,
                weight="bold")
        ax.text(x + w / 2, y + (h - 3.2) / 2, body, ha="center", va="center", color="#1D2733", fontsize=6.2,
                linespacing=1.35)

    def arrow(x1, y1, x2, y2, c=GREY):
        ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", color=c, lw=1.1))

    # row 1: sources
    box(1, 44, 22, 14, "CIC-DDoS2019 (01-12)", "15,8 jt flow · 6 vektor\n186 menit serangan\n22.691 flow benign", BLUE)
    box(26, 44, 22, 14, "PNETLab testbed", "Capture S1, A, B, C\nflow CICFlowMeter\nsubnet /24 nyata", BLUE)
    box(51, 44, 22, 14, "MAWI WIDE (7 hari)", "Trafik backbone nyata\n2.176 window /24\ntanpa label serangan", BLUE)
    box(76, 44, 23, 14, "Harmonisasi skema", "Header V3 → nama 4.0\n0 kolom hilang\ntanpa dedupe parsial", NAVY)
    # row 2: processing
    box(1, 23, 22, 15, "Ingest & split waktu", "Menit serangan per vektor\ntrain | gap | test\n(kronologis, gap 1 mnt)", NAVY)
    box(26, 23, 22, 15, "Rekonstruksi carpet", "Flow → /24 sintetis\nN ∈ {4..128} target\nuniform / skewed\nvolume full | matched", AMBER)
    box(51, 23, 22, 15, "Window & fitur", "Window 60 detik /24\n12 agregat + 33 flow\n= 45 fitur", NAVY)
    box(76, 23, 23, 15, "CV berkelompok", "5 fold per grup\nbaseline · search\nablation · uji silang", NAVY)
    # row 3: model & eval
    box(1, 2, 22, 15, "Deklarasi (DT)", "RF utama, XGB pembanding\nambang 0,5 + FPR≤1%\ndikunci sebelum uji", GREEN)
    box(26, 2, 22, 15, "Uji final (sekali)", "CIC test 296 window\nPNETLab B+C 836 window\nMAWI 2.176 window", RED)
    box(51, 2, 22, 15, "Diagnostik overfit", "learning curve · permutasi\nadversarial · bootstrap\nkalibrasi · LOVO", GREY)
    box(76, 2, 23, 15, "Perbandingan MAWI", "D32 vs thesis-scope\nwindow identik\nalarm per hari", GREY)
    for x in (23.6, 48.6, 73.6):
        arrow(x, 51, x + 2.2, 51)
    def elbow(y_top, y_mid, y_bot):
        ax.plot([87.5, 87.5, 12, 12], [y_top, y_mid, y_mid, y_mid], c=NAVY, lw=1.1)
        arrow(12, y_mid, 12, y_bot, NAVY)

    elbow(43.4, 41, 38.6)
    for x in (23.6, 48.6, 73.6):
        arrow(x, 30, x + 2.2, 30)
    elbow(22.4, 20, 17.6)
    for x in (23.6, 48.6, 73.6):
        arrow(x, 9, x + 2.2, 9)
    return svg(fig)


def chart_cic_vectors(vec):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.5), gridspec_kw={"width_ratios": [1.5, 1]})
    ax = axes[0]
    y = np.arange(len(VEC))
    ax.barh(y + 0.2, [vec[v][0] / 1e6 for v in VEC], 0.38, color=RED, label="Flow serangan (juta)")
    ax2 = ax.twiny()
    ax2.barh(y - 0.2, [vec[v][1] / 1e3 for v in VEC], 0.38, color=NAVY, label="Flow benign (ribu)")
    ax2.spines["top"].set_visible(True)
    ax2.grid(False)
    ax.set_yticks(y, VEC, fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlabel("Flow serangan (juta)", color=RED)
    ax2.set_xlabel("Flow benign (ribu)", color=NAVY)
    ax.set_title("A. Flow per vektor (timpang ~700:1)", pad=24)
    ax = axes[1]
    mins = {"DrDoS_DNS": 32, "DrDoS_LDAP": 11, "DrDoS_NTP": 95, "DrDoS_SSDP": 14, "DrDoS_UDP": 29, "Syn": 5}
    ax.bar(range(6), [mins[v] for v in VEC], color=BLUE, width=0.6)
    for i, v in enumerate(VEC):
        ax.text(i, mins[v] + 2, mins[v], ha="center", fontsize=7.5)
    ax.set_xticks(range(6), [v.replace("DrDoS_", "") for v in VEC], fontsize=7.5)
    ax.set_title("B. Menit serangan (total 186)")
    nobar_x(ax)
    fig.tight_layout()
    return svg(fig)


def chart_split(plan):
    fig, ax = plt.subplots(figsize=(7.2, 2.2))
    left = np.zeros(6)
    for part, c in [("train", BLUE), ("gap", "#C9D1DA"), ("test", RED)]:
        vals = np.array([plan[part][v] for v in VEC])
        ax.barh(VEC, vals, left=left, color=c, label={"train": "Train/val (CV)", "gap": "Gap 1 menit (dibuang)",
                                                       "test": "Uji final"}[part], height=0.6)
        for i, (l, v) in enumerate(zip(left, vals)):
            if v >= 3:
                ax.text(l + v / 2, i, v, ha="center", va="center", color="white", fontsize=7)
        left += vals
    ax.invert_yaxis()
    ax.set_xlabel("Menit serangan (urut waktu, kiri = awal)")
    ax.legend(ncol=3, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.35))
    ax.grid(axis="y", visible=False)
    return svg(fig)


def chart_windows(w, pn):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.5), gridspec_kw={"width_ratios": [1, 1.2]})
    ax = axes[0]
    tab = w.groupby(["partition", "role"]).size().unstack(fill_value=0).reindex(["train", "test"])
    left = np.zeros(2)
    for r in ["benign", "benign_hard", "focused", "carpet"]:
        ax.barh(["CIC train/val", "CIC uji"], tab[r].values, left=left, color=ROLE[r], label=ROLE_ID[r], height=0.55)
        left += tab[r].values
    for i, t in enumerate(left):
        ax.text(t + 15, i, th(t), va="center", fontsize=7.5, weight="bold", color=NAVY)
    ax.invert_yaxis()
    ax.set_title("A. Window CIC terekonstruksi")
    ax.legend(fontsize=6.8, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.15))
    ax.grid(axis="y", visible=False)
    ax = axes[1]
    t = pn.groupby(["partition", "capture"]).size().unstack(fill_value=0)
    order = [p for p in ["trainval", "bg_reserved", "holdout"] if p in t.index]
    t = t.reindex(order)
    left = np.zeros(len(t))
    for cap, c in zip(t.columns, [NAVY, BLUE, AMBER, RED, SKY]):
        ax.barh(t.index, t[cap].values, left=left, color=c, label=cap, height=0.55)
        left += t[cap].values
    for i, v in enumerate(left):
        ax.text(v + 15, i, th(v), va="center", fontsize=7.5, weight="bold", color=NAVY)
    names = {"trainval": "Train/val", "bg_reserved": "Latar rekon.", "holdout": "Uji (B+C)"}
    ax.set_yticks(range(len(t)), [names[o] for o in order], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_title("B. Window PNETLab per capture")
    ax.legend(fontsize=7, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.15))
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    return svg(fig)


def chart_design(w):
    pos = w[w.label == 1]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    ns = sorted(pos.design_n.unique())
    x = np.arange(len(ns))
    for k, (sp, c) in enumerate([("uniform", NAVY), ("skewed", AMBER)]):
        cnt = [((pos.design_n == n) & (pos.design_spread == sp)).sum() for n in ns]
        ax.bar(x + (k - 0.5) * 0.38, cnt, 0.36, color=c, label=sp)
    ax.set_xticks(x, [int(n) for n in ns])
    ax.set_xlabel("Jumlah IP tujuan dalam /24 (N)")
    ax.set_ylabel("Window carpet")
    ax.set_title("A. Grid desain carpet (seimbang)")
    ax.set_ylim(0, 68)
    ax.legend(fontsize=7.5, ncol=2, loc="upper right")
    nobar_x(ax)
    ax = axes[1]
    for r in ["benign", "benign_hard", "focused", "carpet"]:
        s = w[w.role == r]
        ax.scatter(s.n_unique_dst.clip(lower=1), s.dst_entropy_norm, s=5, alpha=0.5, c=ROLE[r], lw=0,
                   label=ROLE_ID[r])
    ax.set_xscale("log")
    ax.set_xlabel("IP tujuan unik (log)")
    ax.set_ylabel("Entropi tujuan ternormalisasi")
    ax.set_title("B. Ruang fitur utama")
    ax.legend(fontsize=6.5, markerscale=2.5, loc="lower right")
    fig.tight_layout()
    return svg(fig)


def chart_baselines(base, abl):
    rows = [("Selalu negatif", base.loc["all_negative"], GREY),
            ("Aturan jml tujuan", base.loc["threshold_n_unique_dst"], SKY),
            ("Aturan entropi", base.loc["threshold_dst_entropy_norm"], AMBER),
            ("RF (agg_flow)", abl.loc[("rf", "agg_flow")], NAVY),
            ("XGB (agg_flow)", abl.loc[("xgb", "agg_flow")], BLUE)]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.4))
    for ax, (m, t) in zip(axes, [("pr_auc_mean", "A. PR-AUC CV (5 fold)"), ("fpr_mean", "B. FPR CV")]):
        vals = [r[m] for _, r, _ in rows]
        ax.barh([n for n, _, _ in rows], vals, color=[c for *_, c in rows], height=0.6,
                xerr=[r[m.replace("mean", "std")] for _, r, _ in rows], error_kw={"lw": 0.8, "ecolor": GREY})
        for i, v in enumerate(vals):
            ax.text(v + 0.02, i, f3(v), va="center", fontsize=7.2)
        ax.set_title(t)
        ax.set_xlim(0, 1.15 if "pr" in m else 0.4)
        ax.tick_params(axis="y", labelsize=7.5)
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
    axes[1].set_yticks([])
    fig.tight_layout()
    return svg(fig)


def chart_search(srf, sxg, chosen):
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    ax.scatter(srf.complexity, srf.pr_auc_mean, s=16, c=NAVY, alpha=0.7, label="RF (setting acak)", lw=0)
    ax.scatter(sxg.complexity, sxg.pr_auc_mean, s=16, c=AMBER, alpha=0.7, label="XGB (setting acak)", lw=0)
    ax.axhline(chosen["rf"]["default_pr_auc"], c=NAVY, ls="--", lw=1, label="RF default (dipilih)")
    ax.axhline(chosen["xgb"]["picked_pr_auc"], c=AMBER, ls=":", lw=1.2, label="XGB terpilih")
    ax.set_xscale("log")
    ax.set_xlabel("Kompleksitas (≈ jumlah pohon × kedalaman, log)")
    ax.set_ylabel("PR-AUC CV")
    ax.legend(fontsize=7, ncol=2, loc="lower right")
    return svg(fig)


def chart_ablation(abl):
    sets = ["agg_flow", "agg", "agg_flow_no_volume", "agg_flow_no_src", "agg_flow_no_dst_count",
            "agg_flow_no_dst_count_no_volume", "agg_flow_no_entropy", "flow"]
    lab = ["agg + flow (dipakai)", "agg saja", "tanpa volume", "tanpa sumber", "tanpa n_unique_dst",
           "tanpa n_unique_dst & volume", "tanpa entropi", "flow saja"]
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    y = np.arange(len(sets))
    for k, (m, c) in enumerate([("rf", NAVY), ("xgb", SKY)]):
        vals = [abl.loc[(m, s), "pr_auc_mean"] for s in sets]
        ax.barh(y + (k - 0.5) * 0.38, vals, 0.36, color=c, label=m.upper())
        if m == "rf":
            for i, v in enumerate(vals):
                ax.text(v + 0.003, i - 0.19, f3(v), va="center", fontsize=6.8)
    ax.set_yticks(y, lab, fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlim(0.70, 1.02)
    ax.set_xlabel("PR-AUC CV")
    ax.legend(fontsize=7.5, loc="lower right")
    ax.grid(axis="y", visible=False)
    return svg(fig)


def chart_cross(cf, cm):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.4), sharey=True)
    for ax, (df, t) in zip(axes, [(cf, "A. Volume full"), (cm, "B. Volume matched")]):
        lab = [f"{a.upper()[:3]}→{b.upper()[:3]}\n{m.upper()}" for a, b, m in zip(df.train, df.test, df.model)]
        x = np.arange(len(df))
        ax.bar(x - 0.2, df.recall, 0.38, color=NAVY, label="Recall")
        ax.bar(x + 0.2, df.fpr, 0.38, color=RED, label="FPR")
        for i, (r, f) in enumerate(zip(df.recall, df.fpr)):
            ax.text(i - 0.2, r + 0.02, f"{r:.2f}", ha="center", fontsize=6.5)
            ax.text(i + 0.2, f + 0.02, f"{f:.2f}", ha="center", fontsize=6.5)
        ax.set_xticks(x, lab, fontsize=7)
        ax.set_ylim(0, 1.1)
        ax.set_title(t)
        nobar_x(ax)
    axes[0].legend(fontsize=7.5, loc="upper right")
    fig.tight_layout()
    return svg(fig)


def chart_confusion(name, r):
    cm = [[int(r.tn), int(r.fp)], [int(r.fn), int(r.tp)]]
    fig, ax = plt.subplots(figsize=(2.6, 2.3))
    ax.imshow([[1, 0], [0, 1]], cmap=matplotlib.colors.ListedColormap([LIGHT, NAVY]))
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{cm[i][j]}", ha="center", va="center", fontsize=14, weight="bold",
                    color="white" if i == j else (RED if cm[i][j] else GREY))
    ax.set_xticks([0, 1], ["Prediksi\nnormal", "Prediksi\ncarpet"], fontsize=7)
    ax.set_yticks([0, 1], ["Aktual\nnormal", "Aktual\ncarpet"], fontsize=7)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(name, fontsize=8.5)
    return svg(fig)


def chart_final_bars(met):
    m = met[(met.threshold == "0.5") & (met.test != "mawi")]
    combos = [("full", "rf", NAVY, "RF full (utama)"), ("full", "xgb", BLUE, "XGB full"),
              ("matched", "rf", AMBER, "RF matched"), ("matched", "xgb", SKY, "XGB matched")]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6), sharey=True)
    metrics = [("recall", "Recall"), ("precision", "Precision"), ("pr_auc", "PR-AUC"), ("fpr", "FPR")]
    for ax, (test, t) in zip(axes, [("test_cic", "A. CIC uji (296 window)"), ("test_pnet", "B. PNETLab B+C (836)")]):
        for k, (v, mo, c, l) in enumerate(combos):
            r = m[(m.variant == v) & (m.model == mo) & (m.test == test)].iloc[0]
            ax.bar(np.arange(4) + (k - 1.5) * 0.2, [r[x] for x, _ in metrics], 0.19, color=c, label=l)
        ax.set_xticks(range(4), [n for _, n in metrics])
        ax.set_ylim(0, 1.1)
        ax.set_title(t)
        nobar_x(ax)
    axes[0].legend(fontsize=7, ncol=4, loc="upper left", bbox_to_anchor=(0, 1.28))
    fig.tight_layout()
    return svg(fig)


def chart_breakdown(bd):
    b = bd[(bd.variant == "full") & (bd.test == "test_cic") & (bd.label == 1)]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.5), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    d = b[b.by == "design_n"].copy()
    d["value"] = d.value.astype(float).astype(int)
    for k, (mo, c) in enumerate([("rf", NAVY), ("xgb", SKY)]):
        s = d[d.model == mo].sort_values("value")
        ax.plot(range(len(s)), s.flagged / s.n, marker="o", color=c, label=mo.upper(), lw=1.5, ms=4)
    ax.set_xticks(range(len(s)), s.value)
    ax.set_ylim(0.5, 1.03)
    ax.set_xlabel("Jumlah target N")
    ax.set_title("A. Recall CIC uji per N")
    ax.legend(fontsize=7.5)
    ax = axes[1]
    v = b[(b.by == "vector") & (b.model == "rf")].set_index("value").reindex(VEC)
    ax.bar(range(6), v.flagged / v.n, color=[RED if x < 0.95 else NAVY for x in v.flagged / v.n], width=0.6)
    for i, (f, n) in enumerate(zip(v.flagged, v.n)):
        ax.text(i, f / n + 0.01, f"{int(f)}/{int(n)}", ha="center", fontsize=6.8)
    ax.set_xticks(range(6), [x.replace("DrDoS_", "") for x in VEC], fontsize=7.5)
    ax.set_ylim(0.5, 1.08)
    ax.set_title("B. Recall RF per vektor")
    nobar_x(ax)
    fig.tight_layout()
    return svg(fig)


def chart_proba(pred, thr_low):
    p = pred[(pred.variant == "full") & (pred.model == "rf")]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.3), sharey=False)
    bins = np.linspace(0, 1, 26)
    for ax, (t, title) in zip(axes, [("test_cic", "A. CIC uji"), ("test_pnet", "B. PNETLab B+C"),
                                     ("mawi", "C. MAWI (tanpa label)")]):
        s = p[p.test == t]
        if t == "mawi":
            ax.hist(s.proba, bins=bins, color=GREY)
        else:
            ax.hist(s[s.label == 0].proba, bins=bins, color=NAVY, alpha=0.85, label="Normal")
            ax.hist(s[s.label == 1].proba, bins=bins, color=RED, alpha=0.75, label="Carpet")
        ax.axvline(0.5, c=AMBER, ls="--", lw=1)
        ax.axvline(thr_low, c=GREEN, ls=":", lw=1)
        ax.set_yscale("log")
        ax.set_title(title)
        ax.set_xlabel("Probabilitas carpet (RF)")
    axes[0].legend(fontsize=7)
    fig.tight_layout()
    return svg(fig)


def chart_importance(imp):
    t = imp.sort_values("permutation_pr_auc", ascending=False).head(12).iloc[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    flow = [("__" in f) for f in t.feature]
    for ax, (col, title) in zip(axes, [("impurity", "A. Impurity (Gini)"),
                                       ("permutation_pr_auc", "B. Permutation (ΔPR-AUC, CIC uji)")]):
        ax.barh(t.feature, t[col], color=[SKY if f else NAVY for f in flow], height=0.6)
        ax.set_title(title)
        ax.grid(axis="y", visible=False)
    axes[0].tick_params(axis="y", labelsize=7)
    fig.tight_layout()
    return svg(fig)


def chart_overfit(lc, cx, perm, pjs):
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.4))
    ax = axes[0]
    for mo, c in [("rf", NAVY), ("xgb", AMBER)]:
        s = lc[lc.model == mo]
        ax.plot(s.train_share, s.train_pr_auc, c=c, ls="--", lw=1)
        ax.plot(s.train_share, s.cv_pr_auc, c=c, marker="o", ms=3, lw=1.4, label=f"{mo.upper()} CV")
    ax.set_xlabel("Porsi data latih")
    ax.set_title("A. Learning curve (PR-AUC)")
    ax.legend(fontsize=6.8)
    ax = axes[1]
    s = cx[(cx.model == "rf") & (cx.param == "max_depth")].copy()
    s["value"] = pd.to_numeric(s.value, errors="coerce").fillna(s.value.astype(str).map(lambda v: 40))
    ax.plot(range(len(s)), s.train_pr_auc, c=NAVY, ls="--", lw=1, label="Train")
    ax.plot(range(len(s)), s.cv_pr_auc, c=NAVY, marker="o", ms=3, label="CV")
    ax.set_xticks(range(len(s)), [str(v) if v != 40 else "∞" for v in s.value], fontsize=6.5)
    ax.set_xlabel("RF max_depth")
    ax.set_title("B. Kompleksitas")
    ax.legend(fontsize=6.8)
    ax = axes[2]
    ax.hist(perm.cv_pr_auc, bins=12, color=GREY, label="Label diacak")
    ax.axvline(pjs["real"], c=RED, lw=1.5, label=f"Nyata {pjs['real']:.3f}")
    ax.set_xlabel("PR-AUC CV")
    ax.set_title(f"C. Permutasi (p = {pjs['p_value']:.3f})")
    ax.legend(fontsize=6.8)
    fig.tight_layout()
    return svg(fig)


def chart_schemes(sc, boot):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.4), gridspec_kw={"width_ratios": [1.2, 1]})
    ax = axes[0]
    schemes = list(dict.fromkeys(sc.scheme))
    for k, (mo, c) in enumerate([("rf", NAVY), ("xgb", SKY)]):
        v = [sc[(sc.scheme == s) & (sc.model == mo)].cv_recall.iloc[0] for s in schemes]
        ax.bar(np.arange(len(schemes)) + (k - 0.5) * 0.38, v, 0.36, color=c, label=mo.upper())
    ax.set_xticks(range(len(schemes)), ["Berkelompok\n(dipakai)", "Acak window\n(versi PDF)", "Leave-one-\nvector out"],
                  fontsize=7)
    ax.set_ylim(0.7, 1.02)
    ax.set_title("A. Recall CV per skema split")
    ax.legend(fontsize=7)
    nobar_x(ax)
    ax = axes[1]
    b = boot.reset_index(drop=True)
    for i, r in b.iterrows():
        ax.plot([r.recall_q025, r.recall_q975], [i, i], c=NAVY if r.model == "rf" else AMBER, lw=3)
        ax.plot(r.recall_q50, i, "o", c="white", mec=NAVY, ms=4)
    ax.set_yticks(range(len(b)), [f"{m.upper()} · {t.replace('test_', '')} (n={n})" for m, t, n in
                                  zip(b.model, b.test, b.n_runs)], fontsize=7)
    ax.set_xlim(0.85, 1.01)
    ax.set_title("B. Bootstrap recall 95%")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    return svg(fig)


def chart_mawi(day, ov):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.5), gridspec_kw={"width_ratios": [1.7, 1]})
    ax = axes[0]
    x = np.arange(len(day))
    ax.bar(x - 0.2, day.d32_rf * 100, 0.38, color=GREY, label="D32 RF (PNETLab saja)")
    ax.bar(x + 0.2, day.thesis_rf * 100, 0.38, color=NAVY, label="Thesis-scope RF")
    ax.set_xticks(x, [f"{str(t)[6:8]}/{str(t)[4:6]}/{str(t)[2:4]}" for t in day.trace], fontsize=7)
    ax.set_ylabel("Window beralarm (%)")
    ax.set_title("A. Laju alarm MAWI per hari")
    ax.set_ylim(0, 68)
    ax.legend(fontsize=7, ncol=2, loc="upper left")
    nobar_x(ax)
    ax = axes[1]
    keys = [("both", "Keduanya", RED), ("only_d32", "Hanya D32", GREY), ("only_thesis", "Hanya baru", NAVY),
            ("neither", "Tidak ada", LIGHT)]
    ax.pie([ov[k] for k, _, _ in keys], labels=[f"{l}\n{ov[k]}" for k, l, _ in keys], colors=[c for *_, c in keys],
           textprops={"fontsize": 7}, startangle=90, wedgeprops={"width": 0.45, "edgecolor": "white"})
    ax.set_title("B. Irisan alarm (2.176 window)")
    fig.tight_layout()
    return svg(fig)


# ---------------- html ----------------
CSS = f"""
@page {{ size: A4; margin: 20mm 18mm 18mm 18mm;
  @bottom-left {{ content: "Deteksi Carpet Bombing DDoS  ·  POC Thesis-Scope"; font: 7.5pt 'Segoe UI', Arial; color: {GREY}; }}
  @bottom-right {{ content: "Halaman " counter(page) " / " counter(pages); font: 7.5pt 'Segoe UI', Arial; color: {GREY}; }}
  @top-right {{ content: "UNTUK KEPERLUAN AKADEMIK"; font: 7pt 'Segoe UI', Arial; letter-spacing: 1.5px; color: {GREY}; }} }}
@page cover {{ margin: 0; @bottom-left {{ content: none; }} @bottom-right {{ content: none; }} @top-right {{ content: none; }} }}
* {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{ font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; color: #1D2733; font-size: 9.3pt; line-height: 1.5; margin: 0; }}
code {{ font-family: Consolas, monospace; font-size: 8.2pt; background: {LIGHT}; padding: 0 1mm; }}
th code {{ background: {BLUE}; color: #fff; }}
.cover {{ page: cover; height: 297mm; width: 210mm; background: {NAVY}; color: white; position: relative; overflow: hidden; }}
.cover .band {{ position: absolute; right: -60mm; top: -40mm; width: 190mm; height: 190mm; border-radius: 50%; background: {BLUE}; opacity: .35; }}
.cover .band2 {{ position: absolute; right: 20mm; top: 60mm; width: 90mm; height: 90mm; border-radius: 50%; border: 1.5px solid {SKY}; opacity: .5; }}
.cover .inner {{ position: absolute; left: 22mm; right: 22mm; top: 95mm; }}
.cover .kicker {{ font-size: 9pt; letter-spacing: 3px; text-transform: uppercase; color: {SKY}; }}
.cover h1 {{ font-size: 30pt; line-height: 1.12; margin: 6mm 0 5mm; font-weight: 600; }}
.cover .sub {{ font-size: 11.5pt; color: #D7E3F0; max-width: 150mm; }}
.cover .rule {{ width: 30mm; height: 3px; background: {AMBER}; margin: 10mm 0 6mm; }}
.cover .meta {{ position: absolute; left: 22mm; bottom: 22mm; font-size: 8.5pt; color: #B9CBE0; line-height: 1.8; }}
.cover .meta b {{ color: white; font-weight: 600; display: inline-block; width: 34mm; }}
section {{ break-before: page; }}
h2 {{ font-size: 17pt; color: {NAVY}; margin: 0 0 1mm; font-weight: 600; }}
h2 .no {{ color: {AMBER}; margin-right: 3mm; }}
.lead {{ color: {GREY}; font-size: 10pt; margin: 0 0 4mm; border-bottom: 1px solid #DCE2E9; padding-bottom: 3mm; }}
h3 {{ font-size: 9.3pt; color: {BLUE}; margin: 4mm 0 2mm; text-transform: uppercase; letter-spacing: .6px; break-after: avoid; }}
p {{ margin: 0 0 2.5mm; text-align: justify; }}
.kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 3mm; margin: 3mm 0 4mm; }}
.kpi {{ background: {LIGHT}; border-top: 3px solid {NAVY}; padding: 3mm 3.5mm; }}
.kpi.accent {{ border-top-color: {AMBER}; }} .kpi.bad {{ border-top-color: {RED}; }}
.kpi .v {{ font-size: 18pt; font-weight: 600; color: {NAVY}; line-height: 1.15; }}
.kpi .l {{ font-size: 7.3pt; color: {GREY}; text-transform: uppercase; letter-spacing: .5px; }}
.kpi .d {{ font-size: 7.5pt; color: #3A4654; margin-top: 1mm; }}
table {{ width: 100%; border-collapse: collapse; font-size: 8.1pt; margin: 1.5mm 0 3.5mm; break-inside: avoid; }}
th {{ background: {NAVY}; color: white; font-weight: 600; text-align: left; padding: 1.6mm 2.2mm; }}
td {{ padding: 1.3mm 2.2mm; border-bottom: 1px solid #E3E8EE; vertical-align: top; }}
tbody tr:nth-child(even) td {{ background: #F7F9FB; }}
tr.hl td {{ background: #FFF4DC !important; font-weight: 600; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6mm; align-items: start; }}
.three {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 3mm; }}
.fig {{ margin: 1mm 0 3mm; break-inside: avoid; }}
.fig svg {{ width: 100%; height: auto; }}
.cm svg {{ width: 80%; height: auto; display: block; margin: 0 auto; }}
.cap {{ font-size: 7.5pt; color: {GREY}; margin-top: 1mm; }}
.cap b {{ color: {NAVY}; }}
.callout {{ border-left: 3px solid {AMBER}; background: #FFF8EA; padding: 2.5mm 4mm; margin: 2.5mm 0 3.5mm; font-size: 8.7pt; break-inside: avoid; }}
.callout.info {{ border-left-color: {BLUE}; background: #EEF4FA; }}
.callout.risk {{ border-left-color: {RED}; background: #FBEDEC; }}
.callout.ok {{ border-left-color: {GREEN}; background: #EDF6EE; }}
.callout b.t {{ display: block; color: {NAVY}; margin-bottom: 1mm; }}
ul {{ margin: 0 0 3mm; padding-left: 5mm; }} li {{ margin-bottom: 1.2mm; }}
.toc {{ margin-top: 4mm; }} .toc div {{ display: flex; border-bottom: 1px dotted #C9D1DA; padding: 2.2mm 0; font-size: 10.3pt; }}
.toc .n {{ width: 12mm; color: {AMBER}; font-weight: 600; }} .toc .t {{ flex: 1; color: {NAVY}; }}
.toc .d {{ color: {GREY}; font-size: 8.5pt; }}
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
    met = pd.read_csv(FIN / "metrics.csv", dtype={"threshold": str})
    bd = pd.read_csv(FIN / "breakdown.csv")
    pred = pd.read_parquet(FIN / "predictions.parquet")
    imp = pd.read_csv(FIN / "importance_test_cic_rf.csv")
    base = pd.read_csv(CVF / "baselines.csv").set_index("model")
    abl = pd.read_csv(CVF / "ablation.csv").set_index(["model", "set"])
    srf, sxg = pd.read_csv(CVF / "search_rf.csv"), pd.read_csv(CVF / "search_xgb.csv")
    extra = pd.read_csv(CVF / "extra.csv").set_index(["model", "variant"])
    chosen = json.loads((CVF / "chosen_params.json").read_text())
    crf, crm = pd.read_csv(CVF / "cross_source.csv"), pd.read_csv(CVM / "cross_source.csv")
    ingest = json.loads((R / "cic_ingest.json").read_text())
    vec = {k: (v["attack"], v["benign"]) for k, v in ingest["vectors"].items()}
    plan = json.loads((R / "recon_full.json").read_text())["plan"]
    w = pd.read_parquet(DATA / "recon_full" / "windows.parquet")
    pn = pd.read_parquet(DATA / "pnet_split.parquet")
    gap = pd.read_csv(OVF / "t1_gap.csv")
    lc, cx = pd.read_csv(OVF / "t2_learning_curve.csv"), pd.read_csv(OVF / "t3_complexity.csv")
    perm, pjs = pd.read_csv(OVF / "t4_permutation.csv"), json.loads((OVF / "permutation_p.json").read_text())
    sc, adv = pd.read_csv(OVF / "t5_split_schemes.csv"), pd.read_csv(OVF / "t6_adversarial.csv")
    cal, boot = pd.read_csv(OVF / "t7_calibration.csv"), pd.read_csv(OVF / "t9_bootstrap.csv")
    alarm = pd.read_csv(MAW / "alarm_rates.csv")
    day = pd.read_csv(MAW / "rf_alarm_rate_per_day.csv")
    ov = json.loads((MAW / "rf_overlap.json").read_text())

    def M(v, mo, t, thr="0.5"):
        return met[(met.variant == v) & (met.model == mo) & (met.test == t) & (met.threshold == thr)].iloc[0]

    rc, rp, rm = M("full", "rf", "test_cic"), M("full", "rf", "test_pnet"), M("full", "rf", "mawi")
    rml = M("full", "rf", "mawi", "low_fpr")
    thr_low = DECL["variants"]["full"]["rf"]["low_fpr_threshold"]
    d32 = alarm[(alarm.model == "rf") & (alarm.threshold == "0.5") & alarm.model_set.str.startswith("D32")].iloc[0]
    today = date.today()
    tgl = f"{today.day} {MONTHS[today.month - 1]} {today.year}"
    n_feat = len(DECL["features"])

    cover = f"""<div class='cover'><div class='band'></div><div class='band2'></div><div class='inner'>
      <div class='kicker'>Proof of Concept · Laporan End-to-End</div>
      <h1>Deteksi Carpet Bombing DDoS<br>pada Level Subnet /24<br>CIC-DDoS2019 · PNETLab · MAWI</h1>
      <div class='sub'>Implementasi rancangan Bab 3 proposal: ingest dataset publik, rekonstruksi carpet bombing,
      validasi berkelompok, uji final satu kali, diagnostik overfit, dan uji lapangan pada trafik backbone nyata.
      Random Forest sebagai model utama, XGBoost sebagai pembanding.</div>
      <div class='rule'></div></div>
      <div class='meta'><b>Dokumen</b>Laporan POC Thesis-Scope · Versi 1.0<br>
      <b>Tanggal</b>{tgl}<br>
      <b>Branch</b>thesis-scope · keputusan DT1–DT19<br>
      <b>Deklarasi</b>models/thesis_declaration.json ({DECL['date']})<br>
      <b>Klasifikasi</b>Untuk keperluan akademik</div></div>"""

    toc_items = [("Ringkasan Eksekutif", "KPI, temuan, keputusan"),
                 ("Konteks & Ruang Lingkup", "Masalah, tujuan, kriteria sukses"),
                 ("Arsitektur Pipeline End-to-End", "Alur data dan kontrol kebocoran"),
                 ("Data Sumber", "CIC-DDoS2019, PNETLab, MAWI"),
                 ("Rekonstruksi Carpet & Fitur", "Desain grid, split waktu, 45 fitur"),
                 ("Pengembangan Model", "Baseline, tuning, ablation, uji silang"),
                 ("Hasil Uji Final", "CIC, PNETLab B+C, MAWI"),
                 ("Analisis Kesalahan & Interpretasi", "Per N, per vektor, importance"),
                 ("Diagnostik Overfit", "Gap, learning curve, permutasi, bootstrap"),
                 ("Uji Lapangan MAWI", "Perbandingan adil dengan model D32"),
                 ("Tata Kelola & Deviasi", "Keputusan DT dan selisih dari proposal"),
                 ("Risiko, Keterbatasan & Rekomendasi", "Batas validitas dan langkah lanjut"),
                 ("Lampiran", "Artefak dan reprodusibilitas")]
    toc = "<section><h2>Daftar Isi</h2><p class='lead'>Struktur laporan</p><div class='toc'>" + "".join(
        f"<div><span class='n'>{i + 1:02d}</span><span class='t'>{t}</span><span class='d'>{d}</span></div>"
        for i, (t, d) in enumerate(toc_items)) + "</div></section>"

    s1 = section(1, "Ringkasan Eksekutif", "Hasil uji final yang dijalankan satu kali setelah deklarasi model.", f"""
      <div class='kpis'>
        <div class='kpi'><div class='l'>Recall CIC uji</div><div class='v'>{pct(rc.recall)}</div><div class='d'>{int(rc.tp)} dari {int(rc.n_pos)} window carpet</div></div>
        <div class='kpi'><div class='l'>Recall PNETLab B+C</div><div class='v'>{pct(rp.recall)}</div><div class='d'>{int(rp.tp)}/{int(rp.n_pos)} · FPR {pct(rp.fpr)}</div></div>
        <div class='kpi accent'><div class='l'>PR-AUC CIC uji</div><div class='v'>{f3(rc.pr_auc)}</div><div class='d'>FPR {pct(rc.fpr)} · precision {pct(rc.precision)}</div></div>
        <div class='kpi bad'><div class='l'>Alarm MAWI</div><div class='v'>{pct(rm.fpr)}</div><div class='d'>{pct(rml.fpr)} pada ambang FPR≤1% · D32 {pct(d32.alarm_rate_windows)}</div></div>
      </div>
      <h3>Temuan utama</h3>
      <ul>
        <li><b>Rancangan Bab 3 terimplementasi penuh</b>: CIC-DDoS2019 dipakai sebagai sumber serangan, PNETLab sebagai
        validasi testbed, MAWI sebagai trafik nyata. Random Forest {f3(rc.pr_auc)} PR-AUC pada CIC uji dan
        {f3(rp.pr_auc)} pada PNETLab B+C.</li>
        <li><b>Tidak ada overfit di dalam domain</b>: gap train–CV kecil, permutasi label p = {pjs['p_value']:.3f},
        CV acak versi PDF (recall {f3(extra.loc[('rf', 'random_split_pdf'), 'recall_mean'])}) terbukti optimis dibanding split berkelompok.</li>
        <li><b>Sinyal inti adalah sebaran tujuan</b>: membuang entropi tujuan menurunkan PR-AUC CV dari
        {f3(abl.loc[('rf', 'agg_flow'), 'pr_auc_mean'])} ke {f3(abl.loc[('rf', 'agg_flow_no_entropy'), 'pr_auc_mean'])};
        flow-level saja hanya {f3(abl.loc[('rf', 'flow'), 'pr_auc_mean'])}.</li>
        <li><b>Generalisasi lintas domain masih lemah</b>: CIC→PNETLab recall {f3(crf.iloc[0].recall)} (full) dan alarm
        MAWI {pct(rm.fpr)}. Model ini lebih baik dari D32 di MAWI, tetapi belum layak operasional tanpa kalibrasi lokal.</li>
      </ul>
      <h3>Status terhadap kriteria sukses</h3>
      {html_table(pd.DataFrame([
          ["Pipeline Bab 3 (CIC + PNETLab + MAWI)", "Seluruh tahap jalan, terdokumentasi", tag('ok', 'TERCAPAI')],
          ["Recall ≥ 0,90 pada data uji berlabel", f"CIC {f3(rc.recall)} · B+C {f3(rp.recall)}", tag('ok', 'TERCAPAI')],
          ["FPR ≤ 1% pada data uji berlabel", f"CIC {pct(rc.fpr)} · B+C {pct(rp.fpr)}", tag('warn', 'HAMPIR')],
          ["Tidak overfit", "Gap, permutasi, kompleksitas, bootstrap", tag('ok', 'TERCAPAI')],
          ["Alarm rendah di trafik nyata (MAWI)", f"{pct(rm.fpr)} window beralarm", tag('no', 'BELUM')],
      ], columns=["Kriteria", "Bukti", "Status"]))}""")

    s2 = section(2, "Konteks & Ruang Lingkup", "Mengapa carpet bombing perlu deteksi di level subnet.", f"""
      <p>Carpet bombing menyebarkan trafik DDoS ke banyak alamat dalam satu prefiks (umumnya /24), sehingga setiap
      host menerima volume kecil yang lolos dari ambang deteksi per-IP. Serangan baru terlihat bila trafik dilihat
      sebagai satu kesatuan subnet: banyak tujuan berbeda, entropi tujuan tinggi, dan pola flow yang seragam.</p>
      <p>POC ini menguji apakah klasifikasi per window 60 detik per subnet /24 dengan Random Forest dapat membedakan
      carpet bombing dari trafik normal, trafik normal yang berat, dan DDoS terfokus (satu target), sesuai rancangan
      Bab 3 proposal.</p>
      <div class='two'><div><h3>Dalam ruang lingkup</h3><ul>
        <li>Deteksi biner carpet vs bukan-carpet per subnet per window</li>
        <li>6 vektor CIC-DDoS2019 01-12 (DNS, LDAP, NTP, SSDP, UDP, SYN)</li>
        <li>Validasi testbed PNETLab (S1, A, B, C) dan uji alarm pada MAWI</li>
        <li>RF utama, XGBoost pembanding, dua baseline aturan</li></ul></div>
      <div><h3>Di luar ruang lingkup</h3><ul>
        <li>Mitigasi dan pemblokiran otomatis</li>
        <li>Deteksi real-time di perangkat produksi</li>
        <li>Klasifikasi jenis vektor serangan</li>
        <li>Pelatihan dengan data MAWI (dilakukan di branch terpisah, melanggar 3.2.1.2)</li></ul></div></div>
      <div class='callout info'><b class='t'>Definisi kelas</b>Positif = window carpet hasil rekonstruksi (N ≥ 4 tujuan dalam
      /24). Negatif = benign, benign berat (host sibuk), dan focused DDoS (N = 1). Focused sengaja dijadikan negatif keras
      agar model belajar <i>sebaran</i>, bukan sekadar volume.</div>""")

    s3 = section(3, "Arsitektur Pipeline End-to-End", "Dari flow mentah hingga keputusan alarm.", f"""
      {fig(chart_pipeline(), "<b>Gambar 1.</b> Alur pipeline thesis-scope. Biru = sumber data, navy = pemrosesan, "
           "amber = rekonstruksi, hijau = deklarasi terkunci, merah = uji final satu kali.")}
      {html_table(pd.DataFrame([
          ["1", "Ingest CIC", "<code>scripts/run_cic_ingest.py</code>", "<code>cic_flows.parquet</code>, <code>cic_ingest.json</code>"],
          ["2", "Rekonstruksi", "<code>scripts/run_recon.py</code>", "<code>recon_{full,matched}/windows.parquet</code>"],
          ["3", "CV, tuning, ablation", "<code>scripts/run_thesis_cv.py</code>", "<code>cv_full/</code>, <code>cv_matched/</code>"],
          ["4", "Deklarasi + uji final", "<code>scripts/run_thesis_final.py</code>", "<code>thesis_declaration.json</code>, <code>final/</code>"],
          ["5", "Diagnostik overfit", "<code>scripts/run_thesis_overfit.py</code>", "<code>overfit/t1..t10</code>"],
          ["6", "Perbandingan MAWI", "<code>scripts/run_mawi_fair_compare.py</code>", "<code>mawi_fair_compare/</code>"],
      ], columns=["#", "Tahap", "Skrip", "Keluaran"]))}
      <h3>Kontrol kebocoran data</h3>
      <ul>
        <li>Split CIC kronologis per vektor dengan gap 1 menit yang dibuang di antara train dan test.</li>
        <li>Fold CV berkelompok (vektor × blok waktu, capture/run PNETLab), bukan acak per window.</li>
        <li>Latar benign untuk rekonstruksi diambil dari partisi PNETLab terpisah (<i>bg_reserved</i>).</li>
        <li>Model, fitur, ambang, dan varian dideklarasikan ke JSON sebelum data uji dibuka; uji final hanya sekali.</li>
      </ul>""")

    s4 = section(4, "Data Sumber", "Tiga sumber dengan peran berbeda.", f"""
      {fig(chart_cic_vectors(vec), "<b>Gambar 2.</b> CIC-DDoS2019 hari 01-12: flow serangan didominasi DNS dan UDP, "
           "benign sangat sedikit. 99,95% serangan menuju satu IP (192.168.50.1), sehingga carpet harus direkonstruksi.")}
      {html_table(pd.DataFrame([
          ["CIC-DDoS2019 01-12", "15.803.819 flow", "Sumber pola serangan 6 vektor", "Latih + uji (split waktu)"],
          ["PNETLab S1 + A", f"{th((pn.partition == 'trainval').sum())} window train/val", "Benign, focused, carpet testbed", "Latih + latar rekonstruksi"],
          ["PNETLab B + C", f"{th((pn.partition == 'holdout').sum())} window", "Capture independen", "Uji final"],
          ["MAWI WIDE (7 hari)", "2.176 window · 376 subnet", "Backbone nyata, tanpa label", "Uji laju alarm saja"],
      ], columns=["Sumber", "Ukuran", "Isi", "Peran"]))}
      <div class='callout'><b class='t'>Integritas data CIC</b>Header V3 dipetakan ke nama versi 4.0 (CICFlowMeter);
      setelah pemetaan tidak ada kolom yang hilang di kedua sisi. Dedupe pada subset kolom keliru membuang 66% flow,
      sedangkan baris utuh tidak memiliki duplikat, sehingga tidak dilakukan dedupe.</div>""")

    s5 = section(5, "Rekonstruksi Carpet & Fitur", "Mengubah serangan satu-target CIC menjadi carpet pada subnet /24.", f"""
      <p>Setiap menit serangan CIC disebar ke N alamat dalam /24 sintetis dengan pola <i>uniform</i> atau <i>skewed</i>,
      lalu ditumpangkan pada latar benign PNETLab. Varian <b>full</b> mempertahankan volume asli CIC; varian
      <b>matched</b> menskalakan volume ke kisaran PNETLab untuk menguji ketergantungan pada volume.</p>
      {fig(chart_split(plan), "<b>Gambar 3.</b> Split kronologis menit serangan per vektor. Menit gap dibuang agar flow yang "
           "melintasi batas tidak bocor.")}
      {fig(chart_windows(w, pn), "<b>Gambar 4.</b> Komposisi window. CIC seimbang 1:1 carpet vs negatif; PNETLab memisahkan "
           "latar rekonstruksi dari data latih.")}
      {fig(chart_design(w), "<b>Gambar 5.</b> Grid desain N × sebaran seimbang (kiri). Carpet menempati wilayah banyak tujuan "
           "dan entropi tinggi, focused di kiri bawah (kanan).")}
      {html_table(pd.DataFrame([
          ["Sebaran tujuan", "n_unique_dst, dst_entropy, dst_entropy_norm, concentration_ratio, n_src_dst_pairs", "5"],
          ["Volume", "total_pkts, total_bytes, mean/max_pkts_per_dst, n_flows", "5"],
          ["Sumber & protokol", "n_unique_src, udp_ratio", "2"],
          ["Flow CICFlowMeter", "11 kolom (IAT, durasi, panjang paket, rate, header) × mean/std/max", "33"],
      ], columns=["Grup", "Fitur", "Jumlah"]), num_cols={"Jumlah"})}
      <p>Total {n_feat} fitur per subnet per window 60 detik (set <code>agg_flow</code>).</p>""")

    rft = pd.DataFrame([[k, str(v)] for k, v in DECL["variants"]["full"]["xgb"]["params"].items()],
                       columns=["Parameter XGB", "Nilai"])
    s6 = section(6, "Pengembangan Model", "Cross-validation 5 fold berkelompok pada train/val CIC + PNETLab.", f"""
      {fig(chart_baselines(base, abl), "<b>Gambar 6.</b> Model ML vs baseline aturan. Ambang tunggal entropi atau jumlah "
           "tujuan menghasilkan FPR 16–25%; RF menurunkannya ke ~1%.")}
      {fig(chart_search(srf, sxg, chosen), "<b>Gambar 7.</b> Random search. Rentang PR-AUC antar "
           f"setting hanya {chosen['rf']['range']:.3f} (RF); default RF tidak terkalahkan sehingga dipertahankan.")}
      <div class='two'><div>{html_table(rft, num_cols={'Nilai'})}</div><div class='callout info'><b class='t'>Pemilihan
      parameter</b>RF memakai parameter default proyek karena tidak ada setting search yang lebih baik secara bermakna.
      XGB memakai setting terbaik dari search (PR-AUC CV {chosen['xgb']['picked_pr_auc']:.3f}).</div></div>
      {fig(chart_ablation(abl), "<b>Gambar 8.</b> Ablation set fitur (PR-AUC CV). Entropi adalah fitur paling penting; "
           "volume dan n_unique_dst hampir tidak berkontribusi tambahan.")}
      {fig(chart_cross(crf, crm), "<b>Gambar 9.</b> Uji silang sumber. Model hanya-CIC gagal di PNETLab pada volume full "
           "(recall 0,29) karena volume CIC jauh lebih besar; varian matched memperbaiki ke 0,76.")}
      <div class='callout'><b class='t'>Implikasi</b>Dua sumber digabung saat latih adalah keharusan, bukan opsi.
      SMOTE tidak memberi perbaikan (PR-AUC {f3(extra.loc[('rf', 'smote'), 'pr_auc_mean'])}) karena kelas sudah seimbang
      lewat desain rekonstruksi.</div>""")

    rows = []
    for v in ["full", "matched"]:
        for mo in ["rf", "xgb"]:
            for t, tl in [("test_cic", "CIC"), ("test_pnet", "B+C")]:
                r = M(v, mo, t)
                rows.append([f"{mo.upper()} {v}", tl, f3(r.recall), f3(r.precision), f3(r.fpr), f3(r.pr_auc),
                             int(r.tp), int(r.fp), int(r.fn)])
            r = M(v, mo, "mawi")
            rl = M(v, mo, "mawi", "low_fpr")
            rows.append([f"{mo.upper()} {v}", "MAWI", "–", "–", f"{f3(r.fpr)} / {f3(rl.fpr)}", "–", "–", "–", "–"])
    res = pd.DataFrame(rows, columns=["Model", "Uji", "Recall", "Precision", "FPR / alarm", "PR-AUC", "TP", "FP", "FN"])
    s7 = section(7, "Hasil Uji Final", "Dijalankan satu kali sesuai deklarasi; ambang 0,5 dan ambang FPR≤1% dari CV.", f"""
      <div class='three'>{fig(chart_confusion('RF · CIC uji', rc), '', 'cm')}{fig(chart_confusion('RF · PNETLab B+C', rp), '', 'cm')}
      {fig(chart_confusion('XGB · CIC uji', M('full', 'xgb', 'test_cic')), '', 'cm')}</div>
      {fig(chart_final_bars(met), "<b>Gambar 10.</b> Metrik uji per model dan varian. Varian full (utama) unggul di CIC; "
           "semua kombinasi sempurna recall di B+C.")}
      {html_table(res, num_cols={"Recall", "Precision", "FPR / alarm", "PR-AUC", "TP", "FP", "FN"}, highlight_row=0)}
      <p class='cap'>Baris MAWI: laju window beralarm pada ambang 0,5 / ambang FPR≤1% (RF full: {f3(thr_low)}).</p>""")

    s8 = section(8, "Analisis Kesalahan & Interpretasi", "Di mana model salah dan fitur apa yang dipakai.", f"""
      {fig(chart_breakdown(bd), "<b>Gambar 11.</b> Recall CIC uji per jumlah target dan per vektor. Kegagalan terkonsentrasi "
           "pada DNS dan N kecil, di perbatasan dengan focused.")}
      {fig(chart_proba(pred, thr_low), "<b>Gambar 12.</b> Distribusi probabilitas RF (skala log). Di data berlabel kelas "
           "terpisah jelas; di MAWI banyak window berada di atas 0,5. Garis amber = 0,5, hijau = ambang FPR≤1%.")}
      {fig(chart_importance(imp), "<b>Gambar 13.</b> Importance RF. Navy = fitur agregat subnet, biru muda = fitur flow. "
           "Fitur sebaran tujuan konsisten teratas di kedua metode.")}""")

    gt = gap.copy()
    gt["model"] = gt.model.str.upper()
    for c in ["pr_auc", "recall", "fpr", "logloss"]:
        gt[c] = gt[c].map(f3)
    gt = gt[["model", "stage", "pr_auc", "recall", "fpr", "logloss"]]
    gt.columns = ["Model", "Tahap", "PR-AUC", "Recall", "FPR", "Log-loss"]
    at = adv[["train_side", "test", "auc", "top_shift_features"]].copy()
    at["auc"] = at.auc.map(f3)
    at.columns = ["Sisi latih", "Uji", "AUC adversarial", "Fitur bergeser"]
    ct = cal[["model", "set", "ece", "brier"]].copy()
    ct["model"] = ct.model.str.upper()
    ct["ece"], ct["brier"] = ct.ece.map(f3), ct.brier.map(f3)
    ct.columns = ["Model", "Set", "ECE", "Brier"]
    s9 = section(9, "Diagnostik Overfit", "Sepuluh pemeriksaan independen (diagnostik, tidak mengubah model).", f"""
      {html_table(gt, num_cols={"PR-AUC", "Recall", "FPR", "Log-loss"})}
      {fig(chart_overfit(lc, cx, perm, pjs), "<b>Gambar 14.</b> CV naik seiring data latih, tidak turun saat kompleksitas naik, "
           "dan jauh di atas distribusi label diacak.")}
      {fig(chart_schemes(sc, boot), "<b>Gambar 15.</b> Split acak versi PDF memberi angka optimis; leave-one-vector-out paling "
           "ketat. Interval bootstrap CIC lebar karena hanya 6 grup.")}
      <div class='two'><div><h3>Pergeseran distribusi</h3>{html_table(at)}</div>
      <div><h3>Kalibrasi</h3>{html_table(ct, num_cols={"ECE", "Brier"})}</div></div>
      <div class='callout ok'><b class='t'>Kesimpulan</b>Tidak ada overfit di dalam domain. Risiko utama adalah
      <i>domain shift</i>: AUC adversarial B+C {f3(adv.iloc[1].auc)} (didorong Flow IAT Min) dan leave-one-vector-out recall
      {f3(sc[(sc.model == 'rf') & sc.scheme.str.startswith('leave')].cv_recall.iloc[0])}.</div>""")

    alt = alarm.copy()
    alt["alarm_rate_windows"] = alt.alarm_rate_windows.map(pct)
    alt["alarm_rate_subnets"] = alt.alarm_rate_subnets.map(pct)
    alt["model"] = alt.model.str.upper()
    alt = alt[["model_set", "model", "threshold", "alarm_rate_windows", "alarm_rate_subnets"]]
    alt.columns = ["Set model", "Model", "Ambang", "Window beralarm", "Subnet beralarm"]
    better = int((day.thesis_rf < day.d32_rf).sum())
    s10 = section(10, "Uji Lapangan MAWI", "Trafik backbone nyata tanpa serangan berlabel: setiap alarm diperlakukan sebagai kandidat alarm palsu.", f"""
      {fig(chart_mawi(day, ov), f"<b>Gambar 16.</b> Pada window identik, thesis-scope lebih rendah dari D32 di {better} dari "
           f"{len(day)} hari. {ov['only_d32']} alarm D32 hilang, {ov['only_thesis']} alarm baru muncul.")}
      {html_table(alt, num_cols={"Window beralarm", "Subnet beralarm"}, highlight_row=4)}
      <div class='callout risk'><b class='t'>Interpretasi</b>Penambahan CIC menurunkan alarm MAWI dari
      {pct(d32.alarm_rate_windows)} ke {pct(rm.fpr)}, tetapi angka ini masih jauh dari kebutuhan operasional (≤1%).
      Backbone nyata memiliki subnet dengan ratusan tujuan aktif (CDN, NAT, scanner) yang secara struktural mirip carpet.
      Tanpa label MAWI, sebagian alarm mungkin juga pemindaian sungguhan.</div>""")

    s11 = section(11, "Tata Kelola & Deviasi", "Keputusan yang dicatat di IMPLEMENTATION.md sebelum hasil diketahui.", f"""
      {html_table(pd.DataFrame([
          ["Split", "Acak per window", "Kronologis + gap, fold berkelompok", "Mencegah kebocoran; acak terbukti optimis"],
          ["Data CIC", "Pakai apa adanya", "Rekonstruksi carpet ke /24", "CIC asli hampir seluruhnya satu target"],
          ["Volume", "–", "Varian full (utama) + matched", "Mengukur ketergantungan volume"],
          ["Tuning RF", "Search hyperparameter", "Default dipertahankan", "Search tidak mengungguli default"],
          ["Ambang", "0,5", "0,5 + ambang FPR≤1% dari CV", "Pilihan operasional tanpa melihat uji"],
          ["SMOTE", "Disebut di proposal", "Diuji, tidak dipakai", "Kelas sudah seimbang"],
          ["MAWI", "Data uji", "Hanya laju alarm", "Tidak ada label serangan"],
      ], columns=["Aspek", "Proposal (Bab 3)", "Implementasi", "Alasan"]))}
      <div class='callout info'><b class='t'>Jejak keputusan</b>DT1–DT19 disetujui sebelum eksekusi tahap terkait.
      Deklarasi model dikunci {DECL['date']} (seed {DECL['seed']}); uji final tidak diulang setelah hasil keluar.</div>""")

    s12 = section(12, "Risiko, Keterbatasan & Rekomendasi", "Batas validitas hasil dan langkah lanjutan.", f"""
      {html_table(pd.DataFrame([
          ["Carpet sintetis", "Positif CIC adalah rekonstruksi, bukan carpet nyata", tag('no', 'Tinggi')],
          ["Alarm MAWI", f"{pct(rm.fpr)} window beralarm; belum layak produksi", tag('no', 'Tinggi')],
          ["Domain shift", "CIC→PNETLab recall 0,29 (full); AUC adversarial 0,93", tag('warn', 'Sedang')],
          ["Ukuran uji CIC", "6 grup vektor; interval bootstrap recall 0,917–1,000", tag('warn', 'Sedang')],
          ["Benign CIC", "Hanya 22.691 flow; latar benign bergantung PNETLab", tag('warn', 'Sedang')],
      ], columns=["Risiko", "Keterangan", "Dampak"]))}
      <h3>Rekomendasi</h3>
      {html_table(pd.DataFrame([
          ["1", "Pakai model thesis-scope sebagai hasil utama skripsi (sesuai Bab 3); laporkan MAWI sebagai keterbatasan", "Segera"],
          ["2", "Tambahkan baseline per subnet (riwayat jumlah tujuan) untuk menekan alarm pada subnet sibuk", "Jangka pendek"],
          ["3", "Labeli sampel alarm MAWI secara manual (scanner, CDN, NAT) untuk mengukur alarm palsu sebenarnya", "Jangka pendek"],
          ["4", "Kumpulkan carpet nyata atau dataset publik lain untuk validasi eksternal", "Menengah"],
          ["5", "Monitoring drift fitur flow (Flow IAT Min) sebelum deployment", "Menengah"],
      ], columns=["#", "Tindakan", "Horizon"]))}
      <div class='sig'><div>Disusun oleh<br><br>Peneliti</div><div>Ditinjau oleh<br><br>Dosen Pembimbing</div></div>""")

    s13 = section(13, "Lampiran", "Artefak dan cara reproduksi.", f"""
      {html_table(pd.DataFrame([
          ["Model", "<code>models/thesis_{full,matched}_{rf,xgb}.joblib</code>, <code>models/thesis_declaration.json</code>"],
          ["Hasil CV", "<code>reports/thesis_scope/cv_{full,matched}/</code>"],
          ["Hasil uji", "<code>reports/thesis_scope/final/</code> (metrics, breakdown, importance, predictions)"],
          ["Overfit", "<code>reports/thesis_scope/overfit/</code> (t1–t10, summary.md)"],
          ["MAWI", "<code>reports/thesis_scope/mawi_fair_compare/</code>"],
          ["Rencana & keputusan", "<code>PLAN_THESIS_SCOPE.md</code>, <code>IMPLEMENTATION.md</code> (DT1–DT19)"],
      ], columns=["Artefak", "Lokasi"]))}
      <h3>Reproduksi</h3>
      <p><code>PYTHONPATH=src CARPET_CAPTURES=S1,A,B,C RECON_VOLUME=full .venv/Scripts/python.exe scripts/&lt;skrip&gt;.py</code>
      berurutan sesuai tabel di Bagian 3. Laporan ini dibangun ulang dengan
      <code>scripts/make_thesis_scope_report.py &lt;folder_keluaran&gt;</code> dan hanya membaca keluaran yang sudah ada.</p>""")

    html = (f"<!doctype html><html lang='id'><head><meta charset='utf-8'><title>POC Thesis-Scope Carpet Bombing</title>"
            f"<style>{CSS}</style></head><body>{cover}{toc}{s1}{s2}{s3}{s4}{s5}{s6}{s7}{s8}{s9}{s10}{s11}{s12}{s13}"
            f"</body></html>")
    OUT.mkdir(parents=True, exist_ok=True)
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
