"""SCNet XL IHF inference with VRAM-adaptive batching and optional FP16 AMP.

Windowing follows MSST utils/model_utils.py (MIT; vendor_scnet licenses),
commit 050cae7345f4ac1e1e27e066c2c5cdc0a2cdb679.
STFT/iSTFT remain in FP32 to avoid experimental ComplexHalf kernels while
encoder, Dual-Path RNN, and decoder use FP16 Tensor Cores on capable GPUs.
"""
from collections import deque
import hashlib,time

MODEL_ID='scnet_xl_ihf'
MODEL_LABEL='SCNet XL IHF · 四軌'
WEIGHT='model_scnet_ep_36_sdr_10.0891.ckpt'
SHA256='ac25975f0f5704f3d1a3c3c251505b7a0f417a22eafe82773440ee4f7e14b74f'
SOURCES=('drums','bass','other','vocals')

class _NonFiniteError(RuntimeError):
    pass

def ready(root):
    return all((root/'models'/MODEL_ID/name).is_file() for name in (WEIGHT,'config.yaml'))

def _choose_batch_and_precision(device):
    import torch
    if device!='cuda':
        return 1,False,0
    free_bytes,_=torch.cuda.mem_get_info(0)
    free_mb=int(free_bytes/(1024*1024))
    major,_=torch.cuda.get_device_capability(0)
    use_amp=major>=7
    if use_amp:
        if free_mb>=6400:
            bs=4
        elif free_mb>=3600:
            bs=2
        else:
            bs=1
    else:
        bs=2 if free_mb>=10240 else 1
    return bs,use_amp,free_mb

def _forward_amp(model, x):
    import torch
    import torch.nn.functional as F
    padding=model.hop_length-x.shape[-1]%model.hop_length
    if (x.shape[-1]+padding)//model.hop_length%2==0:
        padding+=model.hop_length
    x=F.pad(x,(0,padding))
    L=x.shape[-1]
    x=torch.stft(x.reshape(-1,L),**model.stft_config,return_complex=True)
    x=torch.view_as_real(x)
    x=x.permute(0,3,1,2).reshape(
        x.shape[0]//model.audio_channels,
        x.shape[3]*model.audio_channels,
        x.shape[1],
        x.shape[2],
    )
    B,_,Fr,T=x.shape
    save_skip=deque()
    save_lengths=deque()
    save_original_lengths=deque()
    with torch.amp.autocast('cuda',dtype=torch.float16):
        for sd_layer in model.encoder:
            x,skip,lengths,original_lengths=sd_layer(x)
            save_skip.append(skip)
            save_lengths.append(lengths)
            save_original_lengths.append(original_lengths)
        x=model.separation_net(x)
        for fusion_layer,su_layer in model.decoder:
            x=fusion_layer(x,save_skip.pop())
            x=su_layer(x,save_lengths.pop(),save_original_lengths.pop())
    n=model.dims[0]
    x=x.float().view(B,n,-1,Fr,T)
    x=x.reshape(-1,2,Fr,T).permute(0,2,3,1)
    x=torch.view_as_complex(x.contiguous())
    x=torch.istft(x,**model.stft_config)
    x=x.reshape(B,len(model.sources),model.audio_channels,-1)
    return x[:,:,:,:-padding]

def separate(root,source,outdir,device,update):
    import numpy as np
    import soundfile as sf
    import torch
    import torch.nn.functional as F
    import yaml
    from vendor_scnet import SCNet
    folder=root/'models'/MODEL_ID
    with (folder/WEIGHT).open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA256:raise RuntimeError('SCNet XL IHF 權重校驗失敗')
    # Ignore training/augmentation YAML tags; only audio and model are needed.
    cfg=yaml.safe_load((folder/'config.yaml').read_text('utf-8').split('\ntraining:')[0])
    values,rate=sf.read(source,dtype='float32',always_2d=True)
    if rate!=44100 or values.shape[1]!=2:raise RuntimeError('分軌需要 44.1 kHz 立體聲')
    update(stage='載入 SCNet XL IHF 樂器模型',step=2,progress=None)
    started=time.perf_counter()
    if device=='cuda':torch.cuda.reset_peak_memory_stats()
    model=SCNet(**cfg['model'])
    weights=torch.load(folder/WEIGHT,map_location='cpu',weights_only=True)
    model.load_state_dict(weights,strict=True);del weights
    model.eval().to(device)
    actual=str(next(model.parameters()).device)
    if tuple(model.sources)!=SOURCES:raise RuntimeError('SCNet 樂器順序不符')
    batch_size,use_amp,free_mb=_choose_batch_and_precision(device)
    oom_downgrades=0
    nonfinite_fallbacks=0
    mix=torch.from_numpy(values.T.copy())
    chunk_size=cfg['audio']['chunk_size'] # published 11-second context
    step=chunk_size//4 # published num_overlap=4 = 75% overlap
    border=chunk_size-step
    length=len(values)
    padded=length>2*border
    if padded:mix=F.pad(mix,(border,border),mode='reflect')
    result=torch.zeros(4,2,mix.shape[-1])
    counter=torch.zeros(mix.shape[-1])
    fade=chunk_size//10
    window=torch.ones(chunk_size)
    window[:fade]=torch.linspace(0,1,fade);window[-fade:]=torch.linspace(1,0,fade)
    offsets=list(range(0,mix.shape[-1],step))
    idx=0
    with torch.inference_mode():
        while idx<len(offsets):
            end=min(idx+batch_size,len(offsets))
            chunk_items=[]
            for number in range(idx,end):
                offset=offsets[number]
                part=mix[:,offset:offset+chunk_size]
                frames=part.shape[-1]
                part=F.pad(part,(0,chunk_size-frames),mode='reflect' if frames>chunk_size//2 else 'constant')
                chunk_items.append((number,offset,frames,part))
            batch_tensor=torch.stack([item[3] for item in chunk_items],dim=0).to(device,non_blocking=(device=='cuda'))
            out_batch=None
            try:
                out_batch=_forward_amp(model,batch_tensor) if use_amp else model(batch_tensor)
                if not torch.isfinite(out_batch).all():
                    raise _NonFiniteError('non-finite AMP output')
            except _NonFiniteError:
                del out_batch
                out_batch=None
                if not use_amp:
                    raise RuntimeError('SCNet 分軌樣本異常')
                nonfinite_fallbacks+=1
                use_amp=False
                out_batch=model(batch_tensor.float())
                if not torch.isfinite(out_batch).all():
                    raise RuntimeError('SCNet 分軌樣本異常')
            except Exception as exc:
                del out_batch
                out_batch=None
                is_oom=(device=='cuda' and isinstance(exc,torch.cuda.OutOfMemoryError))
                if not is_oom:
                    raise
                del batch_tensor
                torch.cuda.empty_cache()
                if batch_size>1:
                    oom_downgrades+=1
                    batch_size=max(1,batch_size//2)
                    continue
                raise
            out_cpu=out_batch.float().cpu()
            del batch_tensor,out_batch
            for local_i,(number,offset,frames,_) in enumerate(chunk_items):
                estimate=out_cpu[local_i,:,:,:frames]
                w=window.clone()
                if number==0:w[:fade]=1
                if number==len(offsets)-1:w[-fade:]=1
                result[:,:,offset:offset+frames]+=estimate*w[:frames]
                counter[offset:offset+frames]+=w[:frames]
            idx=end
            update(stage=f'分離樂器 · SCNet XL IHF（{idx}/{len(offsets)}）',step=2,
                   progress=round(idx/len(offsets)*100,1))
    if counter.min()<=0:raise RuntimeError('樂器切窗未完整覆蓋')
    result/=counter
    if padded:result=result[:,:,border:-border]
    if result.shape!=(4,2,length) or not torch.isfinite(result).all():raise RuntimeError('SCNet 分軌樣本異常')
    outdir.mkdir(exist_ok=True)
    for i,name in enumerate(SOURCES):sf.write(outdir/(name+'.wav'),result[i].T.numpy(),rate,subtype='FLOAT')
    precision='float16-amp (fp32 stft/istft)' if use_amp else 'float32'
    return {'instrument_seconds':round(time.perf_counter()-started,3),'instrument_devices':[actual],
            'instrument_compute':device,'instrument_peak_vram_mb':round(torch.cuda.max_memory_allocated()/2**20,1) if device=='cuda' else 0,
            'instrument_overlap':.75,'instrument_chunk_seconds':11,'instrument_batch_size':batch_size,'instrument_precision':precision,
            'instrument_gpu_vram_free_mb':free_mb,'instrument_oom_downgrades':oom_downgrades,
            'instrument_nonfinite_fallbacks':nonfinite_fallbacks,'instrument_checkpoint_sha256':SHA256}
