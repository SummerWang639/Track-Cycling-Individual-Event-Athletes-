import os
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
import pandas as pd, numpy as np, warnings, sys
warnings.filterwarnings("ignore")
from lifelines import KaplanMeierFitter
from lifelines.statistics import logrank_test
from lifelines.utils import median_survival_times, restricted_mean_survival_time
sys.path.insert(0, HERE)
import v4_build as B
src = open(os.path.join(HERE, "v4_analysis.py")).read()
ns = {"pd": pd, "np": np, "KaplanMeierFitter": KaplanMeierFitter, "median_survival_times": median_survival_times, "restricted_mean_survival_time": restricted_mean_survival_time, "logrank_test": logrank_test, "END": 2025}
exec(src[src.index("def spans"):src.index("def km")], ns); spans = ns["spans"]
OUT = PKG + "/results/"
def summ(ap, per, tag, extra=None):
    d = spans(ap, per, 8); d = d[~d.ltr]
    k = KaplanMeierFitter().fit(d.dur, d.obs); c = median_survival_times(k.confidence_interval_)
    return {"setting": tag, "n_persons": len(d), "n_old_only_persons": int(d.pid.str.startswith("old:").sum()), "KM_median": k.median_survival_time_, "CI": f"[{c.iloc[0,0]:.0f}, {c.iloc[0,1]:.0f}]",
            "RMST10": round(restricted_mean_survival_time(k, t=10), 2), "mean_unadjusted": round(d.dur.mean(), 2), "share_single_year_%": round(100 * (d.dur == 0).mean())}
rows = []
for thr, tol, tag in ((0.6, 1, "baseline (similarity>=0.6, birth tolerance 1)"), (0.5, 1, "similarity>=0.5"), (0.7, 1, "similarity>=0.7"), (0.6, 0, "birth tolerance 0"), (0.6, 2, "birth tolerance 2"), (0.4, 2, "very loose (similarity>=0.4, tolerance 2)")):
    ap, per, o = B.build(THR=thr, birth_tol=tol); rows.append(summ(ap, per, tag))
    print(rows[-1], flush=True)
# random loss of 7% of old rows (the strict-matching miss rate seen in medallists), 8 seeds
ms = []
for s in range(8):
    ap, per, o = B.build(drop_frac=0.07, seed=s); r = summ(ap, per, f"random loss of 7% of 2010-2020 UCI rows, seed {s}"); ms.append(r["KM_median"]); rows.append(r)
print("random-loss medians:", ms)
# upper bound: only athletes with a Wikidata id (drops all old-only persons)
ap, per, o = B.build(); per_id = per[~per.pid.str.startswith("old:")]; ap_id = ap[ap.pid.isin(per_id.pid)]
rows.append(summ(ap_id, per_id, "only athletes with a Wikidata id (old-only persons removed)")); print(rows[-1])
pd.DataFrame(rows).to_csv(OUT + "matching_robustness_v4.csv", index=False, encoding="utf-8-sig")
# audit sheet: random 80 rows of old ranks 4-8 for manual verification
ap, per, o = B.build(); a = o[o.rank_n.between(4, 8)].sample(80, random_state=1)[["year", "discipline", "gender", "rank", "fullname", "country", "age", "pid", "match_score", "match_method"]]
per_n = per.set_index("pid").name; a["matched_to"] = a.pid.map(per_n); a.to_csv(OUT + "audit_sample_ranks4to8.csv", index=False, encoding="utf-8-sig")
# event-by-year coverage
cov = ap[ap["rank"] <= 8].groupby(["comp", "event", "gender", "year_t"]).pid.nunique().reset_index(name="n_finishers")
cov.pivot_table(index=["comp", "event", "gender"], columns="year_t", values="n_finishers").fillna(0).astype(int).to_csv(OUT + "event_year_coverage_v4.csv")
