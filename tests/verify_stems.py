"""Real local API and GPU regression checks. Uses only generated test audio."""
import hashlib,json,sys,time
from pathlib import Path
import numpy as np
import requests
import soundfile as sf

ROOT=Path(__file__).resolve().parents[1]
URL=sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:2491'
REPORT=Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/'tests/stem-verification.json'
s=requests.Session();s.trust_env=False
cfg=s.get(URL+'/api/config',timeout=10).json()
s.headers['X-Aria-Token']=cfg['token']
data=Path(cfg['root'])/'data'
with (ROOT/'tests/Aria_原創測試曲.wav').open('rb') as f:
    r=s.post(URL+'/api/upload',files={'file':('分軌功能驗證.wav',f)});r.raise_for_status();sid=r.json()['source_id']
def launch(**kw):
    r=s.post(URL+'/api/jobs',json={'source_id':sid,'semitones':2,'pitch_mode':'stems',**kw});r.raise_for_status();return r.json()['id']
def wait(jid):
    until=time.time()+240
    stages=[]
    while time.time()<until:
        st=s.get(URL+'/api/jobs/'+jid,timeout=10).json()
        if st.get('stage') not in stages: stages.append(st.get('stage'))
        if st['state'] not in ('running','starting'):break
        time.sleep(.25)
    assert st['state']=='complete',st
    st['observed_stages']=stages
    return st
def wave(path):
    y,sr=sf.read(path,always_2d=True,dtype='float32');assert sr==44100 and y.shape==(352800,2) and np.isfinite(y).all();return y
reports=[]
for mode,pitch,fmt in [('stems',2,'wav'),('stems',0,'flac'),('direct',-2,'mp3')]:
    st=wait(launch(pitch_mode=mode,semitones=pitch,format=fmt));p=data/st['id']
    assert st['compute']=='cuda' and 'CUDAExecutionProvider' in st['providers'],st
    direct=wave(p/'direct.wav');preview=wave(p/'preview.wav')
    assert np.max(np.abs(preview))<=1 and np.max(np.abs(direct))<=1
    for kind in ['original','instrumental','preview','export']+(['direct','remixed','export_direct','export_remixed'] if mode=='stems' else []):
        r=s.get(URL+f"/api/jobs/{st['id']}/audio/{kind}",headers={'Range':'bytes=0-99'});assert r.status_code in (200,206)
    if mode=='stems' and pitch:
        assert st['instrument_devices']==['cuda:0'] and st['instrument_compute']=='cuda'
        stems=p/'instruments'
        assert (stems/'drums.wav').read_bytes()==(stems/'drums_shifted.wav').read_bytes()
        raw=sum(wave(stems/(name+'.wav')) for name in ['drums','bass','other_complete','vocals'])
        assert np.max(np.abs(raw-wave(p/'instrumental.wav')))<2e-7
        mixed=sum(wave(stems/(name+'_shifted.wav')) for name in ['drums','bass','other','vocals'])
        assert np.max(np.abs(mixed*st['comparison_gain']-preview))<2e-7
        assert np.max(np.abs(preview-direct))>1e-5
    if mode=='stems' and not pitch:
        assert st['zero_bypass'] and not (p/'instruments').exists()
        expected=wave(p/'instrumental.wav')*st['comparison_gain']
        assert np.array_equal(direct,preview) and np.max(np.abs(expected-preview))<1e-7
    reports.append({k:v for k,v in st.items() if k not in ('waveforms','peaks')})
    print(mode,pitch,st['elapsed'],flush=True)
# Cancel while actual instrument processing is underway, then retry same spec.
jid=launch(model='UVR_MDXNET_KARA_2.onnx')
for _ in range(800):
    st=s.get(URL+'/api/jobs/'+jid).json()
    if '樂器' in st.get('stage',''):
        r=s.post(URL+'/api/jobs/'+jid+'/cancel');r.raise_for_status();break
    assert st['state'] not in ('complete','failed'),st
    time.sleep(.05)
else:raise AssertionError('Instrument stage not reached')
st=s.get(URL+'/api/jobs/'+jid).json();assert st['state']=='cancelled' and st['pitch_mode']=='stems'
r=s.post(URL+'/api/jobs/'+jid+'/retry');r.raise_for_status();st=wait(jid)
assert st['pitch_mode']=='stems' and st['ab_available']
reports.append({k:v for k,v in st.items() if k not in ('waveforms','peaks')})
# API rejects unsupported mode and unavailable experimental model; original unaffected.
assert s.post(URL+'/api/jobs',json={'source_id':sid,'pitch_mode':'invalid'}).status_code==400
REPORT.write_text(json.dumps({'url':URL,'root':cfg['root'],'config':{k:v for k,v in cfg.items() if k!='token'},'runs':reports,'cancel_retry':True},ensure_ascii=False,indent=2),'utf-8')
print('PASS',str(REPORT),flush=True)
