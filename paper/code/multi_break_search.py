"""The best-fitting 0 to 7 level shifts in the on-time share (at least 5 months apart, no trends), found by dynamic
programming. Writes ../outputs/multi_break_results.json."""
import json, sys, numpy as np, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import its_analysis as ITS
g = ITS.series().dropna(subset=["comp"]).reset_index(drop=True)
y = g.comp.values.astype(float); P=list(g.period.astype(str)); n=len(y)
h=5
cs=np.r_[0,np.cumsum(y)]; cs2=np.r_[0,np.cumsum(y*y)]
def ssr(i,j):
    m=j-i; s=cs[j]-cs[i]; return cs2[j]-cs2[i]-s*s/m
M=7
INF=1e18
best=np.full((M+1,n+1),INF); arg=np.zeros((M+1,n+1),int)
for j in range(h,n+1): best[0,j]=ssr(0,j)
for m in range(1,M+1):
    for j in range((m+1)*h,n+1):
        for k in range(m*h,j-h+1):
            v=best[m-1,k]+ssr(k,j)
            if v<best[m,j]: best[m,j]=v; arg[m,j]=k
out=[]
for m in range(0,M+1):
    S=best[m,n]; k=2*m+1
    bic=n*np.log(S/n)+k*np.log(n)
    bks=[]; j=n
    for mm in range(m,0,-1):
        j=arg[mm,j]; bks.append(j)
    bks=sorted(bks)
    segs=[0]+bks+[n]; means=[round(y[segs[i]:segs[i+1]].mean(),1) for i in range(len(segs)-1)]
    print(m, round(S), round(bic,1), [P[b] for b in bks], means)
    out.append({"breaks":m,"ssr":round(float(S)),"bic":round(float(bic),1),"months":[P[b] for b in bks],"segment_means":[float(v) for v in means]})
(Path(__file__).resolve().parents[1]/"outputs"/"multi_break_results.json").write_text(json.dumps(out,indent=1)+"\n")
