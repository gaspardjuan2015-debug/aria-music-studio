"""Focused real GPU/API checks for the downloadable stem browser."""
import hashlib,io,json,sys,time,zipfile
from pathlib import Path
import numpy as np
import requests
import soundfile as sf

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'tests/stem-browser'
URL=sys.argv[1] if len(sys.argv)>1 else json.loads((OUT/'server.json').read_text())['url']
s=requests.Session();s.trust_env=False
cfg=s.get(URL+'/api/config',timeout=10).json();s.headers['X-Aria-Token']=cfg['token']
data=Path(cfg['root'])/'data'
with (ROOT/'tests/Aria_原創測試曲.wav').open('rb') as f:
    r=s.post(URL+'/api/upload',files={'file':('樂器分軌驗證.wav',f)});r.raise_for_status();sid=r.json()['source_id']

def get(jid):return s.get(URL+'/api/jobs/'+jid).json()
def wave(file):
    y,sr=sf.read(file,dtype='float32',always_2d=True)
    assert sr==44100 and y.shape==(352800,2) and np.isfinite(y).all()
    return y
reports=[]
for mode,pitch in [('stems',2),('stems',0),('direct',-2)]:
    r=s.post(URL+'/api/jobs',json={'source_id':sid,'semitones':pitch,'pitch_mode':mode,'model':'UVR_MDXNET_KARA_2.onnx'});r.raise_for_status();jid=r.json()['id']
    for _ in range(480):
        st=get(jid)
        if st['state'] not in ('running','starting'):break
        assert not st['stem_tracks'] and s.get(URL+f'/api/jobs/{jid}/stems/drums').status_code==404
        time.sleep(.25)
    assert st['state']=='complete',st
    assert st['mdx_inference_device']=='cuda:0' and st['mdx_inference_frames']==512
    p=data/jid;preview=wave(p/'preview.wav')
    report={k:st.get(k) for k in ['id','pitch_mode','semitones','elapsed','instrument_compute','comparison_gain']}
    if mode=='stems':
        assert len(st['stem_tracks'])==4 and st['stems_zip_available'] and st['instrument_compute']=='cuda'
        mix=np.zeros_like(preview);payloads={}
        for item in st['stem_tracks']:
            url=URL+f"/api/jobs/{jid}/stems/{item['id']}"
            r=s.get(url+'?download=true');r.raise_for_status();assert "filename*=utf-8''" in r.headers['Content-Disposition']
            payloads[item['filename']]=r.content
            assert sf.info(io.BytesIO(r.content)).subtype=='FLOAT'
            mix+=wave(io.BytesIO(r.content))
            part=s.get(url,headers={'Range':'bytes=32-95'});assert part.status_code==206 and part.content==r.content[32:96]
            assert part.headers['Content-Range']==f'bytes 32-95/{len(r.content)}'
            assert s.get(url,headers={'Range':f'bytes={len(r.content)}-'}).status_code==416
        err=float(np.max(np.abs(mix-preview)));assert err<3e-7,err
        assert np.max(np.abs(wave(p/'stem_exports'/'01_鼓_原調.wav')-wave(p/'instruments'/'drums.wav')*st['comparison_gain']))==0
        if pitch==0:
            assert np.max(np.abs(preview-wave(p/'instrumental.wav')*st['comparison_gain']))<3e-7
            assert 'zero_bypass' not in st
        archive=s.get(URL+f'/api/jobs/{jid}/stems/all');archive.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
            assert set(z.namelist())==set(payloads) and len(z.infolist())==4
            for item in z.infolist():assert item.flag_bits&0x800 and z.read(item.filename)==payloads[item.filename]
        report.update(mix_max_error=err,range_206_416=True,zip_matches=True,float_wav=True)
    else:
        assert not st['stem_tracks'] and not st['stems_zip_available'] and not (p/'instruments').exists()
        assert s.get(URL+f'/api/jobs/{jid}/stems/all').status_code==404
    reports.append(report);print(mode,pitch,'PASS',st['elapsed'],flush=True)

# Only mutate our own completed test job, restoring every byte afterwards.
jid=reports[0]['id'];p=data/jid;status_path=p/'status.json';saved=status_path.read_bytes()
try:
    st=json.loads(saved)
    for state in ['failed','cancelled','running']:
        status_path.write_text(json.dumps({**st,'state':state}),'utf-8')
        assert not get(jid)['stem_tracks'] and s.get(URL+f'/api/jobs/{jid}/stems/drums').status_code==404
    st.pop('stem_exports_version');status_path.write_text(json.dumps(st),'utf-8')
    assert not get(jid)['stem_tracks'] and s.get(URL+f'/api/jobs/{jid}/stems/all').status_code==404
finally:status_path.write_bytes(saved)
f=p/'stem_exports'/'02_貝斯.wav';hidden=f.with_suffix('.held');f.rename(hidden)
try:
    st=get(jid);assert len(st['stem_tracks'])==3 and not st['stems_zip_available']
    assert s.get(URL+f'/api/jobs/{jid}/stems/bass').status_code==404
    assert s.get(URL+f'/api/jobs/{jid}/stems/all').status_code==404
finally:hidden.rename(f)
for kind in ['residual','other_shifted','..%2Fworker.log','%2E%2E%5Cworker.log']:
    assert s.get(URL+f'/api/jobs/{jid}/stems/{kind}').status_code==404
assert s.get(URL+f'/api/jobs/{sid}/stems/drums').status_code==404
assert len(get(jid)['stem_tracks'])==4
report={'url':URL,'root':cfg['root'],'version':cfg['version'],'runs':reports,'legacy_and_missing':True,'failed_cancelled_running_denied':True,'unknown_paths_denied':True}
(OUT/'api-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print('ALL PASS',flush=True)
