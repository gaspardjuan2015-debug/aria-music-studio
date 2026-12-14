import json,time,sys
from pathlib import Path
import numpy as np,requests,soundfile as sf
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
ROOT=Path(__file__).resolve().parents[1];URL='http://127.0.0.1:18749'
s=requests.Session();c=s.get(URL+'/api/config').json();s.headers['X-Aria-Token']=c['token']
assert len(c['models'])>=2 and all(m['ready'] for m in c['models'])
with (ROOT/'tests/Aria_原創測試曲.wav').open('rb') as f:
    source=s.post(URL+'/api/upload',files={'file':('Aria_模型比較.wav',f)}).json()['source_id']
def wait(j):
    for _ in range(180):
        st=s.get(URL+'/api/jobs/'+j).json()
        if st['state'] in ('complete','failed','cancelled'):return st
        time.sleep(1)
    raise AssertionError('Timeout')
report={};signals=[]
for i,model in enumerate(m['id'] for m in c['models']):
    r=s.post(URL+'/api/jobs',json={'source_id':source,'model':model,'semitones':2,'format':'wav'});r.raise_for_status();jid=r.json()['id']
    if i==1:
        time.sleep(.7)
        r=s.post(URL+f'/api/jobs/{jid}/cancel');r.raise_for_status()
        assert wait(jid)['state']=='cancelled'
        s.post(URL+f'/api/jobs/{jid}/retry').raise_for_status()
    result=wait(jid);assert result['state']=='complete',result
    assert result['model']==model
    spec=json.loads((ROOT/'data'/jid/'job.json').read_text('utf-8'));assert spec['model']==model
    audio,rate=sf.read(ROOT/'data'/jid/'instrumental.wav');shifted,_=sf.read(ROOT/'data'/jid/'preview.wav')
    assert len(audio)==len(shifted)==44100*8
    assert np.isfinite(audio).all() and np.sqrt(np.mean(audio**2))>.0001
    signals.append(audio)
    report[model]={'id':jid,'elapsed_seconds':result['elapsed'],'duration_seconds':len(audio)/rate,'cancel_retry_tested':i==1}
    print(model,'PASS',flush=True)
assert np.sqrt(np.mean((signals[0]-signals[1])**2))>.0001,'Models returned identical audio'
report['rms_difference_between_models']=float(np.sqrt(np.mean((signals[0]-signals[1])**2)))
assert s.post(URL+'/api/jobs',json={'source_id':source,'model':'not-installed.onnx'}).status_code==400
history=s.get(URL+'/api/jobs').json()
assert all(next(x for x in history if x['id']==v['id'])['model']==k for k,v in report.items() if isinstance(v,dict))
(ROOT/'tests/model-verification.json').write_text(json.dumps(report,indent=2),'utf-8')
print(json.dumps(report,indent=2))

