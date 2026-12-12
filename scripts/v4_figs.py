import os
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
import pandas as pd, numpy as np, warnings, sys
warnings.filterwarnings("ignore")
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from lifelines import KaplanMeierFitter
from lifelines.plotting import add_at_risk_counts
sys.path.insert(0, HERE)
src = open(os.path.join(HERE, "v4_analysis.py")).read()
ns = {"pd": pd, "np": np, "END": 2025}; exec(src[src.index("def spans"):src.index("def km")], ns); spans = ns["spans"]
OUT = PKG + "/results/"; ap = pd.read_csv(OUT + "appearances.csv", encoding="utf-8-sig"); per = pd.read_csv(OUT + "persons.csv", encoding="utf-8-sig")
plt.rcParams.update({"font.family": ["DejaVu Sans"], "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
C = {"M": "#1f6f8b", "F": "#c0392b", "k": "#333333", "g": "#8a8a8a"}
P = spans(ap, per, 8); Pn = P[~P.ltr]
def kmplot(ax, d, label, color, ls="-", ci=True):
    k = KaplanMeierFitter().fit(d.dur, d.obs, label=f"{label} (n={len(d)})"); k.plot_survival_function(ax=ax, ci_show=ci, ci_alpha=.12, color=color, lw=1.9, ls=ls); return k
# ---- Fig 2: selection effect
fig, ax = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True)
kmplot(ax[0], Pn, "All top-8 finishers", C["k"]); kmplot(ax[0], Pn[Pn.ever_medal], "Ever a medallist", C["M"]); kmplot(ax[0], Pn[~Pn.ever_medal], "Never a medallist", C["F"])
ax[0].set_title("A. Top-8 span by later medal status", loc="left", fontsize=10)
for K, lab, col, ls in ((8, "Top 8", C["k"], "-"), (5, "Top 5", C["g"], "--"), (3, "Top 3 (medal level)", C["M"], ":")):
    d = spans(ap, per, K); kmplot(ax[1], d[~d.ltr], f"{lab}", col, ls, ci=False)
ax[1].set_title("B. Span by attainment level (everyone who reached that level)", loc="left", fontsize=10)
for a in ax: a.set_xlim(0, 12); a.set_ylim(0, 1.02); a.set_xlabel("Years since first result at that level"); a.legend(frameon=False, fontsize=8)
ax[0].set_ylabel("Probability of still competing at that level")
fig.tight_layout(); fig.savefig(OUT + "fig2_selection.png", dpi=300, bbox_inches="tight"); plt.close(fig)
# ---- Fig 3: KM by sex and by group + hazard by age
hz = pd.read_csv(OUT + "age_scale_hazard.csv")
fig, ax = plt.subplots(1, 3, figsize=(14, 4.9))
for a, (title, parts) in zip(ax[:2], (("A. By sex", [("Men", Pn[Pn.gender == "M"], C["M"]), ("Women", Pn[Pn.gender == "F"], C["F"])]), ("B. By event group", [("Sprint group", Pn[Pn.main_group == "sprint"], "#d98b1f"), ("Endurance group", Pn[Pn.main_group == "endurance"], "#4c9a5b")]))):
    ks = [kmplot(a, d, l, c) for l, d, c in parts]; a.set_xlim(0, 12); a.set_ylim(0, 1.02); a.set_title(title, loc="left", fontsize=10); a.set_xlabel("Years since first top-8 result")
    add_at_risk_counts(*ks, ax=a, rows_to_show=["At risk"], xticks=[0, 2, 4, 6, 8, 10], fontsize=7); a.legend(frameon=False, fontsize=8)
ax[0].set_ylabel("Probability of still reaching the top 8")
bands = ["18-22", "23-25", "26-28", "29-31", "32-40"]
for lab, col, mk in (("men", C["M"], "o"), ("women", C["F"], "o")):
    h = hz[hz.group == lab].set_index("age_band").loc[bands]; ax[2].plot(range(5), h.annual_hazard, marker=mk, color=col, label=lab.capitalize())
ax[2].set_xticks(range(5)); ax[2].set_xticklabels(bands); ax[2].set_xlabel("Age (years)"); ax[2].set_ylabel("Annual probability that the top-8 span ends"); ax[2].set_ylim(0, 0.55); ax[2].legend(frameon=False)
ax[2].set_title("C. Hazard of span end by age (delayed entry)", loc="left", fontsize=10)
fig.tight_layout(); fig.savefig(OUT + "fig3_km_sex_group.png", dpi=300, bbox_inches="tight"); plt.close(fig)
# ---- Fig 4: forest
cx = pd.read_csv(OUT + "cox_span_v4.csv"); ag = pd.read_csv(OUT + "cox_age_scale.csv")
vn = {"female": "Women vs men", "endurance": "Endurance vs sprint group", "age_first": "Age at first result (per year)", "year_first_c": "Calendar year of first result (per year)"}
spec = [("C top8 excl LT", "Top 8", "#222222", "o"), ("C top5 excl LT", "Top 5", "#1f6f8b", "s"), ("C top3 excl LT", "Top 3 (medal level)", "#c0392b", "D"), ("C top8 excl LT, grace rule", "Top 8, grace rule", "#7a7a7a", "^")]
fig, ax = plt.subplots(figsize=(7.6, 5.2))
for vi, v in enumerate(vn):
    for si, (an, lab, c, m) in enumerate(spec):
        r = cx[(cx.analysis == an) & (cx.variable == v)].iloc[0]; y = vi + (si - 1.5) * 0.15
        ax.plot([r["exp(coef) lower 95%"], r["exp(coef) upper 95%"]], [y, y], color=c, lw=1.4); ax.plot(r["exp(coef)"], y, m, color=c, ms=5, label=lab if vi == 0 else None)
        if r.PH_p < 0.05: ax.text(r["exp(coef) upper 95%"] * 1.02, y, "†", va="center", fontsize=8)
ax.axvline(1, color="k", lw=.8, ls="--"); ax.set_xscale("log"); ax.set_xticks([0.7, 0.85, 1, 1.2, 1.4]); ax.set_xticklabels(["0.7", "0.85", "1", "1.2", "1.4"]); ax.xaxis.set_minor_locator(plt.NullLocator())
ax.set_yticks(range(4)); ax.set_yticklabels([vn[v] for v in vn]); ax.invert_yaxis(); ax.set_xlabel("Hazard ratio for the span ending (95% CI)")
ax.legend(frameon=False, fontsize=8, loc="lower right"); fig.text(0.99, 0.0, "† proportional-hazards test p < 0.05", ha="right", fontsize=7, color="#444")
fig.tight_layout(); fig.savefig(OUT + "fig4_forest.png", dpi=300, bbox_inches="tight"); plt.close(fig)
# ---- Fig 1: age at medal
m = pd.read_csv(OUT + "medal_records_v4.csv"); fa = pd.read_csv(OUT + "age_first_medal_athletes.csv")
fig, ax = plt.subplots(1, 3, figsize=(14, 4.4)); data, labs = [], []
for comp, cn in (("worlds", "Worlds"), ("olympics", "Olympics")):
    for s in ("men", "women"):
        x = m[(m.comp == comp) & (m.sex == s)]; data.append(x.age); labs.append(f"{cn}\n{s}\n(n={len(x)})")
bp = ax[0].boxplot(data, tick_labels=labs, patch_artist=True, medianprops=dict(color="k"))
for p, c in zip(bp["boxes"], ["#1f6f8b", "#c0392b", "#99c1de", "#f0a8a0"]): p.set_facecolor(c)
ax[0].set_ylabel("Age at medal (years)"); ax[0].set_title("A. Age at each medal (records)", loc="left", fontsize=10)
data2 = [fa[(fa.sex == s) & (fa.grp == g)].age for s in ("men", "women") for g in ("sprint", "endurance")]
labs2 = [f"{s}\n{g}\n(n={len(d)})" for (s, g), d in zip([(s, g) for s in ("men", "women") for g in ("sprint", "endurance")], data2)]
bp = ax[1].boxplot(data2, tick_labels=labs2, patch_artist=True, medianprops=dict(color="k"))
for p, c in zip(bp["boxes"], ["#1f6f8b", "#99c1de", "#c0392b", "#f0a8a0"]): p.set_facecolor(c)
ax[1].set_title("B. Age at first medal (one value per athlete)", loc="left", fontsize=10)
W = m[m.comp == "worlds"]; tr = W.groupby(["year_t", "sex"]).age.median().unstack()
for s, c in (("men", "#1f6f8b"), ("women", "#c0392b")):
    ax[2].plot(tr.index, tr[s], marker="o", ms=4, color=c, label=f"Worlds, {s}"); z = np.polyfit(W[W.sex == s].year_t, W[W.sex == s].age, 1); ax[2].plot(tr.index, np.polyval(z, tr.index), "--", color=c, alpha=.5, lw=1)
ax[2].set_title("C. Yearly median (dashed: record-level linear fit)", loc="left", fontsize=10); ax[2].set_xlabel("Year"); ax[2].set_ylabel("Median age (years)"); ax[2].legend(frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(OUT + "fig1_age.png", dpi=300, bbox_inches="tight"); plt.close(fig)
from PIL import Image
for n in ("fig1_age", "fig2_selection", "fig3_km_sex_group", "fig4_forest"):
    im = Image.open(OUT + n + ".png"); im.thumbnail((1500, 1500)); im.save(f"/tmp/{n}_p.png")
print("done")
