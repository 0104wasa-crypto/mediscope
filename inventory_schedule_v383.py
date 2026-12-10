"""V3.8.3 scheduling: do not starve unstarted facilities behind generic backlog.
No added network authority. HTTP roots are already supported by the V3.8
transport; only literal master roots are used and redirects remain review-only.
"""
from site_inventory_v38 import canonical,origin,classify
from inventory_priority_v382 import RankedInventory,edge_score
from pilot_v15 import blind_meta

def rank(inv,rows,observations):
    by={o['facility']['facility_id']:o for o in observations}
    if len(by)!=len(observations) or set(by)!={r['facility_id'] for r in rows}:raise ValueError('cohort drift')
    new=[];high=[];backlog=[]
    for r in rows:
        fid=r['facility_id'];o=by[fid]
        if o['facility']!=blind_meta(r):raise ValueError('master drift')
        nxt=inv.next(fid)
        if nxt is None:continue
        root=inv.root(fid)
        if not root.startswith(('http://','https://')):continue
        links={};same_pages=0
        for p in o['pages']:
            s=canonical(root,p['url'])
            if not s or origin(s)!=origin(root):continue
            same_pages+=1
            for e in p.get('observed_links',[]):
                u=canonical(s,e.get('url',''));label=e.get('link_label','')
                if not u or u==root or classify(root,u,label,'html')!='pending':continue
                kind='pdf' if u.lower().endswith('.pdf') else 'html'
                score=edge_score(u,kind,label,s)
                links[u]=max(score,links.get(u,0))
        n=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(fid,)).fetchone()[0]
        if n==0:
            strong=sum(v>=700 for v in links.values())
            new.append((-strong,-int(same_pages>0),-len(links),fid,r,len(links)))
        else:
            es=inv.db.execute('SELECT label,source FROM edge WHERE fid=? AND url=?',(fid,nxt['url'])).fetchall()
            priority=max([edge_score(nxt['url'],nxt['kind'],e['label'],e['source']) for e in es] or [0])
            item=(-priority,n,fid,r,len(links))
            (high if priority>=700 else backlog).append(item)
    new.sort(key=lambda x:x[:4]);high.sort(key=lambda x:x[:3]);backlog.sort(key=lambda x:x[:3])
    # Reserve at least three of the first four slots for unstarted facilities
    # if enough remain. Strong pending recruitment links get one early slot.
    first=high[:1] if new else high
    return [(x[-2],x[-1]) for x in first+new+(high[1:] if new else [])+backlog]

def main():
    import pilot_inventory_v381 as pilot
    pilot.Inventory=RankedInventory
    pilot.rank=rank
    pilot.main()
if __name__=='__main__':main()
