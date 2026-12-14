"""After extracting the final ZIP elsewhere, run with its bundled Python -I."""
import hashlib, json, os, subprocess, sys, time
from pathlib import Path
import numpy as np
import requests
import soundfile as sf

sys.stdout.reconfigure(encoding='utf-8')
PACKAGE=Path(sys.argv[1]).resolve()
FIXTURE=Path(sys.argv[2]).resolve()
REPORT=Path(sys.argv[3]).resolve()
state=PACKAGE/'runtime-cache'
state.mkdir(exist_ok=True)
report={'package':str(PACKAGE),'python':sys.executable,'new_machine_test':False}
assert Path(sys.executable).resolve()==PACKAGE/'runtime/python.exe'
assert all('codex' not in p.lower() and '.venv' not in p.lower() for p in sys.path),sys.path
manifest=json.loads((PACKAGE/'portable-manifest.json').read_text('utf-8'))
gpu_version=manifest['version'].endswith('-gpu')
for name,digest in manifest['files'].items():
    assert hashlib.sha256((PACKAGE/name).read_bytes()).hexdigest()==digest,name
assert not list((PACKAGE/'data').glob('*')),'Package contains previous jobs'
report['manifest_files_verified']=len(manifest['files'])
report['clean_data']=True
env={k:os.environ[k] for k in ('SystemRoot','WINDIR','COMSPEC') if k in os.environ}
profile=state/'test-profile'
for sub in ('temp','AppData/Roaming','AppData/Local'):(profile/sub).mkdir(parents=True,exist_ok=True)
env.update(PATH=str(Path(env['SystemRoot'])/'System32'),USERPROFILE=str(profile),
           APPDATA=str(profile/'AppData/Roaming'),LOCALAPPDATA=str(profile/'AppData/Local'),
           TEMP=str(profile/'temp'),TMP=str(profile/'temp'),NO_PROXY='127.0.0.1,localhost')

def start(offline=False,disable_gpu=False):
    e=dict(env)
    if disable_gpu:e['CUDA_VISIBLE_DEVICES']='-1'
    if offline:e.update(HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',ALL_PROXY='http://127.0.0.1:9')
    subprocess.run([str(PACKAGE/'Aria Studio.exe'),'--no-browser'],env=e,cwd=profile,check=True)
    for _ in range(450):
        try:
            rec=json.loads((state/'instance.json').read_text())
            url=f"http://127.0.0.1:{rec['port']}"
            s=requests.Session();s.trust_env=False
            cfg=s.get(url+'/api/config',timeout=1).json()
            assert Path(cfg['root'])==PACKAGE
            assert Path(cfg['python'])==PACKAGE/'runtime/python.exe'
            s.headers['X-Aria-Token']=cfg['token']
            return s,url,cfg
        except Exception:time.sleep(.2)
    raise AssertionError('Launch failed; inspect runtime-cache logs')

def stop(url):
    subprocess.run([str(PACKAGE/'Stop Aria Studio.exe')],env=env,cwd=profile,check=True)
    for _ in range(60):
        try:requests.get(url+'/api/config',timeout=.5)
        except requests.RequestException:return
        time.sleep(.2)
    raise AssertionError('Stop failed')

def wait(jid):
    for _ in range(420):
        st=s.get(url+'/api/jobs/'+jid).json()
        if st['state'] in ('complete','failed','cancelled'):return st
        time.sleep(.5)
    raise AssertionError('Job timeout')

def job(spec):
    r=s.post(url+'/api/jobs',json=spec);r.raise_for_status()
    return r.json()['id']

s,url,cfg=start(True)
first_pid=cfg['pid']
_,second_url,second_cfg=start(True)
assert second_url==url and second_cfg['pid']==first_pid
assert cfg['models'] and all(m['ready'] for m in cfg['models'])
if gpu_version:assert cfg['hardware']['mode']=='cuda',cfg['hardware']
report['hardware']=cfg.get('hardware')
assert url!='http://127.0.0.1:18749'
report['launch']={'url':url,'pid':first_pid,'repeat_reuses_same_instance':True,'clean_environment':True}
assert s.get(url+'/').status_code==200
for file in ('app.js','style.css','favicon.svg'):assert s.get(url+'/static/'+file).status_code==200
with FIXTURE.open('rb') as f:
    r=s.post(url+'/api/upload',files={'file':('中文 測試曲.wav',f)});r.raise_for_status();source=r.json()['source_id']
results=[]
for i,fmt in enumerate(('wav','mp3','flac')):
    model=cfg['models'][i%2]['id']
    jid=job({'source_id':source,'model':model,'semitones':2 if i%2==0 else -2,'format':fmt})
    if i==1:
        time.sleep(.6);s.post(url+f'/api/jobs/{jid}/cancel').raise_for_status()
        assert wait(jid)['state']=='cancelled'
        s.post(url+f'/api/jobs/{jid}/retry').raise_for_status()
    result=wait(jid);assert result['state']=='complete',result
    if gpu_version:assert result['compute']=='cuda' and 'CUDAExecutionProvider' in result['providers'],result
    folder=PACKAGE/'data'/jid
    original,sr=sf.read(folder/'original.wav');preview,rate=sf.read(folder/'preview.wav')
    assert sr==rate and len(original)==len(preview)==44100*8
    assert np.isfinite(preview).all() and np.sqrt(np.mean(preview**2))>.0001
    export=folder/result['export'];assert export.exists() and export.stat().st_size>1000
    assert s.get(url+f'/api/jobs/{jid}/audio/export?download=true').status_code==200
    assert s.get(url+f'/api/jobs/{jid}/audio/preview',headers={'Range':'bytes=0-999'}).status_code==206
    results.append({'id':jid,'model':model,'format':fmt,'frames':len(preview),'elapsed':result['elapsed'],'compute':result.get('compute'),'providers':result.get('providers')})
    print('PASS offline-proxy model/export',model,fmt,flush=True)
report['local_models_with_blocked_proxy']=results
report['cancel_retry']=True
stop(url)
report['stop_exe']=True
s,url,cfg=start(False)
report['online_url']=url
jid=job({'action':'original','url':'https://www.youtube.com/watch?v=aqz-KE-bpKQ','model':'unused','semitones':9})
result=wait(jid);assert result['state']=='complete',result
folder=PACKAGE/'data'/jid
raw=Path(json.loads((folder/'source-cache.json').read_text('utf-8'))['path'])
export=folder/result['export']
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(raw)==digest(export)
assert result['model'] is None and result['semitones']==0
assert not result['pitch_applied'] and not result['separation_applied']
assert not (folder/'stems').exists()
report['original_download']={'id':jid,'sha256':digest(raw),'byte_identical':True,'duration':result['duration']}
if gpu_version:
    stop(url)
    s,url,cfg=start(True,disable_gpu=True)
    assert cfg['hardware']['mode']=='cpu',cfg['hardware']
    jid=job({'source_id':source,'model':cfg['models'][0]['id'],'semitones':0,'format':'wav'})
    result=wait(jid);assert result['state']=='complete' and result['compute']=='cpu',result
    report['gpu_hidden_cpu_fallback']={'id':jid,'compute':result['compute'],'providers':result['providers']}
    stop(url)
REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
