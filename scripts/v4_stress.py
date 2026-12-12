import os
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
import pandas as pd, numpy as np, warnings
warnings.filterwarnings("ignore")
from lifelines import KaplanMeierFitter, CoxPHFitter
from lifelines.utils import median_survival_times, restricted_mean_survival_time
src=open(os.path.join(HERE, "v4_analysis.py")).read()
ns={"pd":pd,"np":np,"END":2025}
exec(src[src.index("def spans"):src.index("def km")],ns); spans=ns["spans"]
OUT=PKG+"/results/"
ap=pd.read_csv(OUT+"appearances.csv",encoding="utf-8-sig"); per=pd.read_csv(OUT+"persons.csv",encoding="utf-8-sig")
rng=np.random.default_rng(7)
def kms(d):
    k=KaplanMeierFitter().fit(d.dur,d.obs); return k.median_survival_time_, restricted_mean_survival_time(k,t=10)
# 1. worst case: fraction f of old-only persons are fragments of known (id) persons of same gender, |birth diff|<=1
old=per[per.pid.str.startswith("old:")]; known=per[~per.pid.str.startswith("old:")]
rows=[]
for f in (0,0.1,0.25,0.5):
    meds=[];rms=[];ns_=[]
    for r in range(40 if f else 1):
        m={}
        for _,o in old.sample(frac=f,random_state=int(rng.integers(1e9))).iterrows():
            c=known[(known.gender==o.gender)&((known.birth_year-o.birth_year).abs()<=1)]
            if len(c): m[o.pid]=c.sample(1,random_state=int(rng.integers(1e9))).pid.iloc[0]
        a=ap.copy(); a["pid"]=a.pid.replace(m)
        p2=per[~per.pid.isin(m)]
        d=spans(a,p2); d=d[~d.ltr]; md,rm=kms(d); meds.append(md); rms.append(rm); ns_.append(len(d))
    rows.append({"share_of_old_only_persons_merged":f,"reps":len(meds),"n_persons_mean":np.mean(ns_),"KM_median_min":min(meds),"KM_median_max":max(meds),"RMST10_mean":round(np.mean(rms),2),"RMST10_range":f"{min(rms):.2f}-{max(rms):.2f}"})
    print(rows[-1],flush=True)
pd.DataFrame(rows).to_csv(OUT+"worstcase_merge_v4.csv",index=False)
# 2. age measurement error
d0=spans(ap,per); d0=d0[~d0.ltr].dropna(subset=["age_first"]).copy(); d0["T"]=d0.dur+1
isold=d0.pid.str.startswith("old:").values
def hr(d):
    return CoxPHFitter().fit(d[["T","obs","female","endurance","age_first","year_first_c"]],"T","obs").hazard_ratios_["age_first"]
res=[{"scenario":"observed","mean":hr(d0),"p2.5":np.nan,"p97.5":np.nan}]
for name,mask in (("noise +-1 on all birth years",np.ones(len(d0),bool)),("noise +-1 on UCI-estimated birth years only",isold)):
    h=[]
    for r in range(300):
        d=d0.copy(); e=rng.integers(-1,2,len(d))*mask; d["age_first"]=d.age_first+e; h.append(hr(d))
    res.append({"scenario":name,"mean":np.mean(h),"p2.5":np.percentile(h,2.5),"p97.5":np.percentile(h,97.5)}); print(res[-1],flush=True)
print(res[0]); pd.DataFrame(res).to_csv(OUT+"age_noise_hr_v4.csv",index=False)
