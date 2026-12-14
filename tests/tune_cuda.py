import gc,json,time
from pathlib import Path
import torch,onnxruntime as ort,numpy as np
ort.preload_dlls()
report=[]
for algo in ('HEURISTIC','DEFAULT','EXHAUSTIVE'):
    t=time.perf_counter()
    session=ort.InferenceSession(str(Path(__file__).resolve().parents[1]/'models/UVR-MDX-NET-Inst_HQ_3.onnx'),
        providers=[('CUDAExecutionProvider',{'cudnn_conv_algo_search':algo,'use_tf32':'0'})])
    input=session.get_inputs()[0]
    shape=[x if isinstance(x,int) else 1 for x in input.shape]
    data=np.zeros(shape,np.float32)
    durations=[]
    for _ in range(3):
        start=time.perf_counter();session.run(None,{input.name:data});durations.append(time.perf_counter()-start)
    row={'algo':algo,'seconds':durations,'shape':shape}
    print(json.dumps(row),flush=True);report.append(row)
    del session;gc.collect()
(Path(__file__).parent/'cuda-tuning.json').write_text(json.dumps(report,indent=2),'utf-8')
