"""Aria Studio model catalog, custom folder discovery, and allowlisted downloader.

Only the user's own local backend initiates downloads directly from upstream
public repositories (GitHub / Hugging Face). No third-party weights are bundled.
"""
import hashlib
import json
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import certifi
import requests

ALLOWED_HOSTS = (
    'github.com',
    'raw.githubusercontent.com',
    'release-assets.githubusercontent.com',
    'objects.githubusercontent.com',
    'huggingface.co',
    'hf.co',
    'cdn-lfs.huggingface.co',
    'cdn-lfs-us-1.hf.co',
    'cdn-lfs-eu-1.hf.co',
)

# Curated top-quality recommended models (no bundled weights).
RECOMMENDED_MODELS = [
    {
        'id': 'model_bs_roformer_ep_317_sdr_12.9755.ckpt',
        'slot': 'pure_instrumental',
        'slot_label': '純伴奏（去所有人聲）',
        'label': 'BS-RoFormer-Viperx-1297',
        'description': '目前開源去人聲頂級標竿，伴奏飽滿度與人聲乾淨度最均衡。建議 NVIDIA 6 GB+ 顯存。',
        'arch': 'mdxc',
        'size_mb': 610,
        'license_note': '第三方社群權重 · 僅供個人／研究使用，授權以原作者頁面為準',
        'files': [
            {
                'filename': 'model_bs_roformer_ep_317_sdr_12.9755.ckpt',
                'urls': [
                    'https://huggingface.co/Eddycrack864/Music-Source-Separation-Training/resolve/main/model_bs_roformer_ep_317_sdr_12.9755.ckpt',
                    'https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/model_bs_roformer_ep_317_sdr_12.9755.ckpt',
                ],
                'expected_bytes': 639331213,
            },
            {
                'filename': 'model_bs_roformer_ep_317_sdr_12.9755.yaml',
                'urls': [
                    'https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/mdx_c_configs/model_bs_roformer_ep_317_sdr_12.9755.yaml',
                    'https://huggingface.co/Eddycrack864/Music-Source-Separation-Training/resolve/main/model_bs_roformer_ep_317_sdr_12.9755.yaml',
                ],
            },
        ],
    },
    {
        'id': 'mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt',
        'slot': 'karaoke',
        'slot_label': '含和聲伴奏（只去主唱）',
        'label': 'Mel-Band RoFormer Karaoke',
        'description': '只移除主唱並完整保留和聲／合音（SDR 約高於舊世代 KARA 2 約 3.6 dB）。建議 6–8 GB+ 顯存。',
        'arch': 'mdxc',
        'size_mb': 871,
        'license_note': '第三方社群權重 · 僅供個人／研究使用，授權以原作者頁面為準',
        'files': [
            {
                'filename': 'mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt',
                'urls': [
                    'https://huggingface.co/shiromiya/audio-separation-models/resolve/main/mel_band_roformer_karaoke_aufr33_viperx/mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt',
                    'https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt',
                ],
                'expected_bytes': 913096801,
            },
            {
                'filename': 'config_mel_band_roformer_karaoke.yaml',
                'urls': [
                    'https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/mdx_c_configs/config_mel_band_roformer_karaoke.yaml',
                ],
            },
        ],
    },
    {
        'id': 'BS-Roformer-SW.ckpt',
        'slot': 'band_6stem',
        'slot_label': '樂團 6 軌（人聲／鼓／貝斯／吉他／鋼琴／其他）',
        'label': 'BS-RoFormer-SW',
        'description': '目前開源 6 軌樂團分軌最強模型，專為樂團排練、消音練習與樂手扒譜設計。建議 6–8 GB+ 顯存。',
        'arch': 'mdxc',
        'size_mb': 667,
        'license_note': '第三方社群權重 · 僅供個人／研究使用，授權以原作者頁面為準',
        'files': [
            {
                'filename': 'BS-Roformer-SW.ckpt',
                'urls': [
                    'https://huggingface.co/enerjazzer/BS-ROFO-SW-Fixed/resolve/main/BS-Rofo-SW-Fixed.ckpt',
                    'https://huggingface.co/FractalSurfer/BS-RoFormer-SW-6stem/resolve/main/BS-Rofo-SW-Fixed.ckpt',
                ],
                'expected_bytes': 699412152,
                'sha256': '24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e',
            },
            {
                'filename': 'BS-Roformer-SW.yaml',
                'urls': [
                    'https://huggingface.co/enerjazzer/BS-ROFO-SW-Fixed/resolve/main/BS-Rofo-SW-Fixed.yaml',
                    'https://huggingface.co/FractalSurfer/BS-RoFormer-SW-6stem/resolve/main/BS-Rofo-SW-Fixed.yaml',
                ],
            },
        ],
    },
]

BAND_6STEM_FILENAMES = ('BS-Roformer-SW.ckpt', 'BS-Rofo-SW-Fixed.ckpt')

# Known friendly labels for lightweight/legacy models found in models/ or custom folders.
KNOWN_MODELS = {
    'UVR-MDX-NET-Inst_HQ_3.onnx': {
        'label': 'Inst HQ 3 · 一般伴奏',
        'description': '輕量 MDX-Net 一般伴奏模型，適合低顯存或 CPU 環境。',
        'arch': 'mdx',
    },
    'UVR_MDXNET_KARA_2.onnx': {
        'label': 'KARA 2 · 卡拉 OK（輕量）',
        'description': '輕量 MDX-Net 卡拉 OK 模型，保留部分和聲、速度快。',
        'arch': 'mdx',
    },
}

DEFAULT_MODEL = 'UVR-MDX-NET-Inst_HQ_3.onnx'


def _settings_path(data_dir: Path) -> Path:
    return data_dir / 'settings.json'


def _checksums_path(data_dir: Path) -> Path:
    return data_dir / 'model-checksums.json'


def load_settings(data_dir: Path) -> dict:
    p = _settings_path(data_dir)
    if not p.is_file():
        return {'custom_models_dir': ''}
    try:
        raw = json.loads(p.read_text('utf-8'))
        if not isinstance(raw, dict):
            return {'custom_models_dir': ''}
        custom = str(raw.get('custom_models_dir') or '').strip()
        return {'custom_models_dir': custom}
    except (OSError, ValueError):
        return {'custom_models_dir': ''}


def save_settings(data_dir: Path, settings: dict) -> dict:
    data_dir.mkdir(parents=True, exist_ok=True)
    clean = {'custom_models_dir': str(settings.get('custom_models_dir') or '').strip()}
    tmp = data_dir / f'settings.{os.getpid()}.tmp'
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), 'utf-8')
    tmp.replace(_settings_path(data_dir))
    return clean


def validate_custom_dir(raw_path: str) -> str:
    text = (raw_path or '').strip().strip('"')
    if not text:
        return ''
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        raise ValueError('請輸入完整的資料夾絕對路徑（例如 D:\\UVR\\models）')
    resolved = candidate.resolve()
    if not resolved.exists() or not resolved.is_dir():
        raise ValueError(f'找不到資料夾：{resolved}')
    return str(resolved)


def _find_yaml_for_ckpt(ckpt_path: Path, folder: Path) -> Path | None:
    for item in RECOMMENDED_MODELS:
        if item['id'] == ckpt_path.name:
            for f in item['files']:
                if f['filename'].endswith('.yaml'):
                    cand = folder / f['filename']
                    if cand.is_file():
                        return cand
    for cand in (folder / (ckpt_path.stem + '.yaml'), folder / ('config_' + ckpt_path.stem + '.yaml')):
        if cand.is_file():
            return cand
    return None


def _recommended_by_id() -> dict:
    return {item['id']: item for item in RECOMMENDED_MODELS}


def is_recommended_ready(folder: Path, item: dict) -> bool:
    return all((folder / f['filename']).is_file() for f in item['files'])


def discover_models(root: Path, data_dir: Path) -> list[dict]:
    """Return ordered catalog combining recommended, known, and custom-folder models."""
    settings = load_settings(data_dir)
    models_dir = root / 'models'
    custom_dir_str = settings.get('custom_models_dir', '')
    scan_dirs: list[tuple[str, Path]] = [('builtin', models_dir)]
    if custom_dir_str:
        cpath = Path(custom_dir_str)
        if cpath.is_dir() and cpath.resolve() != models_dir.resolve():
            scan_dirs.append(('custom', cpath))

    rec_map = _recommended_by_id()
    found: dict[str, dict] = {}

    # Scan folders for runnable .onnx, .ckpt (with yaml), and .pth files.
    for source_kind, folder in scan_dirs:
        if not folder.is_dir():
            continue
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file():
                continue
            ext = entry.suffix.lower()
            name = entry.name
            if name in found or name in BAND_6STEM_FILENAMES:
                continue
            if ext == '.onnx':
                known = KNOWN_MODELS.get(name)
                found[name] = {
                    'id': name,
                    'label': known['label'] if known else Path(name).stem,
                    'description': known['description'] if known else '自訂 MDX-Net 模型（.onnx）。',
                    'arch': 'mdx',
                    'ready': True,
                    'source': source_kind,
                    'model_dir': str(folder),
                    'bytes': entry.stat().st_size,
                }
            elif ext == '.ckpt':
                yaml_path = _find_yaml_for_ckpt(entry, folder)
                rec = rec_map.get(name)
                ready = yaml_path is not None
                found[name] = {
                    'id': name,
                    'label': rec['label'] if rec else Path(name).stem,
                    'description': (rec['description'] if rec else '自訂 MDXC / RoFormer 模型（.ckpt）。')
                    if ready
                    else f'缺少對應的 .yaml 設定檔，請一併放入 {folder.name}/ 資料夾。',
                    'arch': 'mdxc',
                    'ready': ready,
                    'source': 'recommended' if rec else source_kind,
                    'model_dir': str(folder),
                    'yaml_file': yaml_path.name if yaml_path else None,
                    'bytes': entry.stat().st_size,
                }
            elif ext == '.pth':
                found[name] = {
                    'id': name,
                    'label': Path(name).stem,
                    'description': '自訂 VR Arch 模型（.pth）。',
                    'arch': 'vr',
                    'ready': True,
                    'source': source_kind,
                    'model_dir': str(folder),
                    'bytes': entry.stat().st_size,
                }

    # Ensure known built-ins stay listed even when missing (preserves v1.3.2 guidance).
    ordered: list[dict] = []
    seen: set[str] = set()
    for name, info in KNOWN_MODELS.items():
        if name in found:
            ordered.append(found[name])
        else:
            ordered.append({
                'id': name,
                'label': info['label'],
                'description': info['description'],
                'arch': info['arch'],
                'ready': False,
                'source': 'builtin',
                'model_dir': str(models_dir),
                'bytes': 0,
            })
        seen.add(name)

    # Put ready recommended RoFormers right after known built-ins (skip 6-stem band model).
    for rec in RECOMMENDED_MODELS:
        if rec.get('slot') == 'band_6stem':
            continue
        rid = rec['id']
        if rid in found and rid not in seen:
            ordered.append(found[rid])
            seen.add(rid)

    # Remaining custom models discovered from models/ or custom_models_dir.
    for name, entry in found.items():
        if name not in seen:
            ordered.append(entry)
            seen.add(name)

    return ordered


def band_6stem_status(root: Path, data_dir: Path) -> dict:
    """Locate a ready 6-stem BS-RoFormer-SW checkpoint + yaml in models/ or custom dir."""
    settings = load_settings(data_dir)
    models_dir = root / 'models'
    custom_dir_str = settings.get('custom_models_dir', '')
    dirs = [models_dir]
    if custom_dir_str and Path(custom_dir_str).is_dir() and Path(custom_dir_str).resolve() != models_dir.resolve():
        dirs.append(Path(custom_dir_str))
    for folder in dirs:
        for ckpt_name in BAND_6STEM_FILENAMES:
            ckpt = folder / ckpt_name
            yaml_path = folder / (Path(ckpt_name).stem + '.yaml')
            if ckpt.is_file() and yaml_path.is_file():
                return {
                    'id': 'BS-Roformer-SW.ckpt',
                    'filename': ckpt_name,
                    'yaml_file': yaml_path.name,
                    'label': 'BS-RoFormer-SW · 六軌',
                    'ready': True,
                    'model_dir': str(folder),
                }
    return {
        'id': 'BS-Roformer-SW.ckpt',
        'filename': 'BS-Roformer-SW.ckpt',
        'yaml_file': 'BS-Roformer-SW.yaml',
        'label': 'BS-RoFormer-SW · 六軌',
        'ready': False,
        'model_dir': str(models_dir),
    }


def resolve_model_entry(root: Path, data_dir: Path, model_id: str) -> dict | None:
    if not model_id or '/' in model_id or '\\' in model_id or '..' in model_id:
        return None
    for item in discover_models(root, data_dir):
        if item['id'] == model_id:
            return item
    return None


def recommended_status(root: Path, data_dir: Path) -> list[dict]:
    settings = load_settings(data_dir)
    models_dir = root / 'models'
    custom_dir_str = settings.get('custom_models_dir', '')
    dirs = [models_dir]
    if custom_dir_str and Path(custom_dir_str).is_dir():
        dirs.append(Path(custom_dir_str))
    result = []
    for rec in RECOMMENDED_MODELS:
        ready_dir = next((d for d in dirs if is_recommended_ready(d, rec)), None)
        result.append({
            **rec,
            'ready': ready_dir is not None,
            'location': str(ready_dir) if ready_dir else str(models_dir),
        })
    return result


def _is_allowed_host(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != 'https':
        return False
    host = (parsed.hostname or '').lower()
    return any(host == h or host.endswith('.' + h) for h in ALLOWED_HOSTS)


def _record_checksum(data_dir: Path, filename: str, digest: str, url: str) -> None:
    p = _checksums_path(data_dir)
    try:
        saved = json.loads(p.read_text('utf-8')) if p.is_file() else {}
    except (OSError, ValueError):
        saved = {}
    saved[filename] = {'sha256': digest, 'url': url, 'updated': time.time()}
    tmp = data_dir / f'model-checksums.{os.getpid()}.tmp'
    tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), 'utf-8')
    tmp.replace(p)


class ModelDownloader:
    """Single-flight background downloader with mirror fallback and parallel Range fetching."""

    def __init__(self):
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict = {
            'state': 'idle',
            'model_id': None,
            'label': None,
            'filename': None,
            'downloaded': 0,
            'total': 0,
            'progress': None,
            'speed_mbps': 0.0,
            'error': None,
        }

    def status(self) -> dict:
        with self._lock:
            return dict(self._state)

    def cancel(self) -> dict:
        with self._lock:
            if self._state['state'] == 'downloading':
                self._cancel.set()
            return dict(self._state)

    def start(self, root: Path, data_dir: Path, model_id: str) -> dict:
        rec = _recommended_by_id().get(model_id)
        if not rec:
            raise ValueError('找不到指定的推薦模型')
        with self._lock:
            if self._thread and self._thread.is_alive() and self._state['state'] == 'downloading':
                raise RuntimeError('目前已有模型正在下載，請先等待完成或取消')
            target_dir = root / 'models'
            target_dir.mkdir(parents=True, exist_ok=True)
            need_mb = int(rec['size_mb']) + 200
            free_mb = shutil.disk_usage(target_dir).free / (1024 * 1024)
            if free_mb < need_mb:
                raise RuntimeError(
                    f'硬碟剩餘空間不足（目前僅剩 {int(free_mb)} MB，下載 {rec["label"]} 至少需要 {need_mb} MB）'
                )
            self._cancel.clear()
            self._state = {
                'state': 'downloading',
                'model_id': rec['id'],
                'label': rec['label'],
                'filename': rec['files'][0]['filename'],
                'downloaded': 0,
                'total': int(rec['size_mb']) * 1024 * 1024,
                'progress': 0.0,
                'speed_mbps': 0.0,
                'error': None,
            }
            self._thread = threading.Thread(
                target=self._run,
                args=(target_dir, data_dir, rec),
                daemon=True,
            )
            self._thread.start()
            return dict(self._state)

    def _download_single(self, url: str, part: Path, expected_total: int, started_at: float) -> int:
        with requests.get(
            url,
            stream=True,
            allow_redirects=True,
            timeout=(15, 60),
            headers={'User-Agent': 'AriaStudio'},
            verify=certifi.where(),
        ) as resp:
            resp.raise_for_status()
            for hop in list(resp.history) + [resp]:
                if not _is_allowed_host(hop.url):
                    raise RuntimeError(f'重新導向網域不在白名單內：{hop.url}')
            cl = resp.headers.get('Content-Length')
            total = int(cl) if cl and cl.isdigit() else expected_total
            with self._lock:
                self._state['total'] = max(total, 1)
            done = 0
            last_tick = 0.0
            with part.open('wb') as out:
                for chunk in resp.iter_content(chunk_size=512 * 1024):
                    if self._cancel.is_set():
                        raise RuntimeError('DOWNLOAD_CANCELLED')
                    if not chunk:
                        continue
                    out.write(chunk)
                    done += len(chunk)
                    now = time.monotonic()
                    if now - last_tick >= 0.2:
                        last_tick = now
                        elapsed = max(now - started_at, 0.1)
                        pct = min(99.5, round(done / max(total, 1) * 100, 1))
                        with self._lock:
                            self._state.update(
                                downloaded=done,
                                progress=pct,
                                speed_mbps=round(done / 1048576 / elapsed, 2),
                            )
            return done

    def _download_parallel(self, final_url: str, part: Path, total: int, started_at: float) -> int:
        chunk_size = 4 * 1024 * 1024  # 4 MB segments
        ranges = [(s, min(s + chunk_size - 1, total - 1)) for s in range(0, total, chunk_size)]
        with self._lock:
            self._state.update(total=total, downloaded=0, progress=0.0)
        # Pre-size file once so parallel workers write disjoint offsets safely.
        with part.open('wb') as f:
            f.seek(total - 1)
            f.write(b'\0')

        write_lock = threading.Lock()
        prog_lock = threading.Lock()
        done = [0]
        last_tick = [0.0]

        def fetch_range(seg):
            start_b, end_b = seg
            for attempt in range(4):
                if self._cancel.is_set():
                    raise RuntimeError('DOWNLOAD_CANCELLED')
                try:
                    with requests.get(
                        final_url,
                        headers={'Range': f'bytes={start_b}-{end_b}', 'User-Agent': 'AriaStudio'},
                        stream=True,
                        allow_redirects=True,
                        timeout=(15, 35),
                        verify=certifi.where(),
                    ) as resp:
                        if resp.status_code not in (200, 206):
                            raise RuntimeError(f'HTTP {resp.status_code}')
                        for hop in list(resp.history) + [resp]:
                            if not _is_allowed_host(hop.url):
                                raise RuntimeError(f'重新導向網域不在白名單內：{hop.url}')
                        pos = start_b
                        local_added = 0
                        for chunk in resp.iter_content(chunk_size=256 * 1024):
                            if self._cancel.is_set():
                                raise RuntimeError('DOWNLOAD_CANCELLED')
                            if not chunk:
                                continue
                            with write_lock:
                                with part.open('r+b') as out:
                                    out.seek(pos)
                                    out.write(chunk)
                            pos += len(chunk)
                            local_added += len(chunk)
                            with prog_lock:
                                done[0] += len(chunk)
                                now = time.monotonic()
                                if now - last_tick[0] >= 0.2:
                                    last_tick[0] = now
                                    elapsed = max(now - started_at, 0.1)
                                    pct = min(99.5, round(done[0] / total * 100, 1))
                                    with self._lock:
                                        self._state.update(
                                            downloaded=done[0],
                                            progress=pct,
                                            speed_mbps=round(done[0] / 1048576 / elapsed, 2),
                                        )
                        expected_len = end_b - start_b + 1
                        if local_added != expected_len:
                            raise RuntimeError(f'區段長度不符 ({local_added}/{expected_len})')
                        return expected_len
                except Exception as exc:
                    if str(exc) == 'DOWNLOAD_CANCELLED' or self._cancel.is_set():
                        raise RuntimeError('DOWNLOAD_CANCELLED')
                    if attempt == 3:
                        raise
                    time.sleep(0.5 * (attempt + 1))

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(fetch_range, seg) for seg in ranges]
            for fut in as_completed(futures):
                fut.result()
        return done[0]

    def _run(self, target_dir: Path, data_dir: Path, rec: dict) -> None:
        part_files: list[Path] = []
        try:
            for fspec in rec['files']:
                urls = fspec.get('urls') or [fspec['url']]
                filename = fspec['filename']
                dest = target_dir / filename
                part = target_dir / (filename + '.part')
                if part not in part_files:
                    part_files.append(part)
                with self._lock:
                    self._state.update(filename=filename)

                last_err = None
                succeeded = False
                for url in urls:
                    if self._cancel.is_set():
                        raise RuntimeError('DOWNLOAD_CANCELLED')
                    if not _is_allowed_host(url):
                        last_err = RuntimeError(f'下載來源不在安全白名單內：{url}')
                        continue
                    try:
                        started_at = time.monotonic()
                        total_bytes = int(fspec.get('expected_bytes') or 0)
                        use_parallel = False
                        final_url = url
                        if filename.endswith('.ckpt'):
                            hr = requests.head(
                                url,
                                allow_redirects=True,
                                timeout=15,
                                headers={'User-Agent': 'AriaStudio'},
                                verify=certifi.where(),
                            )
                            hr.raise_for_status()
                            for hop in list(hr.history) + [hr]:
                                if not _is_allowed_host(hop.url):
                                    raise RuntimeError(f'重新導向網域不在白名單內：{hop.url}')
                            cl = hr.headers.get('Content-Length')
                            if cl and cl.isdigit():
                                total_bytes = int(cl)
                            final_url = hr.url
                            use_parallel = (
                                hr.headers.get('Accept-Ranges', '').lower() == 'bytes'
                                and total_bytes >= 8 * 1024 * 1024
                            )
                        if use_parallel:
                            self._download_parallel(final_url, part, total_bytes, started_at)
                        else:
                            self._download_single(url, part, max(total_bytes, 1), started_at)

                        expected_bytes = fspec.get('expected_bytes')
                        if expected_bytes and part.stat().st_size != expected_bytes:
                            raise RuntimeError(f'檔案大小不符 ({part.stat().st_size}/{expected_bytes})')
                        succeeded = True
                        used_url = url
                        break
                    except Exception as exc:
                        if str(exc) == 'DOWNLOAD_CANCELLED' or self._cancel.is_set():
                            raise RuntimeError('DOWNLOAD_CANCELLED')
                        last_err = exc
                        try:
                            part.unlink(missing_ok=True)
                        except OSError:
                            pass
                if not succeeded:
                    raise last_err or RuntimeError(f'{filename} 下載失敗')

                hasher = hashlib.sha256()
                with part.open('rb') as f:
                    for block in iter(lambda: f.read(1024 * 1024), b''):
                        hasher.update(block)
                digest = hasher.hexdigest()
                expected_sha = fspec.get('sha256')
                if expected_sha and digest.lower() != expected_sha.lower():
                    raise RuntimeError(f'{filename} 校驗失敗，已自動刪除')
                part.replace(dest)
                if part in part_files:
                    part_files.remove(part)
                _record_checksum(data_dir, filename, digest, used_url)

            final_size = sum((target_dir / f['filename']).stat().st_size for f in rec['files'] if (target_dir / f['filename']).is_file())
            with self._lock:
                self._state.update(state='complete', downloaded=final_size, total=final_size, progress=100.0, speed_mbps=0.0, error=None)
        except Exception as exc:
            for pf in part_files:
                try:
                    pf.unlink(missing_ok=True)
                except OSError:
                    pass
            msg = str(exc)
            with self._lock:
                if msg == 'DOWNLOAD_CANCELLED' or self._cancel.is_set():
                    self._state.update(state='cancelled', progress=None, speed_mbps=0.0, error='下載已取消')
                else:
                    self._state.update(
                        state='failed',
                        progress=None,
                        speed_mbps=0.0,
                        error=f'下載失敗：{msg[:240]}。若連結失效，也可手動將檔案放入 models/ 資料夾。',
                    )


DOWNLOADER = ModelDownloader()
