"""6-stem band separation engine (BS-RoFormer-SW) with optional parallel pitch-shift."""
import gc
import os
import re
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from instrument_pitch import align, pitch_file

# Fixed public stem order & labels (no request paths accepted).
BAND_STEMS = (
    ('vocals', '人聲', '01_人聲'),
    ('drums', '鼓組', '02_鼓組'),
    ('bass', '貝斯', '03_貝斯'),
    ('guitar', '吉他', '04_吉他'),
    ('piano', '鋼琴／鍵盤', '05_鋼琴鍵盤'),
    ('other', '其他', '06_其他'),
)
BAND_STEM_IDS = tuple(k for k, _, _ in BAND_STEMS)
BAND_CODECS = {
    'wav': ['-c:a', 'pcm_s24le'],
    'flac': ['-c:a', 'flac'],
    'mp3': ['-c:a', 'libmp3lame', '-b:a', '320k'],
}


def _match_stem_file(candidates: list[Path], key: str) -> Path | None:
    pattern = re.compile(rf'\({re.escape(key)}\)', re.IGNORECASE)
    for c in candidates:
        if c.is_file() and pattern.search(c.name):
            return c
    for c in candidates:
        if c.is_file() and key in c.stem.lower():
            return c
    return None


def _run_bs_roformer_sw(model_info: dict, original: Path, out_dir: Path, device: str, update) -> list[Path]:
    import torch
    from audio_separator.separator import Separator
    import audio_separator.separator.architectures.mdxc_separator as mdxc_module

    out_dir.mkdir(parents=True, exist_ok=True)
    # Note: audio-separator registry keys this model as BS-Roformer-SW.ckpt.
    model_dir = Path(model_info['model_dir'])
    load_name = model_info['filename']
    sep = Separator(
        model_file_dir=str(model_dir),
        output_dir=str(out_dir),
        output_format='WAV',
        output_single_stem=None,
        sample_rate=44100,
        info_only=True,
        mdxc_params={
            'segment_size': 256,
            'override_model_segment_size': False,
            'batch_size': 1,
            'overlap': 2,
            'pitch_shift': 0,
        },
        use_autocast=(device == 'cuda'),
    )
    sep.torch_device_cpu = torch.device('cpu')
    sep.torch_device = torch.device(device)

    # Support BS-Rofo-SW-Fixed.ckpt alias if a user dropped the upstream filename manually.
    if load_name == 'BS-Rofo-SW-Fixed.ckpt':
        orig_dmf = sep.download_model_files
        def _alias_dmf(fname):
            if fname == 'BS-Rofo-SW-Fixed.ckpt':
                return (
                    'BS-Rofo-SW-Fixed.ckpt',
                    'MDXC',
                    'BS Roformer SW (6-stem)',
                    str(model_dir / 'BS-Rofo-SW-Fixed.ckpt'),
                    model_info['yaml_file'],
                )
            return orig_dmf(fname)
        sep.download_model_files = _alias_dmf

    sep.load_model(load_name)
    update(
        compute=device,
        providers=['PyTorch ' + device],
        model_arch='mdxc',
        gpu=torch.cuda.get_device_name(0) if device == 'cuda' else None,
        engine='BS-RoFormer-SW · ' + ('GPU · ' + torch.cuda.get_device_name(0) if device == 'cuda' else 'CPU'),
        stage='分離樂團 6 軌',
        step=1,
        progress=0.0,
    )

    def chunk_progress(iterable, **kwargs):
        try:
            count = len(iterable)
        except TypeError:
            count = 0
        for idx, item in enumerate(iterable):
            yield item
            if count > 0:
                update(stage='分離樂團 6 軌', step=1, progress=round((idx + 1) / count * 100, 1))

    mdxc_module.tqdm = chunk_progress
    outputs = sep.separate(str(original))
    del sep
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return [Path(x) if Path(x).is_absolute() else out_dir / x for x in outputs]


def run_band6_pipeline(root: Path, path: Path, spec: dict, model_info: dict, update, command) -> None:
    import numpy as np
    import soundfile as sf
    import torch

    original = path / 'original.wav'
    orig_data, rate = sf.read(original, dtype='float32', always_2d=True)
    frames = len(orig_data)
    semitones = int(spec.get('semitones') or 0)
    keep_drums = bool(spec.get('keep_drums_pitch', True))
    fmt = spec.get('format') or 'wav'
    if fmt not in BAND_CODECS:
        fmt = 'wav'

    torch.set_num_threads(4)
    device = 'cpu'
    fallback = None
    if spec.get('compute', 'auto') != 'cpu' and torch.cuda.is_available():
        try:
            (torch.ones(4, device='cuda') * 2).sum().item()
            device = 'cuda'
        except Exception as exc:
            fallback = str(exc)[:500]

    update(
        stage='載入 BS-RoFormer-SW 六軌模型',
        step=1,
        progress=None,
        model=model_info['id'],
        duration=frames / rate,
        keep_drums_pitch=keep_drums,
        fallback_reason=fallback,
    )

    sep_started = time.perf_counter()
    raw_dir = path / 'band_raw'
    try:
        candidates = _run_bs_roformer_sw(model_info, original, raw_dir, device, update)
    except Exception as exc:
        if device != 'cuda':
            raise
        fallback = ('GPU 顯存不足，已改用 CPU：' if 'out of memory' in str(exc).lower() else '') + str(exc)[:450]
        device = 'cpu'
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        update(stage='GPU 處理失敗，改用 CPU 重試', progress=None, fallback_reason=fallback)
        candidates = _run_bs_roformer_sw(model_info, original, raw_dir, 'cpu', update)
    band_seconds = round(time.perf_counter() - sep_started, 3)

    # Read & sample-align all 6 stems.
    work_dir = path / 'band_work'
    work_dir.mkdir(exist_ok=True)
    stem_wavs: dict[str, Path] = {}
    for key, _, _ in BAND_STEMS:
        found = _match_stem_file(candidates, key)
        if found is None:
            raise RuntimeError(f'BS-RoFormer-SW 未產生 {key} 音軌，請查看工作記錄。')
        data, sr = sf.read(found, dtype='float32', always_2d=True)
        if sr != rate:
            raise RuntimeError(f'{key} 取樣率異常（{sr} Hz）')
        dst = work_dir / f'{key}.wav'
        sf.write(dst, align(data, frames), rate, subtype='FLOAT')
        stem_wavs[key] = dst

    # Optional parallel Rubber Band R3 pitch-shift.
    pitch_started = time.perf_counter()
    stem_semitones: dict[str, int] = {}
    shifted_wavs: dict[str, Path] = {}
    to_shift: list[tuple[str, int]] = []
    for key, _, _ in BAND_STEMS:
        target_st = 0 if (key == 'drums' and keep_drums) else semitones
        stem_semitones[key] = target_st
        if target_st == 0:
            shifted_wavs[key] = stem_wavs[key]
        else:
            to_shift.append((key, target_st))

    if to_shift:
        max_workers = min(len(to_shift), max(1, (os.cpu_count() or 2) // 2))
        update(stage=f'R3 並行轉調（0/{len(to_shift)}）', step=2, progress=0.0)

        def _shift_one(pair):
            key, st = pair
            dst = work_dir / f'{key}_shifted.wav'
            pitch_file(root, stem_wavs[key], dst, st, frames, command)
            return key, dst

        done = 0
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_shift_one, p) for p in to_shift]
            for fut in as_completed(futs):
                key, dst = fut.result()
                shifted_wavs[key] = dst
                done += 1
                update(
                    stage=f'R3 並行轉調（{done}/{len(to_shift)} · {key}）',
                    step=2,
                    progress=round(done / len(to_shift) * 100, 1),
                )
    band_pitch_seconds = round(time.perf_counter() - pitch_started, 3)

    # Compute summed mix for shared-gain protection & waveform preview.
    export_started = time.perf_counter()
    update(stage='匯出 6 軌與打包 ZIP', step=3, progress=None)
    mixed = np.zeros((frames, 2), dtype='float32')
    loaded_stems: dict[str, np.ndarray] = {}
    for key, _, _ in BAND_STEMS:
        arr, _ = sf.read(shifted_wavs[key], dtype='float32', always_2d=True)
        loaded_stems[key] = arr
        mixed += arr
    peak = float(np.max(np.abs(mixed)))
    gain = min(1.0, 0.999 / max(peak, 1e-12))

    # Write final user-facing exports with identical shared gain across all 6 stems.
    exports_dir = path / 'band_exports'
    exports_dir.mkdir(exist_ok=True)
    exported_list = []
    for key, label, prefix in BAND_STEMS:
        st = stem_semitones[key]
        suffix = f'_{st:+d}st' if st else '_原調'
        filename = f'{prefix}{suffix}.{fmt}'
        out_path = exports_dir / filename
        if fmt == 'wav':
            sf.write(out_path, loaded_stems[key] * gain, rate, subtype='PCM_24')
        else:
            temp_f32 = work_dir / f'{key}_gain.wav'
            sf.write(temp_f32, loaded_stems[key] * gain, rate, subtype='FLOAT')
            command([root / 'bin/ffmpeg.exe', '-hide_banner', '-loglevel', 'error', '-y', '-i', temp_f32, *BAND_CODECS[fmt], out_path])
            temp_f32.unlink(missing_ok=True)
        exported_list.append({
            'id': key,
            'label': label,
            'filename': filename,
            'semitones': st,
            'bytes': out_path.stat().st_size,
        })

    # Package ZIP (stored, fast) for one-click download.
    zip_path = exports_dir / '樂團6軌.zip'
    zip_tmp = exports_dir / 'band6.tmp'
    with zipfile.ZipFile(zip_tmp, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for item in exported_list:
            zf.write(exports_dir / item['filename'], arcname=item['filename'])
    zip_tmp.replace(zip_path)

    # Compute peaks from summed mix for main waveform display.
    mono = np.max(np.abs(mixed * gain), axis=1)
    peaks = [float(np.max(x)) if len(x) else 0 for x in np.array_split(mono, 180)]
    del mixed, loaded_stems

    # Clean large intermediate raw directory to save disk space.
    shutil.rmtree(raw_dir, ignore_errors=True)
    shutil.rmtree(work_dir, ignore_errors=True)

    update(
        state='complete',
        stage='樂團 6 軌已準備好',
        progress=100,
        step=4,
        band_exports_version=1,
        band_tracks=exported_list,
        band_seconds=band_seconds,
        band_pitch_seconds=band_pitch_seconds,
        export='樂團6軌.zip',
        export_seconds=round(time.perf_counter() - export_started, 3),
        comparison_gain=gain,
        gain_reduction_db=round(-20 * float(np.log10(gain)), 2),
        peaks=peaks,
        waveforms={'band_mix': peaks},
        duration=frames / rate,
        elapsed=round(time.time() - spec['_started'], 1),
    )
