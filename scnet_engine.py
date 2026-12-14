"""SCNet XL IHF FP32 inference, CPU overlap buffers, bounded GPU windows.

Windowing follows MSST utils/model_utils.py (MIT; vendor_scnet licenses),
commit 050cae7345f4ac1e1e27e066c2c5cdc0a2cdb679. Batch size 1 / no AMP.
"""
import hashlib,time

MODEL_ID='scnet_xl_ihf'
MODEL_LABEL='SCNet XL IHF · 四軌'
WEIGHT='model_scnet_ep_36_sdr_10.0891.ckpt'
SHA256='ac25975f0f5704f3d1a3c3c251505b7a0f417a22eafe82773440ee4f7e14b74f'
SOURCES=('drums','bass','other','vocals')

def ready(root):
    return all((root/'models'/MODEL_ID/name).is_file() for name in (WEIGHT,'config.yaml'))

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
    with torch.inference_mode():
        for number,offset in enumerate(offsets):
            part=mix[:,offset:offset+chunk_size].to(device)
            frames=part.shape[-1]
            part=F.pad(part,(0,chunk_size-frames),mode='reflect' if frames>chunk_size//2 else 'constant')
            estimate=model(part[None])[0,:,:,:frames].cpu()
            w=window.clone()
            if number==0:w[:fade]=1
            if number==len(offsets)-1:w[-fade:]=1
            result[:,:,offset:offset+frames]+=estimate*w[:frames]
            counter[offset:offset+frames]+=w[:frames]
            update(stage=f'分離樂器 · SCNet XL IHF（{number+1}/{len(offsets)}）',step=2,
                   progress=round((number+1)/len(offsets)*100,1))
    if counter.min()<=0:raise RuntimeError('樂器切窗未完整覆蓋')
    result/=counter
    if padded:result=result[:,:,border:-border]
    if result.shape!=(4,2,length) or not torch.isfinite(result).all():raise RuntimeError('SCNet 分軌樣本異常')
    outdir.mkdir(exist_ok=True)
    for i,name in enumerate(SOURCES):sf.write(outdir/(name+'.wav'),result[i].T.numpy(),rate,subtype='FLOAT')
    return {'instrument_seconds':round(time.perf_counter()-started,3),'instrument_devices':[actual],
            'instrument_compute':device,'instrument_peak_vram_mb':round(torch.cuda.max_memory_allocated()/2**20,1) if device=='cuda' else 0,
            'instrument_overlap':.75,'instrument_chunk_seconds':11,'instrument_batch_size':1,'instrument_precision':'float32',
            'instrument_checkpoint_sha256':SHA256}
