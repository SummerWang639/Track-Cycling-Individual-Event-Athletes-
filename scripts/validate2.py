import pandas as pd, numpy as np, re, unicodedata, warnings
warnings.filterwarnings("ignore")
S = "data/"
A = "data/"
def toks(x):
    x = re.sub(r"\s*\([^)]*\)", "", str(x)); x = unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower()
    return frozenset(w for w in re.sub(r"[^a-z ]", " ", x).split() if len(w) >= 2)
def sim(a, b):
    if not a or not b: return 0.0
    return len(a & b) / min(len(a), len(b)) if min(len(a), len(b)) <= 2 else len(a & b) / len(a | b)
TEAM = {"Team sprint", "Team pursuit", "Madison"}
MAP = {"Sprint": "Sprint", "Keirin": "Keirin", "500 m time trial": "Time Trial", "1 km time trial": "Time Trial",
       "Individual pursuit": "Individual Pursuit", "Omnium": "Omnium", "Points race": "Points Race", "Scratch": "Scratch"}
m = pd.read_csv(A + "medallists_clean_2012_2026.csv", encoding="utf-8-sig"); m = m[~m.event.isin(TEAM)].copy()
o = pd.read_csv(S + "old_worlds_elite.csv", encoding="utf-8-sig")
o["rank_n"] = pd.to_numeric(o["rank"], errors="coerce"); o["tk"] = o.fullname.map(toks)
print("old dataset disciplines by year (rows rank<=8, individual):")
oi = o[~o.discipline.isin(["Team Sprint", "Team Pursuit", "Madison", "Olympic Sprint"]) & (o.rank_n <= 8)]
print(oi.groupby("year").discipline.nunique().to_dict())
# (a) medal table vs old dataset, 2012-2020
mm = m[(m.year <= 2020)].copy(); mm["disc"] = mm.event.map(MAP)
rank_of = {"gold": 1, "silver": 2, "bronze": 3}
res = []
for r in mm.itertuples():
    if pd.isna(r.disc):
        res.append(("no_discipline_in_old_data", r.event, r.year)); continue
    c = o[(o.year == r.year) & (o.gender == r.gender) & (o.discipline == r.disc) & (o.rank_n == rank_of[r.medal])]
    tk = toks(r.athlete)
    if len(c) == 0: res.append(("no_row", r.event, r.year))
    elif any(sim(tk, k) >= .6 for k in c.tk): res.append(("match", r.event, r.year))
    else: res.append(("mismatch", r.event, r.year))
R = pd.DataFrame(res, columns=["status", "event", "year"])
print("\n(a) 2012-2020 individual medal rows:", len(R)); print(R.status.value_counts().to_string())
print(R[R.status != "match"].groupby(["status", "event"]).year.agg(lambda s: sorted(set(s))).to_string())
R.to_csv("results/validation_old_vs_medals.csv", index=False, encoding="utf-8-sig")
# (b) birth-year agreement for matched medallists (old age-based estimate vs wikidata)
mm2 = []
for r in mm.dropna(subset=["birth_year"]).itertuples():
    if pd.isna(r.disc): continue
    c = o[(o.year == r.year) & (o.gender == r.gender) & (o.discipline == r.disc) & (o.rank_n == rank_of[r.medal])]
    tk = toks(r.athlete)
    for x in c.itertuples():
        if sim(tk, x.tk) >= .6:
            mm2.append((2021 - pd.to_numeric(x.age, errors="coerce")) - r.birth_year); break
d = pd.Series(mm2).dropna(); print("\n(b) birth-year estimate diff (old age-based minus Wikidata), n=%d" % len(d)); print(d.value_counts().sort_index().to_string())
# (c) false-merge risk: one old person-key matching >1 cohort person
bio = pd.concat([m[["wikidata_id", "athlete", "gender", "birth_year"]]]).drop_duplicates("wikidata_id")
bio["tk"] = bio.athlete.map(toks)
oo = o[o.rank_n <= 8].copy(); oo["birth_est"] = 2021 - pd.to_numeric(oo.age, errors="coerce")
keys = oo.drop_duplicates(["fullname", "gender", "birth_est"])
multi = 0; names_multi = []
for k in keys.itertuples():
    c = bio[(bio.gender == k.gender) & ((bio.birth_year - k.birth_est).abs() <= 1)]
    hit = [x.wikidata_id for x in c.itertuples() if sim(k.tk, x.tk) >= .6]
    if len(hit) > 1: multi += 1; names_multi.append((k.fullname, hit))
print("\n(c) old person-keys:", len(keys), " matching >1 cohort person:", multi, names_multi[:10])
