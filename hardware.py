"""Probe bundled CUDA kernels and an actual ONNX CUDA session, in a disposable process."""
import json,sys

def probe(quick=False):
    try:
        import torch
        import onnxruntime as ort
        if not torch.cuda.is_available():
            return {'mode':'cpu','label':'CPU','reason':'未偵測到受支援的 NVIDIA CUDA 獨立顯卡（AMD／Intel 顯卡目前不支援 GPU 加速），將自動改用 CPU 進行分離。'}
        ort.preload_dlls()
        if 'CUDAExecutionProvider' not in ort.get_available_providers():
            raise RuntimeError('ONNX CUDA 引擎不可用')
        name=torch.cuda.get_device_name(0)
        result={'mode':'cuda','label':'GPU · '+name,'gpu':name,'torch':torch.__version__,
                'cuda':torch.version.cuda,'onnxruntime':ort.__version__,'validation':'availability'}
        if quick:return result
        (torch.ones(4,device='cuda')*2).sum().item()
        import numpy as np
        from onnx import helper, TensorProto
        x=helper.make_tensor_value_info('x',TensorProto.FLOAT,[4])
        y=helper.make_tensor_value_info('y',TensorProto.FLOAT,[4])
        model=helper.make_model(helper.make_graph([helper.make_node('Add',['x','x'],['y'])],'probe',[x],[y]),
                                opset_imports=[helper.make_opsetid('',18)])
        model.ir_version=9
        session=ort.InferenceSession(model.SerializeToString(),providers=['CUDAExecutionProvider'])
        if 'CUDAExecutionProvider' not in session.get_providers():
            raise RuntimeError('CUDA DLL 載入失敗')
        assert np.allclose(session.run(None,{'x':np.ones(4,np.float32)})[0],2)
        result['validation']='kernel_and_onnx'
        return result
    except Exception as exc:
        return {'mode':'cpu','label':'CPU','reason':str(exc)[:500]}

if __name__=='__main__':
    print(json.dumps(probe(quick='--quick' in sys.argv),ensure_ascii=True))
