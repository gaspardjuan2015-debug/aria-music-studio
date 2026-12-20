"""Offline SCNet XL IHF stem routing and sample-aligned Rubber Band R3 mixing."""
import gc
import hashlib
import os
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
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
    pitch_started = time.perf_counter()
    source = path/'instrumental.wav'
    original,rate = sf.read(source, dtype='float32', always_2d=True)
    frames = len(original)
    semitones = spec['semitones']
    experimental = spec.get('pitch_mode','direct') == 'stems'
    update(pitch_engine='Rubber Band 4.0 · R3 高品質（離線）',pitch_mode='stems' if experimental else 'direct',
           instrument_model=MODEL_ID if experimental else None,drum_policy='不轉調' if experimental else None)

    def run_direct():
        t0 = time.perf_counter()
        pitch_file(root,source,path/'direct.wav',semitones,frames,command)
        return round(time.perf_counter()-t0,3)

    if experimental:
        if not ready(root): raise RuntimeError('SCNet XL IHF 模型檔遺失，請還原 models/scnet_xl_ihf 或關閉實驗開關')
        stems = path/'instruments'; stems.mkdir(exist_ok=True)
        overlap_direct = (device == 'cuda' and bool(semitones))
        direct_seconds = None
        if overlap_direct:
            with ThreadPoolExecutor(max_workers=1) as direct_pool:
                direct_future = direct_pool.submit(run_direct)
                try:
                    metrics=separate(root,source,stems,device,update)
                except Exception as exc:
                    gc.collect()
                    import torch
                    torch.cuda.empty_cache()
                    update(stage='樂器 GPU 處理失敗，改用 CPU',instrument_fallback_reason=str(exc)[-500:])
                    metrics=separate(root,source,stems,'cpu',update)
                if not direct_future.done():
                    update(stage='完成整首 R3 對照軌',step=2,progress=None)
                direct_seconds = direct_future.result()
        else:
            update(stage='整首 R3 高品質轉調',step=2,progress=None)
            direct_seconds = run_direct()
            try:
                metrics=separate(root,source,stems,device,update)
            except Exception as exc:
                if device!='cuda': raise
                gc.collect()
                import torch
                torch.cuda.empty_cache()
                update(stage='樂器 GPU 處理失敗，改用 CPU',instrument_fallback_reason=str(exc)[-500:])
                metrics=separate(root,source,stems,'cpu',update)
        update(**metrics,direct_pitch_seconds=direct_seconds,direct_overlapped_with_scnet=overlap_direct)
        # Preserve all components. Build non_drums via exact phase cancellation
        # (original - drums) so bass/guitar/piano/backing-vocals stay together
        # with zero reconstruction loss and shift in one unified R3 pass.
        total=np.zeros_like(original)
        stems_map={}
        for name in SOURCES:
            samples,sr=sf.read(stems/(name+'.wav'),dtype='float32',always_2d=True)
            if sr!=rate or samples.shape!=original.shape: raise RuntimeError('分軌長度或聲道不符')
            total+=samples
            stems_map[name]=samples
        residual=original-total
        drums=stems_map['drums']
        non_drums=original-drums
        sf.write(stems/'residual.wav',residual,rate,subtype='FLOAT')
        sf.write(stems/'other_complete.wav',stems_map['other']+residual,rate,subtype='FLOAT')
        sf.write(stems/'non_drums.wav',non_drums,rate,subtype='FLOAT')
        del total

        stems_pitch_started=time.perf_counter()
        stem_pitch_details={}
        if semitones:
            update(stage='R3 高品質轉調 · 無鼓伴奏（反向相消）',step=2,progress=None)
            t_nd=time.perf_counter()
            pitch_file(root,stems/'non_drums.wav',stems/'non_drums_shifted.wav',semitones,frames,command)
            nd_secs=round(time.perf_counter()-t_nd,3)
            stem_pitch_details['non_drums']=nd_secs
            non_drums_shifted,_=sf.read(stems/'non_drums_shifted.wav',dtype='float32',always_2d=True)
            mixed=drums+non_drums_shifted
            del non_drums_shifted
        else:
            stem_pitch_details['non_drums']=0.0
            mixed=original.copy()
        del non_drums
        sf.write(path/'remixed.wav',mixed,rate,subtype='FLOAT')
        update(residual_rms=float(np.sqrt(np.mean(residual.astype('float64')**2))),
               components=['drums','original - drums (phase cancellation)'],drums_pitch_applied=False,
               drum_mix_method='phase_cancellation',stem_pitch_applied=False,
               stems_pitch_seconds=round(time.perf_counter()-stems_pitch_started,3),
               stem_pitch_details=stem_pitch_details)
    else:
        update(stage='整首 R3 高品質轉調',step=2,progress=None)
        direct_seconds = run_direct()
        update(direct_pitch_seconds=direct_seconds,direct_overlapped_with_scnet=False)

    tracks=['direct','remixed'] if experimental else ['direct']
    peak=max(float(np.max(np.abs(sf.read(path/(name+'.wav'),dtype='float32',always_2d=True)[0]))) for name in tracks)
    gain=min(1.,.999/max(peak,1e-12))
    # Identical attenuation for A/B, never per-stem normalization or limiting.
    if gain<1:
        for name in tracks:
            samples,sr=sf.read(path/(name+'.wav'),dtype='float32',always_2d=True)
            sf.write(path/(name+'.wav'),samples*gain,sr,subtype='FLOAT')
    if experimental:
        update(stem_exports_version=0,zero_pitch=not bool(semitones))
    shutil.copy2(path/('remixed.wav' if experimental else 'direct.wav'),path/'preview.wav')
    update(ab_available=experimental,comparison_gain=gain,gain_reduction_db=round(-20*np.log10(gain),2),
           output_frames=frames,output_channels=2,output_samplerate=rate,
           pitch_total_seconds=round(time.perf_counter()-pitch_started,3))
    return tracks
