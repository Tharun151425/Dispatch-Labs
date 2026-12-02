import json,sys,time
from pathlib import Path
dist=Path(__file__).resolve().parents[1]/"dist"
sys.path.insert(0,str(dist))
from engine import Network,Planner
g=json.loads((dist/"graph.json").read_text())
net=Network(g)
seed=375
h=net.hubs(seed,6)
orders=[net.order(h,seed,i) for i in range(12)]
def run():
 p=Planner(net,h,orders,20,1)
 r=p.result()
 print(r["status"],r["metrics"],r["reason"],flush=True)
 (dist/"demo.json").write_text(json.dumps(dict(state=dict(seed=seed,wave=seed,hubs=h,orders=orders),plan=r,deadline=20,factor="1"),separators=(",",":")),encoding="utf-8")
 (dist/"graph-source.json").write_text(json.dumps({k:v for k,v in g.items() if k not in ("nodes","edges","areas","places")},indent=2),encoding="utf-8")
if __name__=="__main__":run()
