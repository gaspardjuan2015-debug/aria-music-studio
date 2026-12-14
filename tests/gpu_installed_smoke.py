import json,time
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1]
record=json.loads((ROOT/'tests/gpu-current-upgrade.json').read_text('utf-8-sig'))
url=record['url'];s=requests.Session();s.trust_env=False
cfg=s.get(url+'/api/config').json();assert cfg['hardware']['mode']=='cuda'
s.headers['X-Aria-Token']=cfg['token']
with (ROOT/'tests/Aria_原創測試曲.wav').open('rb') as f:
    r=s.post(url+'/api/upload',files={'file':('GPU 加速驗證.wav',f)});r.raise_for_status();sid=r.json()['source_id']
r=s.post(url+'/api/jobs',json={'source_id':sid,'model':'UVR-MDX-NET-Inst_HQ_3.onnx','semitones':2,'format':'wav'});r.raise_for_status();jid=r.json()['id']
for _ in range(240):
    st=s.get(url+'/api/jobs/'+jid).json()
    if st['state'] in ('complete','failed','cancelled'):break
    time.sleep(.5)
assert st['state']=='complete' and st['compute']=='cuda' and 'CUDAExecutionProvider' in st['providers'],st
report={k:st.get(k) for k in ('id','state','compute','providers','engine','elapsed','separation_seconds','fallback_reason')}
report.update(url=url,source_id=sid)
(ROOT/'tests/gpu-installed-smoke.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(report,ensure_ascii=True,indent=2),flush=True)
