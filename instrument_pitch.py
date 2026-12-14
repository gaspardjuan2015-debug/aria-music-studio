"""Offline SCNet XL IHF stem routing and sample-aligned Rubber Band R3 mixing."""
import gc
import hashlib
import shutil
import sys
import time
import zipfile
from pathlib import Path

from scnet_engine import MODEL_ID, MODEL_LABEL, SOURCES, ready, separate

# Fixed public names: no paths from request or status data are accepted.
STEM_EXPORTS = {
    'drums': ('鼓', '01_鼓_原調.wav'),
    'bass': ('貝斯', '02_貝斯.wav'),
    'other': ('其他樂器', '03_其他樂器.wav'),
    'vocals': ('殘留人聲', '04_殘留人聲.wav'),
}

def align(samples, frames):
    import numpy as np
    if samples.ndim != 2 or samples.shape[1] != 2 or not np.isfinite(samples).all():
        raise RuntimeError('音軌聲道或樣本異常')
    return np.pad(samples[:frames], ((0, max(0, frames-len(samples))), (0, 0)))

def pitch_file(root, source, target, semitones, frames, command):
    import soundfile as sf
    if not semitones:
        shutil.copy2(source, target)
        return
    raw = target.with_name(target.stem+'.r3.wav')
    command([root/'bin/rubberband.exe', '--quiet', '--fine', '--pitch', str(semitones), source, raw])
    samples, rate = sf.read(raw, dtype='float32', always_2d=True)
    if rate != 44100: raise RuntimeError('轉調音軌取樣率異常')
    sf.write(target, align(samples, frames), rate, subtype='FLOAT')
    raw.unlink()

def process(root, path, spec, device, update, command):
    import numpy as np
    import soundfile as sf
    source = path/'instrumental.wav'
    original,rate = sf.read(source, dtype='float32', always_2d=True)
    frames = len(original)
    experimental = spec.get('pitch_mode','direct') == 'stems'
    update(pitch_engine='Rubber Band 4.0 · R3 高品質（離線）',pitch_mode='stems' if experimental else 'direct',
           instrument_model=MODEL_ID if experimental else None,drum_policy='不轉調' if experimental else None,
           stage='整首 R3 高品質轉調',step=2,progress=None)
    pitch_file(root,source,path/'direct.wav',spec['semitones'],frames,command)
    if experimental:
        if not ready(root): raise RuntimeError('SCNet XL IHF 模型檔遺失，請還原 models/scnet_xl_ihf 或關閉實驗開關')
        stems = path/'instruments'; stems.mkdir(exist_ok=True)
        try:
            metrics=separate(root,source,stems,device,update)
        except Exception as exc:
            if device!='cuda': raise
            gc.collect()
            import torch
            torch.cuda.empty_cache()
            update(stage='樂器 GPU 處理失敗，改用 CPU',instrument_fallback_reason=str(exc)[-500:])
            metrics=separate(root,source,stems,'cpu',update)
        update(**metrics)
        # Preserve all components. Fold the model's reconstruction residual into
        # other, leaving drums untouched and preventing loss at recombination.
        total=np.zeros_like(original)
        for name in SOURCES:
            samples,sr=sf.read(stems/(name+'.wav'),dtype='float32',always_2d=True)
            if sr!=rate or samples.shape!=original.shape: raise RuntimeError('分軌長度或聲道不符')
            total+=samples
        residual=original-total
        sf.write(stems/'residual.wav',residual,rate,subtype='FLOAT')
        other,_=sf.read(stems/'other.wav',dtype='float32',always_2d=True)
        sf.write(stems/'other_complete.wav',other+residual,rate,subtype='FLOAT')
        mixed=np.zeros_like(original)
        for i,name in enumerate(SOURCES):
            update(stage='鼓保持原調' if name=='drums' else f'R3 高品質轉調 · {name}',step=2,progress=i/4*100)
            src=stems/('other_complete.wav' if name=='other' else name+'.wav')
            dst=stems/(name+'_shifted.wav')
            pitch_file(root,src,dst,0 if name=='drums' else spec['semitones'],frames,command)
            samples,_=sf.read(dst,dtype='float32',always_2d=True)
            mixed+=samples
        sf.write(path/'remixed.wav',mixed,rate,subtype='FLOAT')
        update(residual_rms=float(np.sqrt(np.mean(residual.astype('float64')**2))),
               components=['drums','bass','other + reconstruction residual','vocals'],drums_pitch_applied=False)
    tracks=['direct','remixed'] if experimental else ['direct']
    peak=max(float(np.max(np.abs(sf.read(path/(name+'.wav'),dtype='float32',always_2d=True)[0]))) for name in tracks)
    gain=min(1.,.999/max(peak,1e-12))
    # Identical attenuation for A/B, never per-stem normalization or limiting.
    if gain<1:
        for name in tracks:
            samples,sr=sf.read(path/(name+'.wav'),dtype='float32',always_2d=True)
            sf.write(path/(name+'.wav'),samples*gain,sr,subtype='FLOAT')
    if experimental:
        update(stage='準備樂器分軌下載',progress=None)
        exports=path/'stem_exports';exports.mkdir(exist_ok=True)
        for name,(_,filename) in STEM_EXPORTS.items():
            samples,sr=sf.read(path/'instruments'/(name+'_shifted.wav'),dtype='float32',always_2d=True)
            # Match B's shared gain, keeping floating point headroom on each stem.
            sf.write(exports/filename,align(samples,frames)*gain,sr,subtype='FLOAT')
        archive=exports/'樂器分軌.zip'
        temporary=exports/'stems.tmp'
        with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
            for _,filename in STEM_EXPORTS.values():z.write(exports/filename,arcname=filename)
        for attempt in range(8):
            try:
                temporary.replace(archive)
                break
            except (PermissionError, OSError):
                if attempt == 7:
                    raise
                time.sleep(min(0.05 * (attempt + 1), 0.3))
        update(stem_exports_version=1,zero_pitch=not bool(spec['semitones']))
    shutil.copy2(path/('remixed.wav' if experimental else 'direct.wav'),path/'preview.wav')
    update(ab_available=experimental,comparison_gain=gain,gain_reduction_db=round(-20*np.log10(gain),2),
           output_frames=frames,output_channels=2,output_samplerate=rate)
    return tracks
