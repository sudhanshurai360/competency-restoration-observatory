"""Figure 1: the three timeliness measures. Writes ../outputs/figures/Figure_1.pdf and .png."""
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.dates as md, pandas as pd
H=Path(__file__).resolve().parent; R=H.parents[1]; F=R/"paper/outputs/figures"; F.mkdir(parents=True,exist_ok=True)
P=pd.read_parquet(R/"data/derived/wa_trueblood_panel.parquet"); O=pd.read_parquet(R/"data/derived/wa_outliers.parquet")
idx=pd.period_range("2018-01","2026-09",freq="M")
g=P[(P.stage=="restoration")&(P.setting=="inpatient")&(P.facility=="TOTAL")].set_index("period")
o=O[O.service=="restoration_inpatient"].set_index("period_mature").n_spans
f=lambda s:pd.Series(s.values,index=pd.PeriodIndex(s.index,freq="M")).astype(float).reindex(idx)
S=[("A. Long-wait count: open cases past 40 days",f(o),"Cases",(0,540),range(0,501,100)),
   ("B. Median wait among completed orders",f(g.median_days_to_completion),"Days",(0,108),range(0,101,25)),
   ("C. On-time share: completed within 7 days",f(g.pct_within_deadline),"Percent",(0,104),range(0,101,25))]
plt.rcParams.update({"font.family":"sans-serif","font.sans-serif":["Arial","Helvetica","DejaVu Sans"],"font.size":9,"pdf.fonttype":42})
fig,ax=plt.subplots(3,1,figsize=(6.5,7.0),sharex=True); x=idx.to_timestamp(); D=pd.Timestamp
for a,(t,s,yl,lim,tk) in zip(ax,S):
    a.plot(x,s.values,color="black",lw=1.6); a.set_title(t,loc="left",fontsize=9.5,fontweight="bold"); a.set_ylabel(yl); a.set_ylim(*lim); a.set_yticks(list(tk))
    a.grid(axis="y",color="0.88",lw=.6); a.set_axisbelow(True); a.axvline(D("2024-04-01"),color="0.45",lw=1,ls="--")
    for k in ("top","right"): a.spines[k].set_visible(False)
def note(a,when,s,txt,dx,dy,ha):
    v=s[pd.Period(when,"M")]; a.plot([D(when+"-01")],[v],"o",color="black",ms=4); a.annotate(txt.format(v=int(v)),(D(when+"-01"),v),xytext=(dx,dy),textcoords="offset points",ha=ha,fontsize=8.5)
note(ax[0],"2022-11",S[0][1],"{v}, November 2022",-7,2,"right"); note(ax[0],"2023-10",S[0][1],"{v}, October 2023",-7,1,"right")
note(ax[1],"2023-03",S[1][1],"{v} days, March 2023",-7,0,"right"); ax[1].axhline(7,color="black",lw=.8,ls=":"); ax[1].text(D("2018-01-15"),9,"7-day deadline",fontsize=8.5,va="bottom")
note(ax[2],"2024-03",S[2][1],"{v}%, March 2024",-7,2,"right"); note(ax[2],"2024-04",S[2][1],"{v}%, April 2024",-7,2,"right")
ax[0].text(D("2024-04-20"),520,"April 2024",fontsize=8.5,color="0.25",va="top")
ax[2].set_xlim(D("2018-01-01"),D("2026-09-15")); ax[2].xaxis.set_major_locator(md.YearLocator()); ax[2].xaxis.set_major_formatter(md.DateFormatter("%Y"))
fig.tight_layout(h_pad=1.4); fig.savefig(F/"Figure_1.pdf"); fig.savefig(F/"Figure_1.png",dpi=600); print("ok",[int(s.isna().sum()) for _,s,*_ in S])
