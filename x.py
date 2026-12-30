import json,collections
from mechstudio.library.store import load_library
lib=load_library()
used=collections.defaultdict(set)
for p in ['out/bench-wro_two_wheel/job.json']:
    s=json.load(open(p,encoding='utf-8'))
    r=next(x for x in s['results'] if x['key']==s['best'])
    for c in r['report']['checks']:
        for k in c['unverified_inputs']: used[k].add(c['title'])
ids=[c['id'] for c in s['request']['components']]+['sg90']
for k,t in sorted(used.items()):
    cid,name=k.split('.',1) if '.' in k else ('request',k)
    v=lib.get(cid) and lib[cid].params.get(name)
    print(k,'|',getattr(v,'value',None),'|',getattr(v,'confidence',None),'|',len(t))
print('--- not in base best: servo/arm')
for cid in lib:
    if 'sg90' in cid:
        for n,v in lib[cid].params.items(): print(cid,n,v.value,v.confidence)
