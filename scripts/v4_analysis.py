import os
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
import pandas as pd, numpy as np, warnings, sys
warnings.filterwarnings("ignore")
from lifelines import KaplanMeierFitter, CoxPHFitter
from lifelines.statistics import logrank_test, proportional_hazard_test
from lifelines.utils import median_survival_times, restricted_mean_survival_time
sys.path.insert(0, HERE)
import v4_build as B
OUT = PKG + "/results/"
rng = np.random.default_rng(20261104)
ap = pd.read_csv(OUT + "appearances.csv", encoding="utf-8-sig"); per = pd.read_csv(OUT + "persons.csv", encoding="utf-8-sig")
END = 2025

def spans(ap, per, K=8, elim=False, comps=("worlds", "olympics"), grace=0):
    a = ap[(ap["rank"] <= K) & ap.comp.isin(comps) & (ap.year_t.between(2010, END))]
    if not elim: a = a[a.event != "Elimination"]
    g = a.groupby("pid")
    d = g.agg(first=("year_t", "min"), last=("year_t", "max"), n_years=("year_t", "nunique")).reset_index()
    cnt = a.groupby(["pid", "grp"]).year_t.nunique().unstack(fill_value=0)
    fg = a.sort_values("year_t").groupby("pid").grp.first()
    d["main_group"] = [("sprint" if cnt.loc[p, "sprint"] > cnt.loc[p, "endurance"] else "endurance" if cnt.loc[p, "endurance"] > cnt.loc[p, "sprint"] else fg[p]) if {"sprint", "endurance"} <= set(cnt.columns) else cnt.columns[cnt.loc[p].argmax()] for p in d.pid]
    d = d.merge(per[["pid", "gender", "name", "birth_year", "ever_medal", "first_medal", "active_2026"]], on="pid", how="left")
    d["dur"] = d["last"] - d["first"]
    d["obs"] = ((d["last"] < END - grace) & ~d.active_2026).astype(int)
    d["ltr"] = d["first"] <= 2011
    d["female"] = (d.gender == "F").astype(int); d["endurance"] = (d.main_group == "endurance").astype(int)
    d["age_first"] = d["first"] - d.birth_year; d["age_last"] = d["last"] - d.birth_year
    bad = d.age_first < 15; d.loc[bad, ["age_first", "age_last", "birth_year"]] = np.nan   # implausible birth year from the UCI age snapshot (one athlete, age 11)
    d["year_first_c"] = d["first"] - 2018
    return d

def km(d, dur="dur", obs="obs", entry=None):
    k = KaplanMeierFitter()
    k.fit(d[dur], d[obs], entry=(d[entry] if entry else None))
    try:
        c = median_survival_times(k.confidence_interval_); lo, hi = c.iloc[0, 0], c.iloc[0, 1]
    except Exception: lo = hi = np.nan
    return k, k.median_survival_time_, lo, hi
def row(d, lab, **kw):
    k, m, lo, hi = km(d, **kw)
    return {"group": lab, "n": len(d), "events": int(d.obs.sum()), "censored_%": round(100 * (1 - d.obs.mean())), "KM_median": m, "CI_low": lo, "CI_high": hi,
            "RMST10": round(restricted_mean_survival_time(k, t=10), 2) if kw.get("entry") is None else np.nan}
def table(d, tag, **kw):
    out = [row(d, "all", **kw), row(d[d.gender == "M"], "men", **kw), row(d[d.gender == "F"], "women", **kw),
           row(d[d.main_group == "sprint"], "sprint", **kw), row(d[d.main_group == "endurance"], "endurance", **kw)]
    r = pd.DataFrame(out); r.insert(0, "analysis", tag)
    for nm, (a, b) in {"logrank_p_men_vs_women": (d.gender == "M", d.gender == "F"), "logrank_p_sprint_vs_endurance": (d.main_group == "sprint", d.main_group == "endurance")}.items():
        r[nm] = np.nan
        r.loc[0, nm] = round(logrank_test(d[a].dur, d[b].dur, d[a].obs, d[b].obs).p_value, 3) if kw.get("entry") is None else np.nan
    return r

res = []
# ---------- primary cohort: all top-8 finishers (individual events, fixed event set)
P = spans(ap, per, 8)
print("persons", len(P), "women", P.female.sum(), "sprint", (P.main_group == "sprint").sum(), "ever medal", P.ever_medal.sum(), "LT", P.ltr.sum(), "censored", 1 - P.obs.mean())
Pn = P[~P.ltr]
res += [table(Pn, "C top8 all finishers, left-truncated excluded"), table(P, "C top8 all finishers, all")]
# selection-bias demonstration
res.append(pd.DataFrame([row(Pn[Pn.ever_medal], "ever medallists") | {"analysis": "C top8 excl LT, by medal status"}, row(Pn[~Pn.ever_medal], "never medallists") | {"analysis": "C top8 excl LT, by medal status"}]))
# sensitivity criteria / definitions
for K, nm in ((5, "top5"), (3, "top3 (medal level)")):
    d = spans(ap, per, K); res.append(table(d[~d.ltr], f"C {nm} excl LT"))
res.append(table(spans(ap, per, 8, comps=("worlds",)).query("not ltr"), "C top8 Worlds only excl LT"))
res.append(table(spans(ap, per, 8, elim=True).query("not ltr"), "C top8 incl. elimination race excl LT"))
res.append(table(spans(ap, per, 8, grace=1).query("not ltr"), "C top8 grace rule (last result 2024 treated as censored) excl LT"))
sub = Pn[Pn["first"] <= 2019]; res.append(table(sub, "C top8 excl LT, first result <=2019 (>=6 y follow-up)"))
for lo, hi in ((2012, 2015), (2016, 2020), (2021, 2025)):
    s = Pn[Pn["first"].between(lo, hi)]; r = pd.DataFrame([row(s, "all")]); r.insert(0, "analysis", f"C top8 excl LT, first result {lo}-{hi}"); res.append(r)
R = pd.concat(res, ignore_index=True); R.to_csv(OUT + "km_table_v4.csv", index=False, encoding="utf-8-sig"); print(R.to_string(index=False))

# ---------- age scale with delayed entry (all persons with a birth year; left truncation handled)
Q = P.dropna(subset=["birth_year"]).copy(); Q["entry"] = Q.age_first; Q["T"] = Q.age_last + 1
hz = []
for lab, d in (("all", Q), ("men", Q[Q.gender == "M"]), ("women", Q[Q.gender == "F"]), ("sprint", Q[Q.main_group == "sprint"]), ("endurance", Q[Q.main_group == "endurance"])):
    for lo_, hi_ in ((18, 22), (23, 25), (26, 28), (29, 31), (32, 40)):
        ar = sum(((d.entry <= a_) & (d.age_last >= a_)).sum() for a_ in range(lo_, hi_ + 1))
        ev_ = sum(((d.age_last == a_) & (d.obs == 1)).sum() for a_ in range(lo_, hi_ + 1))
        hz.append({"group": lab, "age_band": f"{lo_}-{hi_}", "person_years_at_risk": int(ar), "career_ends": int(ev_), "annual_hazard": round(ev_ / ar, 3) if ar else np.nan})
AG = pd.DataFrame(hz); AG.to_csv(OUT + "age_scale_hazard.csv", index=False); print(AG[AG.group.isin(["all", "men", "women"])].to_string(index=False))
ended = Q[Q.obs == 1]; print("age at last top-8 result among ended careers: median", ended.age_last.median(), "IQR", ended.age_last.quantile([.25, .75]).tolist(), "n", len(ended))
c = CoxPHFitter().fit(Q[["T", "obs", "entry", "female", "endurance", "year_first_c"]], "T", "obs", entry_col="entry")
cs = c.summary[["exp(coef)", "exp(coef) lower 95%", "exp(coef) upper 95%", "p"]].copy(); cs.index.name = "variable"
cs.to_csv(OUT + "cox_age_scale.csv"); print("age-scale Cox (delayed entry), n =", len(Q)); print(cs.round(3).to_string())

# ---------- span-scale Cox (left-truncated excluded) with age at first top-8
coxrows = []
def cox_span(d, tag, covs=("female", "endurance", "age_first", "year_first_c")):
    d = d.dropna(subset=["age_first"]).copy(); d["T"] = d.dur + 1
    cols = ["T", "obs"] + list(covs)
    c = CoxPHFitter().fit(d[cols], "T", "obs"); p = proportional_hazard_test(c, d[cols], time_transform="rank")
    s = c.summary[["exp(coef)", "exp(coef) lower 95%", "exp(coef) upper 95%", "p"]].copy(); s["PH_p"] = p.summary.p; s.insert(0, "analysis", tag); s.insert(1, "n", len(d)); s.insert(2, "events", int(d.obs.sum())); coxrows.append(s.reset_index().rename(columns={"index": "variable", "covariate": "variable"}))
    return c, d
for K, nm in ((8, "top8"), (5, "top5"), (3, "top3")):
    d = spans(ap, per, K); cox_span(d[~d.ltr], f"C {nm} excl LT")
cox_span(Pn[Pn["first"] <= 2019], "C top8 excl LT, first <=2019")
cox_span(spans(ap, per, 8, grace=1).query("not ltr"), "C top8 excl LT, grace rule")
# non-linearity of age: add squared term and LR test
d = Pn.dropna(subset=["age_first"]).copy(); d["T"] = d.dur + 1; d["age_c"] = d.age_first - 24; d["age_c2"] = d.age_c ** 2
c1 = CoxPHFitter().fit(d[["T", "obs", "female", "endurance", "age_c", "year_first_c"]], "T", "obs")
c2 = CoxPHFitter().fit(d[["T", "obs", "female", "endurance", "age_c", "age_c2", "year_first_c"]], "T", "obs")
lr = 2 * (c2.log_likelihood_ - c1.log_likelihood_); from scipy import stats
print("age^2 LR test: chi2=%.2f p=%.3f" % (lr, stats.chi2.sf(lr, 1)))
CX = pd.concat(coxrows, ignore_index=True); CX.to_csv(OUT + "cox_span_v4.csv", index=False); print(CX.round(3).to_string(index=False))
# age bands (post hoc) with medians
d = Pn.dropna(subset=["age_first"]); bands = pd.cut(d.age_first, [0, 22, 25, 99], labels=["<=22", "23-25", ">=26"])
bt = pd.DataFrame([row(d[bands == b], str(b)) for b in bands.cat.categories]); print(bt.to_string(index=False)); bt.to_csv(OUT + "age_bands_v4.csv", index=False)
d.assign(band=bands).to_pickle(OUT + "span_cox_data.pkl")

# ---------- bootstrap CIs (by athlete) for sex and group differences, primary cohort
def boot(d, a_mask, b_mask, B_=1000):
    med, rm = [], []
    A, Bd = d[a_mask].reset_index(drop=True), d[b_mask].reset_index(drop=True)
    for _ in range(B_):
        x = A.iloc[rng.integers(0, len(A), len(A))]; y = Bd.iloc[rng.integers(0, len(Bd), len(Bd))]
        kx = KaplanMeierFitter().fit(x.dur, x.obs); ky = KaplanMeierFitter().fit(y.dur, y.obs)
        med.append(kx.median_survival_time_ - ky.median_survival_time_)
        rm.append(restricted_mean_survival_time(kx, t=10) - restricted_mean_survival_time(ky, t=10))
    med = np.array(med); rm = np.array(rm)
    return {"median_diff_CI": [float(np.nanpercentile(med, 2.5)), float(np.nanpercentile(med, 97.5))], "RMST_diff_CI": [round(float(np.percentile(rm, 2.5)), 2), round(float(np.percentile(rm, 97.5)), 2)]}
bt_rows = []
for tag, d in (("top8", Pn), ("top5", spans(ap, per, 5).query("not ltr")), ("top3", spans(ap, per, 3).query("not ltr"))):
    for nm, a, b in (("women - men", d.gender == "F", d.gender == "M"), ("sprint - endurance", d.main_group == "sprint", d.main_group == "endurance")):
        ka = KaplanMeierFitter().fit(d[a].dur, d[a].obs); kb = KaplanMeierFitter().fit(d[b].dur, d[b].obs)
        r = boot(d, a, b); r.update({"criterion": tag, "comparison": nm, "n_a": int(a.sum()), "n_b": int(b.sum()), "median_diff": ka.median_survival_time_ - kb.median_survival_time_,
                                    "RMST10_diff": round(restricted_mean_survival_time(ka, t=10) - restricted_mean_survival_time(kb, t=10), 2),
                                    "logrank_p": round(logrank_test(d[a].dur, d[b].dur, d[a].obs, d[b].obs).p_value, 3)}); bt_rows.append(r)
BT = pd.DataFrame(bt_rows); BT.to_csv(OUT + "bootstrap_v4.csv", index=False); print(BT.to_string(index=False))
# RMST horizon sensitivity (primary, top8)
for tau in (5, 8, 10):
    for nm, a, b in (("women - men", Pn.gender == "F", Pn.gender == "M"), ("sprint - endurance", Pn.main_group == "sprint", Pn.main_group == "endurance")):
        ka = KaplanMeierFitter().fit(Pn[a].dur, Pn[a].obs); kb = KaplanMeierFitter().fit(Pn[b].dur, Pn[b].obs)
        print("RMST tau", tau, nm, round(restricted_mean_survival_time(ka, t=tau) - restricted_mean_survival_time(kb, t=tau), 2))
P.to_csv(OUT + "persons_cohortC_top8.csv", index=False, encoding="utf-8-sig")
