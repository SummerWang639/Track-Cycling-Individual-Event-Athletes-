import os
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
"""Build the all-top-8-finisher cohort (individual events, Worlds 2010-2025 + Olympics 2012-2024).
Outputs appearances.csv and persons.csv in OUT. Matching threshold THR can be changed for sensitivity."""
import pandas as pd, numpy as np, re, unicodedata, sys, warnings
warnings.filterwarnings("ignore")
S = PKG + "/data/"
D = PKG + "/data/"
def toks(x):
    x = re.sub(r"\s*\([^)]*\)", "", str(x))
    x = unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower()
    return frozenset(w for w in re.sub(r"[^a-z ]", " ", x).split() if len(w) >= 2)
def sim(a, b):
    if not a or not b: return 0.0
    return len(a & b) / min(len(a), len(b)) if min(len(a), len(b)) <= 2 else len(a & b) / len(a | b)
CANON = {"1 km time trial": "Time trial", "500 m time trial": "Time trial", "Time Trial": "Time trial", "Individual pursuit": "Individual pursuit",
         "Individual Pursuit": "Individual pursuit", "Points race": "Points race", "Points Race": "Points race"}
SPR = {"Sprint", "Keirin", "Time trial"}
TEAM = {"Team sprint", "Team pursuit", "Madison", "Team Sprint", "Team Pursuit", "Madison", "Olympic Sprint"}
ALIAS = {"Edward CLANCY": "Q712919", "Nicholas KERGOZOU DE LA BOESSIERE": "Q21177487", "Joanne KIESANOWSKI": "Q325986",
         "Olga ISMAYILOVA": "Q454896", "Aksana PAPKO": "nm:Aksana Salauyeva|F", "Max NIEDERLAG": "nm:Max-David Briese|M"}
def canon(e): return CANON.get(e, e)

def build(THR=0.6, drop_frac=0.0, seed=0, birth_tol=1, merge_fix=True):
    wm = pd.read_csv(D + "medallists_clean_2012_2026.csv", encoding="utf-8-sig")
    wm = wm[~wm.event.isin(TEAM)].copy(); wm["event"] = wm.event.map(canon)
    ev = pd.read_csv(D + "events_top8.csv", encoding="utf-8-sig")
    ev = ev[~ev.athlete.isin(["Australia"])].copy()           # parsing artefact: a country name in a rank cell
    ev["year_t"] = ev.year.where(~((ev.source == "olympics") & (ev.year == 2020)), 2021); ev["event"] = ev.event.map(canon)
    ev["wikidata_id"] = ev.wikidata_id.fillna("")
    # persons known from Wikidata
    k1 = pd.concat([wm[["athlete", "gender", "wikidata_id", "birth_year"]], ev[ev.wikidata_id != ""][["athlete", "gender", "wikidata_id", "birth_year"]]])
    k1["birth_year"] = pd.to_numeric(k1.birth_year, errors="coerce")
    bio = k1.dropna(subset=["wikidata_id"]).groupby("wikidata_id").agg(name=("athlete", "first"), gender=("gender", "first"), birth_year=("birth_year", "first"))
    bio["pid"] = bio.index; bio["src"] = "wikidata"
    # persons without a Wikidata id in the new tables (name key)
    nm = ev[ev.wikidata_id == ""][["athlete", "gender"]].drop_duplicates()
    nm = nm.assign(pid="nm:" + nm.athlete + "|" + nm.gender, name=nm.athlete, birth_year=np.nan, src="name_only").set_index("pid", drop=False)
    known = pd.concat([bio[["pid", "name", "gender", "birth_year", "src"]], nm[["pid", "name", "gender", "birth_year", "src"]]])
    known["tk"] = known.name.map(toks)
    # old UCI rows (individual events, rank<=8)
    o = pd.read_csv(S + "old_worlds_elite.csv", encoding="utf-8-sig")
    o = o[~o.discipline.isin(TEAM)].copy(); o["event"] = o.discipline.map(canon)
    o["rank_n"] = pd.to_numeric(o["rank"], errors="coerce"); o = o[o.rank_n <= 8].copy()
    o["birth_est"] = 2021 - pd.to_numeric(o.age, errors="coerce"); o["tk"] = o.fullname.map(toks); o = o.reset_index(drop=True)
    if drop_frac > 0:
        o = o.sample(frac=1 - drop_frac, random_state=seed).reset_index(drop=True)
    kg = {g: known[known.gender == g] for g in "MF"}
    pid = []; score = []
    for _, r in o.iterrows():
        c = kg[r.gender]; best = None; bs = 0
        for p in c.itertuples():
            thr = THR if p.src != "name_only" else max(THR, 0.75)
            if p.src != "name_only" and not (abs(r.birth_est - p.birth_year) <= birth_tol): continue
            s = sim(r.tk, p.tk)
            if s >= thr and s > bs: best, bs = p.pid, s
        pid.append(best); score.append(bs)
    o["pid"] = pid; o["match_score"] = score
    o["match_method"] = np.where(o.pid.isna(), "uci_only_cluster", "name_birth_rule")
    # cluster the unmatched old rows
    um = o[o.pid.isna()].index.tolist(); parent = {i: i for i in um}
    def f(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for a_i, a in enumerate(um):
        for b in um[a_i + 1:]:
            ra, rb = o.loc[a], o.loc[b]
            if ra.gender == rb.gender and abs(ra.birth_est - rb.birth_est) <= birth_tol and sim(ra.tk, rb.tk) >= THR: parent[f(a)] = f(b)
    for i in um: o.at[i, "pid"] = "old:%d" % f(i)
    # appearances
    ap = []
    for r in o.itertuples():
        ap.append(dict(pid=r.pid, gender=r.gender, year_t=int(r.year), comp="worlds", event=r.event, rank=int(r.rank_n), src="uci_old", name=r.fullname, birth_est=r.birth_est))
    for r in ev.itertuples():
        p = r.wikidata_id if r.wikidata_id != "" else "nm:" + r.athlete + "|" + r.gender
        ap.append(dict(pid=p, gender=r.gender, year_t=int(r.year_t), comp=r.source, event=r.event, rank=int(r.rank), src="wikipedia", name=r.athlete, birth_est=np.nan))
    for r in wm[(wm.year <= 2020)].itertuples():
        ap.append(dict(pid=r.wikidata_id, gender=r.gender, year_t=int(r.year), comp="worlds", event=r.event, rank={"gold": 1, "silver": 2, "bronze": 3}[r.medal], src="medal_table", name=r.athlete, birth_est=np.nan))
    ap = pd.DataFrame(ap)
    # medal-table anchoring: for places 1-3 the official medal table and the UCI rows describe the same athlete.
    # If a UCI-only cluster (old:*) sits at the same event/year/sex/place as a Wikidata athlete from the medal table
    # (e.g. after a change of surname), it is merged into that Wikidata athlete.
    if merge_fix:
        key = ["comp", "event", "gender", "year_t", "rank"]
        a3 = ap[ap["rank"] <= 3]
        mt = a3[a3.src == "medal_table"][key + ["pid"]].rename(columns={"pid": "q"})
        uo = a3[(a3.src == "uci_old") & a3.pid.str.startswith("old:")][key + ["pid"]]
        pr = uo.merge(mt, on=key).drop_duplicates(["pid", "q"])
        mp = pr.groupby("pid").q.agg(lambda s: s.value_counts().index[0]).to_dict()
        o.loc[o.pid.isin(mp.keys()), "match_method"] = "medal_table_anchor"
        ap["pid"] = ap.pid.replace(mp); o["pid"] = o.pid.replace(mp)
        build.merged = mp
    # curated alias merges: UCI-only clusters that are the same person as a Wikidata / name-only athlete under a
    # different name form (name change or short form). Each pair was checked against Wikipedia (same sex, same birth year).
    if merge_fix:
        for uname, tgt in ALIAS.items():
            m1 = ap.name.eq(uname) & ap.pid.str.startswith("old:"); m2 = o.fullname.eq(uname) & o.pid.str.startswith("old:")
            if tgt in set(ap.pid):
                ap.loc[m1, "pid"] = tgt; o.loc[m2, "pid"] = tgt; o.loc[m2, "match_method"] = "alias_table"
    ap["grp"] = ap.event.map(lambda e: "sprint" if e in SPR else "endurance")
    # medals
    med = pd.concat([wm[["year", "gender", "wikidata_id"]].rename(columns={"wikidata_id": "pid"}),
                     ev[(ev.source == "olympics") & (ev["rank"] <= 3) & (ev.wikidata_id != "")][["year_t", "gender", "wikidata_id"]].rename(columns={"year_t": "year", "wikidata_id": "pid"})])
    # persons
    per = ap.groupby("pid").agg(gender=("gender", "first"), name=("name", "first")).reset_index()
    kb = known.set_index("pid")
    bo = ap[ap.src == "uci_old"].groupby("pid").birth_est.median()
    per["birth_year"] = per.pid.map(kb.birth_year); per["birth_src"] = per.pid.map(kb.src)
    m = per.birth_year.isna(); per.loc[m, "birth_year"] = per.loc[m, "pid"].map(bo).round()
    per.loc[m & per.birth_year.notna(), "birth_src"] = "uci_age_snapshot"
    # manually verified birth years for athletes without any usable birth year (see data/manual_birth_years.csv;
    # years verified against at least two independent sources); applied only where the year is missing
    mb = pd.read_csv(D + "manual_birth_years.csv", encoding="utf-8-sig").set_index("pid").birth_year
    mm = per.birth_year.isna() & per.pid.isin(mb.index)
    per.loc[mm, "birth_year"] = per.loc[mm, "pid"].map(mb); per.loc[mm, "birth_src"] = "manual_verified"
    # UCI-only athlete whose UCI-derived year was wrong (rows 2010-2012 belong to Martin Blaha, b. 1977, not a rider born 1999)
    for key, by in mb[mb.index.str.startswith("uci_only:")].items():
        mu = per.name.eq(key.split(":", 1)[1]) & per.pid.str.startswith("old:")
        per.loc[mu, "birth_year"] = by; per.loc[mu, "birth_src"] = "manual_verified"
    per["ever_medal"] = per.pid.isin(med.pid); fm = med.groupby("pid").year.min(); per["first_medal"] = per.pid.map(fm)
    per["active_2026"] = per.pid.isin(med[med.year == 2026].pid)
    return ap, per, o

if __name__ == "__main__":
    OUT = PKG + "/results/"
    ap, per, o = build()
    ap.to_csv(OUT + "appearances.csv", index=False, encoding="utf-8-sig"); per.to_csv(OUT + "persons.csv", index=False, encoding="utf-8-sig")
    print(ap.shape, per.shape, per.birth_src.value_counts(dropna=False).to_dict(), "ever medal", per.ever_medal.sum())
    print("old rows matched to a known person:", (~o.pid.str.startswith("old:")).sum(), "of", len(o), "; old-only persons:", o[o.pid.str.startswith("old:")].pid.nunique())
