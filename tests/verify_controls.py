import json,time,sys
from pathlib import Path
import requests,soundfile as sf,numpy as np
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
ROOT=Path(__file__).resolve().parents[1]
URL='http://127.0.0.1:18749'
s=requests.Session();s.headers['X-Aria-Token']=s.get(URL+'/api/config').json()['token']
report={}
def wait(jid):
    for _ in range(180):
        x=s.get(URL+'/api/jobs/'+jid).json()
        if x['state'] in ('failed','cancelled','complete'):return x
        time.sleep(1)
    raise AssertionError('Timeout')
with (ROOT/'tests/Aria_原創測試曲.wav').open('rb') as f:
    source=s.post(URL+'/api/upload',files={'file':('測試.wav',f)}).json()['source_id']
j=s.post(URL+'/api/jobs',json={'source_id':source,'semitones':-2,'format':'mp3'});j.raise_for_status();jid=j.json()['id']
assert s.post(URL+'/api/jobs',json={'source_id':source}).status_code==409
time.sleep(.7)
assert s.post(URL+f'/api/jobs/{jid}/cancel').status_code==200
assert wait(jid)['state']=='cancelled'
assert s.post(URL+f'/api/jobs/{jid}/retry').status_code==200
x=wait(jid);assert x['state']=='complete',x
mp3=sf.info(ROOT/'data'/jid/x['export']);assert abs(mp3.duration-8)<.05
report['cancel_retry_mp3']={'id':jid,'duration':mp3.duration,'elapsed':x['elapsed']}
j=s.post(URL+'/api/jobs',json={'source_id':source,'semitones':0,'format':'flac'}).json()['id']
x=wait(j);assert x['state']=='complete',x
a,rate=sf.read(ROOT/'data'/j/'instrumental.wav');b,_=sf.read(ROOT/'data'/j/'preview.wav')
assert np.array_equal(a,b),'Zero shift modified stem'
assert sf.info(ROOT/'data'/j/x['export']).format=='FLAC'
report['zero_shift_flac']={'id':j,'duration':len(b)/rate}
bad=s.post(URL+'/api/upload',files={'file':('broken.wav',b'not-audio')}).json()['source_id']
j=s.post(URL+'/api/jobs',json={'source_id':bad}).json()['id'];x=wait(j);assert x['state']=='failed'
report['corrupt_audio_error']=j
j=s.post(URL+'/api/jobs',json={'url':'https://www.youtube.com/watch?v=BaW_jenozKc'}).json()['id'];x=wait(j);assert x['state']=='failed'
assert x.get('error') and x.get('detail')
report['unavailable_url_error']=j
(ROOT/'tests/controls-verification.json').write_text(json.dumps(report,indent=2),'utf-8')
print(json.dumps(report,indent=2))
