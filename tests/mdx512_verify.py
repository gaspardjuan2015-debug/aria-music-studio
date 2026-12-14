from pathlib import Path
import json,subprocess,time,sys,os
project=Path(__file__).resolve().parents[1];root=Path(sys.argv[1]) if len(sys.argv)>1 else project;out=project/'tests/mdx512'/('portable' if len(sys.argv)>1 else 'dev');out.mkdir(exist_ok=True,parents=True)
for model,mode in [('UVR_MDXNET_KARA_2.onnx','direct'),('UVR-MDX-NET-Inst_HQ_3.onnx','stems')]:
 p=out/('kara' if 'KARA' in model else 'hq3');p.mkdir(exist_ok=True)
 spec={'title':'MDX 512 驗證.wav','input_path':str(project/'tests/Aria_原創測試曲.wav'),'model':model,'semitones':2,'format':'wav','pitch_mode':mode,'compute':'auto'}
 (p/'job.json').write_text(json.dumps(spec,ensure_ascii=False),'utf-8')
 with (p/'worker.log').open('wb') as log:r=subprocess.run([sys.executable,'-u',str(root/'worker.py'),str(p)],stdout=log,stderr=subprocess.STDOUT)
 st=json.loads((p/'status.json').read_text('utf-8'));print(model,{k:st.get(k) for k in ['state','providers','error','detail','mdx_step_samples','elapsed','compute']},flush=True)
 assert st['state']=='complete' and st['compute']=='cuda' and st['providers']==['PyTorch cuda:0'],st
 import soundfile as sf,numpy as np
 for name in ['instrumental','preview']:
  y,sr=sf.read(p/(name+'.wav'),always_2d=True);assert sr==44100 and y.shape==(352800,2) and np.isfinite(y).all()
 assert st['mdx_step_samples']==523264-st['mdx_n_fft']==st['mdx_observed_step_samples']
 assert st['mdx_inference_device']=='cuda:0' and st['mdx_inference_frames']==512
 print('PASS',model,flush=True)
