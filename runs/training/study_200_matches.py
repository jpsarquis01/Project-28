import sys, json
sys.path.insert(0,'src')
from replay_highlights.fps import simulate
from replay_highlights.detect import detect
from replay_highlights.select import our_method, simple_rule
from replay_highlights.compare import stats
from replay_highlights.train import match_report, fitness
rows=[]
for s in range(1,201):
    r=match_report(s,None); r['fit']=fitness(r)
    m=simulate(s,180.0); mo=detect(m.inputs,m.events)
    o,_=our_method(mo,180.0,5); si=simple_rule(mo,5)
    r['ours']=stats(o); r['simple']=stats(si)
    rows.append(r)
json.dump(rows,open('runs/training/study_200_matches.json','w'))
rows.sort(key=lambda r:-r['fit'])
for r in rows[:8]: print(r['seed'],r['fit'],r['top5'],r['players'],r['lead_changes'],r['spread'],r['tags'].get('spin360',0),r['tags'].get('triple_kill',0))
import statistics as st
for k in ['repeated_s','overlapping_pairs','footage_s']:
    print(k,'simple',round(st.mean(r['simple'][k] for r in rows),2),'ours',round(st.mean(r['ours'][k] for r in rows),2))
print('seeds where simple repeats footage', sum(r['simple']['repeated_s']>0 for r in rows), 'ours', sum(r['ours']['repeated_s']>0 for r in rows))
print('seed111 rank', [r['seed'] for r in rows].index(111)+1)
