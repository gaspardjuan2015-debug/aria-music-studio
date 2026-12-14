import json, os, shutil, subprocess, sys, time
from pathlib import Path
import numpy as np, soundfile as sf
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/'tests/gpu-lab'
LAB.mkdir(exist_ok=True)
for name in ('app.py','worker.py','hardware.py'):shutil.copy2(ROOT/name,LAB/name)
for name in ('models','bin','web'):shutil.copytree(ROOT/name,LAB/name,dirs_exist_ok=True)
(LAB/'data').mkdir(exist_ok=True)
audio,sr=sf.read(ROOT/'tests/Aria_原創測試曲.wav')
source=LAB/'benchmark-64s.wav';sf.write(source,np.tile(audio,(8,1)),sr,subtype='PCM_24')
report={};waves={}
for model in ('UVR-MDX-NET-Inst_HQ_3.onnx','UVR_MDXNET_KARA_2.onnx'):
    for compute in ('cpu','auto'):
        path=LAB/'data'/(model+'-'+compute);path.mkdir(exist_ok=True)
        spec={'title':'Benchmark 64 seconds','input_path':str(source),'model':model,'semitones':2,'format':'wav','compute':compute}
        (path/'job.json').write_text(json.dumps(spec),'utf-8')
        with (path/'worker.log').open('wb') as log:
            p=subprocess.run([sys.executable,'-u',str(LAB/'worker.py'),str(path)],cwd=LAB,stdout=log,stderr=log,
                             env={**os.environ,'PYTHONUTF8':'1'},creationflags=subprocess.CREATE_NO_WINDOW)
        status=json.loads((path/'status.json').read_text('utf-8'))
        assert p.returncode==0 and status['state']=='complete',status
        actual='cuda' if compute=='auto' else 'cpu'
        assert status['compute']==actual,status
        samples,_=sf.read(path/'instrumental.wav');preview,_=sf.read(path/'preview.wav')
        assert len(samples)==len(preview)==44100*64 and np.isfinite(preview).all()
        waves[(model,compute)]=samples
        row={k:status.get(k) for k in ('compute','gpu','providers','elapsed','model_load_seconds','separation_seconds','fallback_reason')}
        report[model+'-'+compute]=row
        print(model,compute,json.dumps(row),flush=True)
    ref=waves[(model,'cpu')];other=waves[(model,'auto')]
    rms=float(np.sqrt(np.mean((ref-other)**2)))
    relative=rms/float(np.sqrt(np.mean(ref**2)))
    assert relative<.001,('CPU/GPU output mismatch',relative)
    report[model+'-comparison']={'difference_rms':rms,'relative_rms':relative,
        'separation_speedup':report[model+'-cpu']['separation_seconds']/report[model+'-auto']['separation_seconds'],
        'total_speedup':report[model+'-cpu']['elapsed']/report[model+'-auto']['elapsed']}
(ROOT/'tests/gpu-benchmark.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
