import json,sys
sys.path.insert(0,'/tmp/work/live/tourism-web/tourism-model'); sys.path.insert(0,'/tmp/work/langsuite')
import checker_v2 as v2
lang=sys.argv[1]
suite={t['id']:t for t in json.load(open(f'/tmp/work/langsuite/validation2-{lang}.json'))['turns']}
res=[json.loads(l) for l in open(f'/tmp/work/langsuite/results2-{lang}.jsonl') if l.strip()]
ok=0; fails=[]
for r in res:
    t=suite.get(r['id'])
    if not t: continue
    good,why=v2.check(r.get("reply") or "",t,r)
    if good: ok+=1
    else: fails.append((r['id'],why))
print(f'{lang}: {ok}/{len(res)} = {100.0*ok/len(res):.1f}%  (suite {len(suite)}, missing {len(suite)-len(res)})')
for i,w in fails: print('  FAIL',i,w)
