import os
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
import pandas as pd, numpy as np, warnings
warnings.filterwarnings("ignore")
from scipy import stats
D = PKG + "/data/"; OUT = PKG + "/results/"
rng = np.random.default_rng(7)
TEAM = {"Team sprint", "Team pursuit", "Madison"}
SPR = {"Sprint", "Keirin", "500 m time trial", "1 km time trial"}
wm = pd.read_csv(D + "medallists_clean_2012_2026.csv", encoding="utf-8-sig"); wm = wm[~wm.event.isin(TEAM)].copy()
wm = wm.assign(comp="worlds", year_t=wm.year)[["comp", "year_t", "gender", "event", "medal", "athlete", "wikidata_id", "birth_year"]]
ev = pd.read_csv(D + "events_top8.csv", encoding="utf-8-sig"); ev = ev[(ev.source == "olympics") & (ev["rank"] <= 3) & ev.wikidata_id.notna()].copy()
ev["year_t"] = ev.year.where(ev.year != 2020, 2021)
om = ev.assign(comp="olympics", medal=ev["rank"].map({1: "gold", 2: "silver", 3: "bronze"}))[["comp", "year_t", "gender", "event", "medal", "athlete", "wikidata_id", "birth_year"]]
m = pd.concat([wm, om], ignore_index=True); m["birth_year"] = pd.to_numeric(m.birth_year, errors="coerce"); m = m.dropna(subset=["birth_year"])
m["age"] = m.year_t - m.birth_year; m["grp"] = m.event.map(lambda e: "sprint" if e in SPR else "endurance"); m["sex"] = m.gender.map({"M": "men", "F": "women"})
print("records", len(m), "athletes", m.wikidata_id.nunique(), m.groupby("comp").size().to_dict())
W = m[m.comp == "worlds"]
out = []
def cboot(df, fn, B=2000):
    ids = df.wikidata_id.unique(); g = {k: v for k, v in df.groupby("wikidata_id")}; vals = []
    for _ in range(B):
        pick = rng.choice(ids, len(ids)); x = pd.concat([g[i] for i in pick]); vals.append(fn(x))
    v = np.array(vals, float); return [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))], float(2 * min((v <= 0).mean(), (v >= 0).mean()))
# record-level medians with athlete-cluster bootstrap CI
for comp, d in (("worlds", W), ("olympics", m[m.comp == "olympics"])):
    for nm, x in (("all", d), ("men", d[d.sex == "men"]), ("women", d[d.sex == "women"]), ("men sprint", d[(d.sex == "men") & (d.grp == "sprint")]), ("men endurance", d[(d.sex == "men") & (d.grp == "endurance")]),
                  ("women sprint", d[(d.sex == "women") & (d.grp == "sprint")]), ("women endurance", d[(d.sex == "women") & (d.grp == "endurance")])):
        ci, _ = cboot(x, lambda z: z.age.median(), 1000)
        out.append({"level": "medal records", "comp": comp, "group": nm, "n_records": len(x), "n_athletes": x.wikidata_id.nunique(), "median": x.age.median(), "mean": round(x.age.mean(), 1), "median_CI_cluster_boot": [round(ci[0], 1), round(ci[1], 1)]})
T = pd.DataFrame(out); T.to_csv(OUT + "age_medians_v4.csv", index=False); print(T.to_string(index=False))
# differences with athlete-cluster bootstrap CI (medal records)
dd = []
def diff(name, d, a, b, stat="median"):
    f = (lambda z: z[a(z)].age.median() - z[b(z)].age.median())
    obs = f(d); ci, p = cboot(d, f, 2000); dd.append({"comparison": name, "diff_median": obs, "CI": [round(ci[0], 1), round(ci[1], 1)], "cluster_boot_p": round(p, 3), "n_records": len(d)})
diff("Worlds: women - men", W, lambda z: z.sex == "women", lambda z: z.sex == "men")
diff("Worlds men: sprint - endurance", W[W.sex == "men"], lambda z: z.grp == "sprint", lambda z: z.grp == "endurance")
diff("Worlds women: sprint - endurance", W[W.sex == "women"], lambda z: z.grp == "sprint", lambda z: z.grp == "endurance")
for s in ("men", "women"):
    x = m[m.sex == s]; diff(f"{s}: Olympics - Worlds", x, lambda z: z.comp == "olympics", lambda z: z.comp == "worlds")
# trend: slope of age on year, individual records, cluster bootstrap
for s in ("men", "women"):
    x = W[W.sex == s]; f = lambda z: np.polyfit(z.year_t, z.age, 1)[0]
    ci, p = cboot(x, f, 2000); dd.append({"comparison": f"Worlds {s}: slope of age on year (years per year)", "diff_median": round(f(x), 3), "CI": [round(ci[0], 3), round(ci[1], 3)], "cluster_boot_p": round(p, 3), "n_records": len(x)})
# athlete-level: age at first medal (Worlds+Olympics)
fa = m.sort_values("year_t").groupby("wikidata_id").agg(age=("age", "first"), sex=("sex", "first"), year=("year_t", "first")).reset_index()
mg = m.groupby("wikidata_id").grp.agg(lambda s: s.value_counts().index[0]); fa["grp"] = fa.wikidata_id.map(mg)
fa.to_csv(OUT + "age_first_medal_athletes.csv", index=False)
a = fa[fa.sex == "men"].age; b = fa[fa.sex == "women"].age
print("athlete level first-medal age: men median", a.median(), "n", len(a), "women", b.median(), "n", len(b), "MWU p", stats.mannwhitneyu(a, b).pvalue)
for s in ("men", "women"):
    x = fa[fa.sex == s]; sp, en = x[x.grp == "sprint"].age, x[x.grp == "endurance"].age
    print(s, "sprint median", sp.median(), len(sp), "endurance", en.median(), len(en), "MWU p", round(stats.mannwhitneyu(sp, en).pvalue, 3))
    dd.append({"comparison": f"athlete-level age at first medal, {s}: sprint - endurance", "diff_median": sp.median() - en.median(), "CI": "", "cluster_boot_p": round(stats.mannwhitneyu(sp, en).pvalue, 3), "n_records": len(x)})
dd.append({"comparison": "athlete-level age at first medal: women - men", "diff_median": b.median() - a.median(), "CI": "", "cluster_boot_p": round(stats.mannwhitneyu(b, a).pvalue, 3), "n_records": len(fa)})
DD = pd.DataFrame(dd); DD.to_csv(OUT + "age_differences_v4.csv", index=False); print(DD.to_string(index=False))
# yearly median series for the figure
m.to_csv(OUT + "medal_records_v4.csv", index=False, encoding="utf-8-sig")
