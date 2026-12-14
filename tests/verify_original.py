import hashlib,json,time,sys
from pathlib import Path
import requests,soundfile as sf
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
ROOT=Path(__file__).resolve().parents[1];URL='http://127.0.0.1:18749'
SOURCE='https://www.youtube.com/watch?v=aqz-KE-bpKQ'
s=requests.Session();s.headers['X-Aria-Token']=s.get(URL+'/api/config').json()['token']
def wait(jid):
    for _ in range(300):
        x=s.get(URL+'/api/jobs/'+jid).json()
        if x['state'] in ('complete','failed','cancelled'):return x
        time.sleep(1)
    raise AssertionError('Timed out')
def create():
    r=s.post(URL+'/api/jobs',json={'url':SOURCE,'action':'original','model':'not-installed.onnx','semitones':9});r.raise_for_status();return r.json()['id']
jid=create();x=wait(jid);assert x['state']=='complete',x
p=ROOT/'data'/jid
raw=Path(json.loads((p/'source-cache.json').read_text('utf-8'))['path'])
export=p/x['export']
assert not x['remuxed'],'Expected audio-only test source'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(raw)==digest(export),'Original download was modified'
assert x['model'] is None and x['semitones']==0
assert not x['separation_applied'] and not x['pitch_applied']
assert not (p/'stems').exists() and not (p/'shifted.wav').exists()
log=(p/'worker.log').read_text('utf-8',errors='replace')
assert 'Loading model' not in log and 'Separation duration' not in log
assert sf.info(p/'original.wav').duration>500
r=s.get(URL+f'/api/jobs/{jid}/audio/export?download=true');assert r.status_code==200 and hashlib.sha256(r.content).hexdigest()==digest(raw)
assert s.get(URL+f'/api/jobs/{jid}/audio/original',headers={'Range':'bytes=0-999'}).status_code==206
cached_jid=create();y=wait(cached_jid);assert y['state']=='complete' and y['source_cached'],y
assert not list((ROOT/'data'/cached_jid).glob('download.*'))
assert digest(ROOT/'data'/cached_jid/y['export'])==digest(raw)
cancel_jid=create();time.sleep(.25);s.post(URL+f'/api/jobs/{cancel_jid}/cancel').raise_for_status();assert wait(cancel_jid)['state']=='cancelled'
s.post(URL+f'/api/jobs/{cancel_jid}/retry').raise_for_status();z=wait(cancel_jid);assert z['state']=='complete' and z['action']=='original'
report={'first_job':jid,'cached_job':cached_jid,'cancel_retry_job':cancel_jid,'source':SOURCE,
    'source_format':x['original_format'],'duration':x['duration'],'source_sha256':digest(raw),
    'byte_identical_export':True,'model_not_required':True,'no_separation_or_pitch':True,'cache_reused':True,'cancel_retry':True}
(ROOT/'tests/original-verification.json').write_text(json.dumps(report,indent=2),'utf-8')
print(json.dumps(report,indent=2))
