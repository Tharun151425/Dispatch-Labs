"""Deterministic one-wave freight planning. Identical engine in CPython and WebAssembly."""
import heapq
import itertools
import math
import random
import re
import time
from collections import defaultdict
from functools import lru_cache

SPEED = {"motorway":42, "trunk":36, "primary":30, "secondary":26, "tertiary":23, "residential":18}
CAPACITY = 8

def normalize(raw):
    clean = " ".join(raw.split())
    for pattern, value in [(r"\b2nd\s+ne\s+cross\b","2nd Cross"),(r"\bcr\b\.?","Cross"),
                           (r"\bnr\b\.?","near"),(r"\bopp\b\.?","opposite"),
                           (r"\bkoramangla\b","Koramangala"),(r"\bbangalore\b","Bengaluru"),
                           (r"\bmandir ke paas\b","near the temple")]:
        clean = re.sub(pattern,value,clean,flags=re.I)
    clean = re.sub(r"\s*,\s*",", ",clean)
    incomplete = re.search(r"\s*[-–]\s*\d{1,5}$", clean)
    return {"clean":clean[:incomplete.start()].strip() if incomplete else clean,
            "warning":"Incomplete PIN removed. Confirm the entrance on the map." if incomplete else "Confirm the entrance on the map to resolve the address."}

class Network:
    def __init__(self, data):
        self.data = data
        self.nodes = data["nodes"]
        self.adj = [[] for _ in self.nodes]
        for a,b,m,c,*_ in data["edges"]:
            self.adj[a].append((b,m,m*3.6/SPEED.get(c,18)))
    def nearest(self,lat,lon):
        return min(range(len(self.nodes)),key=lambda i:(self.nodes[i][0]-lat)**2+((self.nodes[i][1]-lon)*.975)**2)
    def locality(self,node):
        lat,lon=self.nodes[node]
        return min(self.data["places"],key=lambda p:(p[1]-lat)**2+(p[2]-lon)**2)[0]
    def search(self,src,by_distance=False,cutoff=math.inf,targets=None,parents=False):
        seen={src:0}; prev={}; lengths={src:0}; queue=[(0,src)]
        remaining=set(targets) if targets else None
        while queue:
            val,a=heapq.heappop(queue)
            if val!=seen[a]: continue
            if remaining is not None:
                remaining.discard(a)
                if not remaining: break
            for b,m,s in self.adj[a]:
                cost=val+(m if by_distance else s)
                if cost<=cutoff and cost<seen.get(b,math.inf):
                    seen[b]=cost; lengths[b]=lengths[a]+m
                    if parents: prev[b]=a
                    heapq.heappush(queue,(cost,b))
        return seen,lengths,prev
    @lru_cache(maxsize=32)
    def catchment(self,node):
        return self.search(node,True,5000)[0]
    def path(self,a,b):
        if a==b:return [a]
        _,_,parents=self.search(a,targets=[b],parents=True)
        path=[b]
        while path[-1]!=a:path.append(parents[path[-1]])
        return path[::-1]
    def hubs(self,seed,count):
        rng=random.Random(seed)
        center=self.nearest(12.972,77.599)
        pool=list(self.catchment(center))
        rng.shuffle(pool); chosen=[]
        for n in pool:
            lat,lon=self.nodes[n]
            if all((lat-self.nodes[j][0])**2+(lon-self.nodes[j][1])**2>.008**2 for j in chosen):
                chosen.append(n)
                if len(chosen)==count:break
        return [dict(id=f"H{i+1:02}",node=n,name=self.locality(n),capacity=rng.randint(38,48),booked=rng.randint(4,10),base=60,beta=150,source="Synthetic candidate") for i,n in enumerate(chosen)]
    def order(self,hubs,seed,index,manual=None):
        if not hubs:raise ValueError("Place at least one hub first.")
        rng=random.Random(seed*100003+index*997)
        h=rng.choice(hubs)
        if manual:
            lat,lon,raw=manual
            if not raw.strip(): raise ValueError("Enter an address.")
            n=self.nearest(lat,lon);pt=self.nodes[n]
            if math.hypot((lat-pt[0])*111000,(lon-pt[1])*108000)>300:raise ValueError("Pin is over 300 m from a routable street.")
            if not any(n in self.catchment(x["node"]) for x in hubs):raise ValueError("Pin is outside every hub’s 5 km road catchment.")
        else:
            pool=[n for n,d in self.catchment(h["node"]).items() if 150<=d<=rng_limit(index)]
            if not pool:pool=list(self.catchment(h["node"]))
            n=rng.choice(sorted(pool)); loc=self.locality(n)
            raw=f"Flat {rng.randint(1,9)}0{rng.randint(1,5)}, {rng.choice(['2nd ne cross','3rd Cr.','4th Cross'])}, {rng.choice(['nr. the bus stop','opp. the market','nr. Hanuman Temple'])}, {loc}, Bangalore"
        return dict(id=f"P{index+1:03}",node=n,name=self.locality(n),raw=raw,clean=normalize(raw)["clean"],units=rng.choice([1,1,2]),service=rng.choice([60,90,120]),source="Confirmed pin" if manual else "Synthetic order")
def rng_limit(i):return 1600+((i*673)%2100)

class Planner:
    def __init__(self,net,hubs,orders,deadline,factor):
        self.net,self.hubs,self.orders=net,hubs,orders
        self.deadline=deadline*60
        self.points=[x["node"] for x in hubs+orders]
        self.legs={}
        for n in set(self.points):
            times,meters,_=net.search(n,targets=self.points)
            for b in set(self.points):
                if b in times:self.legs[n,b]=(math.ceil(times[b]*factor),round(meters[b]))
        self.spare=[h["capacity"]-h["booked"] for h in hubs]
        self.delay=[math.ceil(h["base"]+h["beta"]*h["booked"]/h["capacity"]) for h in hubs]
        self.eligible=[[o["node"] in net.catchment(h["node"]) for o in orders] for h in hubs]
    def trip(self,h,seq):
        start=self.hubs[h]["node"]; current=start; elapsed=self.delay[h]; meters=0; load=0; visits=[]
        for i in seq:
            o=self.orders[i]; load+=o["units"]; leg=self.legs.get((current,o["node"]))
            if not self.eligible[h][i] or load>min(CAPACITY,self.spare[h]) or not leg:return None
            seconds,m=leg; elapsed+=seconds+o["service"]; meters+=m;current=o["node"]
            if elapsed>self.deadline:return None
            visits.append(dict(i=i,eta=elapsed,drive=seconds,load=load))
        ret=self.legs.get((current,start))
        if not ret:return None
        return dict(h=h,seq=seq,visits=visits,load=load,latest=elapsed,seconds=elapsed+ret[0],meters=meters+ret[1],back=ret[0])
    def score(self,routes):
        return (len({r["h"] for r in routes}),len(routes),max((r["latest"] for r in routes),default=0),sum(r["meters"] for r in routes))
    def greedy(self,allowed,merge,hardest=False):
        used=[0]*len(self.hubs); routes=[]; missed=[]
        ids=list(range(len(self.orders)))
        if hardest: ids.sort(key=lambda i:(sum(self.eligible[h][i] for h in allowed),-self.orders[i]["units"]))
        for i in ids:
            candidates=[r for h in allowed if used[h]+self.orders[i]["units"]<=self.spare[h] and (r:=self.trip(h,[i]))]
            if not candidates:missed.append(i);continue
            r=min(candidates,key=lambda r:(r["latest"],r["h"])); h=r["h"]; used[h]+=r["load"]
            options=[]
            if merge:
                for j,old in enumerate(routes):
                    if old["h"]!=h:continue
                    for pos in range(len(old["seq"])+1):
                        seq=old["seq"][:pos]+[i]+old["seq"][pos:]
                        new=self.trip(h,seq)
                        if new:options.append((new["meters"]-old["meters"],j,pos,new))
            if options:
                _,j,_,new=min(options,key=lambda x:x[:3]);routes[j]=new
            else:routes.append(r)
        return routes,missed
    def solve(self):
        nh=len(self.hubs);n=len(self.orders);allh=list(range(nh))
        singles,miss=self.greedy(allh,False);combined,other=self.greedy(allh,True)
        best=combined;missing=other;total=sum(o["units"] for o in self.orders)
        lb=next((k for k in range(nh+1) if sum(sorted(self.spare,reverse=True)[:k])>=total),nh+1)
        reason=""
        if lb>nh:reason="Parcel demand exceeds the total spare capacity of all hubs."
        bad=[o["id"] for i,o in enumerate(self.orders) if not any(self.trip(h,[i]) for h in allh)]
        if bad:reason="No eligible on-time trip for "+", ".join(bad[:8])+(".")
        exact=False;end=time.monotonic()+1.4
        if not reason:
            for k in range(lb,nh+1):
                for subset in itertools.combinations(allh,k):
                    if time.monotonic()>end:break
                    if sum(self.spare[h] for h in subset)<total:continue
                    if any(not any(self.eligible[h][i] for h in subset) for i in range(n)):continue
                    cand,lost=self.greedy(subset,True,True)
                    if (len(lost),self.score(cand))<(len(missing),self.score(best)):best,missing=cand,lost
                if (not missing and len({r["h"] for r in best})<=k) or time.monotonic()>end:break
            if n<=14:
                try:best,exact=self.exhaustive(best if not missing else None,time.monotonic()+2.2)
                except TimeoutError:pass
                if exact and best is None:best=[];reason="No complete allocation satisfies capacity and delivery time."
                if best is not None and sum(len(r["seq"]) for r in best)==n:missing=[]
        if reason or missing:best=[]
        status="Infeasible" if reason else "Search limit" if missing else "Proven optimum" if exact else "Best found"
        if missing and not reason:reason="The bounded search found no complete allocation. Increase capacity or the delivery promise."
        return best,status,reason,[(singles,miss),(combined,other)],lb
    def exhaustive(self,incumbent,end):
        n=len(self.orders);choices=[[] for _ in range(n)]
        def check():
            if time.monotonic()>end:raise TimeoutError()
        for h in range(len(self.hubs)):
            def extend(seq,mask):
                check()
                for i in range(n):
                    if mask>>i&1:continue
                    new=self.trip(h,seq+[i])
                    if new:
                        m=mask|(1<<i)
                        for j in new["seq"]:choices[j].append((m,new))
                        extend(new["seq"],m)
            extend([],0)
        best=incumbent;score=self.score(best) if best is not None else (math.inf,)*4
        used=[0]*len(self.hubs);target=(1<<n)-1
        for options in choices:options.sort(key=lambda x:(-len(x[1]["seq"]),x[1]["latest"]))
        def select(mask,path):
            nonlocal best,score
            check()
            if mask==target:
                s=self.score(path)
                if s<score:best=path[:];score=s
                return
            active=sum(v>0 for v in used)
            if active>score[0] or (active==score[0] and len(path)>=score[1]):return
            i=min((i for i in range(n) if not mask>>i&1),key=lambda j:len(choices[j]))
            for m,r in choices[i]:
                h=r["h"]
                if m&mask or used[h]+r["load"]>self.spare[h]:continue
                used[h]+=r["load"];path.append(r);select(mask|m,path);path.pop();used[h]-=r["load"]
        try:select(0,[])
        except TimeoutError:
            if best is None:raise
            return best,False
        return best,True
    def metrics(self,routes):
        hubs,drivers,last,meters=self.score(routes);hours=sum(r["seconds"] for r in routes)/3600
        return dict(hubs=hubs,drivers=drivers,latest=last,km=round(meters/1000,2),cost=round(hubs*100+hours*90+meters/40000*100),served=sum(len(r["seq"]) for r in routes),util=round(100*sum(r["load"] for r in routes)/(drivers*CAPACITY)) if drivers else 0)
    def result(self):
        start=time.monotonic();routes,status,reason,baselines,lb=self.solve()
        ids=set();work=[0]*len(self.hubs)
        for r in routes:
            assert self.trip(r["h"],r["seq"])==r
            assert not ids.intersection(r["seq"])
            ids.update(r["seq"]);work[r["h"]]+=r["load"]
            ns=[self.hubs[r["h"]]["node"]]+[self.orders[i]["node"] for i in r["seq"]]+[self.hubs[r["h"]]["node"]]
            r["legs"]=[self.net.path(a,b) for a,b in zip(ns,ns[1:])]
        assert all(w<=c for w,c in zip(work,self.spare))
        if status in ("Best found","Proven optimum"):assert len(ids)==len(self.orders)
        return dict(routes=routes,status=status,reason=reason,metrics=self.metrics(routes),baselines=[self.metrics(r) for r,_ in baselines],hubBound=lb,elapsed=round(time.monotonic()-start,3))

def action(net,p):
    op=p["op"]
    if op=="normalize":return normalize(p["raw"])
    if op=="hubs":return net.hubs(p["seed"],p["count"])
    if op=="import":
        rows=p["rows"]
        if not isinstance(rows,list) or len(rows)>2000:raise ValueError("Use a JSON array of at most 2,000 rows.")
        hubs=[]; rejects=0; used=set()
        south,west,north,east=net.data["bbox"]
        for row in rows:
            try:
                lat,lon=float(row["lat"]),float(row["lon"])
                if not (south<=lat<=north and west<=lon<=east):raise ValueError()
                if not all(isinstance(row[k],str) and row[k].strip() for k in ("name","role","date","url")) or not row["url"].startswith("https://"):raise ValueError()
                node=net.nearest(lat,lon);a,b=net.nodes[node]
                if node in used or math.hypot((lat-a)*111000,(lon-b)*108000)>300:raise ValueError()
                if len(hubs)>=10:raise ValueError()
                hubs.append(dict(id=f"H{len(hubs)+1:02}",node=node,name=row["name"][:80],capacity=45,booked=6,base=60,beta=150,source="Imported candidate",provenance={k:row[k] for k in ("role","date","url")}));used.add(node)
            except (KeyError,TypeError,ValueError):rejects+=1
        if not hubs:raise ValueError("No valid sites inside the central Bengaluru road extract.")
        return {"hubs":hubs,"rejected":rejects}
    if op=="orders":return [net.order(p["hubs"],p["seed"],p.get("start",0)+j,p.get("manual")) for j in range(p["count"])]
    if op=="solve":return Planner(net,p["hubs"],p["orders"],p["deadline"],p["factor"]).result()
    raise ValueError("Unknown operation")
