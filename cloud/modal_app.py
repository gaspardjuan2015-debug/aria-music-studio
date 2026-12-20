"""Aria Studio Cloud (Modal Serverless GPU backend) — upload-only, zero-retention.

Supports:
  - HTDemucs_6s (Meta, MIT) — fast, pre-cached in image
  - BS-RoFormer-Viperx-1297 (pure instrumental) — cached in Modal Volume
  - Mel-Band RoFormer Karaoke (lead removal, keeps harmonies) — cached in Modal Volume
  - BS-RoFormer-SW (6-stem band separation) — cached in Modal Volume

User audio is processed strictly in /tmp and deleted immediately after returning
the response. Only public model weights are persisted in the Modal Volume.

Deploy:
    modal deploy cloud/modal_app.py

Cost guardrail:
    Set Workspace "Usage limit" -> Spend limit to $0 in the Modal dashboard.
"""
import gc
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from collections import defaultdict
from pathlib import Path

import modal

APP_NAME = "aria-studio-cloud"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_DURATION_SECONDS = 360           # 6 minutes
DAILY_LIMIT_PER_IP = 5               # Basic abuse guardrail (in-memory)

MODELS_VOLUME = modal.Volume.from_name("aria-model-cache", create_if_missing=True)
MODELS_DIR = Path("/models")

BAND_STEMS = (
    ("vocals", "人聲", "01_人聲"),
    ("drums", "鼓組", "02_鼓組"),
    ("bass", "貝斯", "03_貝斯"),
    ("guitar", "吉他", "04_吉他"),
    ("piano", "鋼琴／鍵盤", "05_鋼琴鍵盤"),
    ("other", "其他", "06_其他"),
)

# Verified fast Hugging Face / GitHub download sources for RoFormer models.
ROFORMER_SPECS = {
    "bs1297": {
        "ckpt": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "yaml": "model_bs_roformer_ep_317_sdr_12.9755.yaml",
        "label": "BS-RoFormer-1297",
        "files": [
            (
                "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
                [
                    "https://huggingface.co/Eddycrack864/Music-Source-Separation-Training/resolve/main/model_bs_roformer_ep_317_sdr_12.9755.ckpt",
                    "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/model_bs_roformer_ep_317_sdr_12.9755.ckpt",
                ],
            ),
            (
                "model_bs_roformer_ep_317_sdr_12.9755.yaml",
                [
                    "https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/mdx_c_configs/model_bs_roformer_ep_317_sdr_12.9755.yaml",
                ],
            ),
        ],
    },
    "karaoke": {
        "ckpt": "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
        "yaml": "config_mel_band_roformer_karaoke.yaml",
        "label": "Mel-Band RoFormer Karaoke",
        "files": [
            (
                "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
                [
                    "https://huggingface.co/shiromiya/audio-separation-models/resolve/main/mel_band_roformer_karaoke_aufr33_viperx/mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
                    "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
                ],
            ),
            (
                "config_mel_band_roformer_karaoke.yaml",
                [
                    "https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/mdx_c_configs/config_mel_band_roformer_karaoke.yaml",
                ],
            ),
        ],
    },
    "bs_sw": {
        "ckpt": "BS-Roformer-SW.ckpt",
        "yaml": "BS-Roformer-SW.yaml",
        "label": "BS-RoFormer-SW",
        "files": [
            (
                "BS-Roformer-SW.ckpt",
                [
                    "https://huggingface.co/enerjazzer/BS-ROFO-SW-Fixed/resolve/main/BS-Rofo-SW-Fixed.ckpt",
                    "https://huggingface.co/FractalSurfer/BS-RoFormer-SW-6stem/resolve/main/BS-Rofo-SW-Fixed.ckpt",
                ],
            ),
            (
                "BS-Roformer-SW.yaml",
                [
                    "https://huggingface.co/enerjazzer/BS-ROFO-SW-Fixed/resolve/main/BS-Rofo-SW-Fixed.yaml",
                    "https://huggingface.co/FractalSurfer/BS-RoFormer-SW-6stem/resolve/main/BS-Rofo-SW-Fixed.yaml",
                ],
            ),
        ],
    },
}

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg", "rubberband-cli", "libsndfile1")
    .pip_install(
        "fastapi[standard]>=0.115",
        "python-multipart>=0.0.12",
        "requests>=2.32",
        "certifi>=2024.0",
        "torch>=2.3",
        "torchaudio>=2.3",
        "demucs>=4.0.1",
        "audio-separator[gpu]>=0.30",
        "soundfile>=0.12",
        "numpy>=1.26,<2.2",
    )
    .run_commands(
        "python -c \"from demucs.pretrained import get_model; get_model('htdemucs_6s')\""
    )
)

app = modal.App(APP_NAME, image=image)

_rate_lock = threading.Lock()
_rate_log: dict[str, list[float]] = defaultdict(list)


def _check_rate_limit(client_ip: str) -> None:
    now = time.time()
    cutoff = now - 86400
    with _rate_lock:
        hits = [t for t in _rate_log[client_ip] if t > cutoff]
        if len(hits) >= DAILY_LIMIT_PER_IP:
            _rate_log[client_ip] = hits
            raise RuntimeError(f"已達今日免費體驗上限（{DAILY_LIMIT_PER_IP} 首／天），請明天再試。")
        hits.append(now)
        _rate_log[client_ip] = hits


def _safe_title(name: str) -> str:
    stem = Path(name or "Aria").stem
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")[:60] or "Aria"


def _run_cmd(args: list[str]) -> None:
    proc = subprocess.run(args, capture_output=True)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace")[-1200:]
        raise RuntimeError(err or f"Command failed: {args[0]}")


def _align(samples, frames: int):
    import numpy as np

    if samples.ndim != 2 or samples.shape[1] != 2 or not np.isfinite(samples).all():
        raise RuntimeError("音訊聲道或數值異常")
    if len(samples) >= frames:
        return samples[:frames]
    return np.pad(samples, ((0, frames - len(samples)), (0, 0)))


def _pitch_shift(src: Path, dst: Path, semitones: int, frames: int) -> None:
    import soundfile as sf

    if semitones == 0:
        shutil.copy2(src, dst)
        return
    raw = dst.with_name(dst.stem + ".r3.wav")
    _run_cmd(["rubberband", "--quiet", "--fine", "--pitch", str(semitones), str(src), str(raw)])
    data, sr = sf.read(raw, dtype="float32", always_2d=True)
    if sr != 44100:
        raise RuntimeError("轉調後取樣率異常")
    sf.write(dst, _align(data, frames), sr, subtype="FLOAT")
    raw.unlink(missing_ok=True)


def _ensure_roformer_cached(model_key: str) -> dict:
    import certifi
    import requests

    spec = ROFORMER_SPECS[model_key]
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    downloaded_any = False
    for fname, urls in spec["files"]:
        dest = MODELS_DIR / fname
        if dest.is_file() and dest.stat().st_size > 0:
            continue
        last_err = None
        for url in urls:
            try:
                tmp = MODELS_DIR / (fname + ".part")
                with requests.get(
                    url,
                    stream=True,
                    allow_redirects=True,
                    timeout=(15, 120),
                    headers={"User-Agent": "AriaStudioCloud"},
                    verify=certifi.where(),
                ) as resp:
                    resp.raise_for_status()
                    with tmp.open("wb") as out:
                        for chunk in resp.iter_content(chunk_size=1024 * 1024):
                            if chunk:
                                out.write(chunk)
                tmp.replace(dest)
                downloaded_any = True
                break
            except Exception as exc:
                last_err = exc
        else:
            raise RuntimeError(f"下載 {fname} 失敗：{last_err}")
    if downloaded_any:
        MODELS_VOLUME.commit()
    return spec


def _match_stem(candidates: list[Path], key: str) -> Path | None:
    pat = re.compile(rf"\({re.escape(key)}\)", re.IGNORECASE)
    for c in candidates:
        if c.is_file() and pat.search(c.name):
            return c
    for c in candidates:
        if c.is_file() and key in c.stem.lower():
            return c
    return None


@app.cls(
    gpu=["L4", "A10G", "T4"],  # Instant fallback across available GPU pools
    cpu=8,  # Run all 5-6 Rubber Band R3 shifts + MP3 encodes in a single wave to minimize GPU idle billing
    memory=12288,
    timeout=420,
    scaledown_window=30,  # Short idle window to preserve $30/month free credits
    max_containers=2,
    volumes={str(MODELS_DIR): MODELS_VOLUME},
)
class AriaCloudEngine:
    @modal.enter()
    def init(self):
        import torch
        from demucs.pretrained import get_model

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.demucs_model = get_model("htdemucs_6s")
        self.demucs_model.to(self.device).eval()

    def _run_htdemucs(self, mix_np, frames: int) -> dict:
        import torch
        from demucs.apply import apply_model

        wav_tensor = torch.from_numpy(mix_np.T.copy()).unsqueeze(0).to(self.device)
        with torch.inference_mode():
            estimates = apply_model(
                self.demucs_model,
                wav_tensor,
                device=self.device,
                shifts=1,
                split=True,
                overlap=0.25,
                progress=False,
            )[0].cpu().numpy()
        return {
            name: _align(estimates[idx].T.astype("float32"), frames)
            for idx, name in enumerate(self.demucs_model.sources)
        }

    def _run_roformer(self, model_key: str, orig_wav: Path, out_dir: Path, single_stem: str | None) -> list[Path]:
        import torch
        from audio_separator.separator import Separator

        spec = _ensure_roformer_cached(model_key)
        out_dir.mkdir(parents=True, exist_ok=True)
        sep = Separator(
            model_file_dir=str(MODELS_DIR),
            output_dir=str(out_dir),
            output_format="WAV",
            output_single_stem=single_stem,
            sample_rate=44100,
            info_only=True,
            mdxc_params={
                "segment_size": 256,
                "override_model_segment_size": False,
                "batch_size": 1,
                "overlap": 2 if model_key == "bs_sw" else 4,
                "pitch_shift": 0,
            },
            use_autocast=(self.device == "cuda"),
        )
        sep.torch_device_cpu = torch.device("cpu")
        sep.torch_device = torch.device(self.device)
        sep.load_model(spec["ckpt"])
        outputs = sep.separate(str(orig_wav))
        del sep
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return [Path(x) if Path(x).is_absolute() else out_dir / x for x in outputs]

    @modal.method()
    def process(
        self,
        audio_bytes: bytes,
        filename: str,
        mode: str,
        model: str,
        semitones: int,
        keep_drums: bool,
        fmt: str,
    ) -> dict:
        from concurrent.futures import ThreadPoolExecutor
        import numpy as np
        import soundfile as sf

        if mode not in ("direct", "cancel", "band6"):
            raise ValueError("不支援的處理模式")
        if model not in ("htdemucs_6s", "bs1297", "karaoke", "bs_sw"):
            raise ValueError("不支援的模型")
        if fmt not in ("mp3", "wav"):
            fmt = "mp3"
        semitones = max(-12, min(12, int(semitones)))
        title = _safe_title(filename)

        # Enforce sensible mode <-> model pairing.
        if mode == "band6" and model not in ("bs_sw", "htdemucs_6s"):
            model = "bs_sw"
        if mode != "band6" and model == "bs_sw":
            model = "karaoke"

        with tempfile.TemporaryDirectory(prefix="aria_job_") as tmp:
            work = Path(tmp)
            ext = Path(filename or "audio.mp3").suffix.lower()
            if ext not in (".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".webm", ".mp4"):
                ext = ".mp3"
            inp = work / ("input" + ext)
            inp.write_bytes(audio_bytes)

            orig_wav = work / "original.wav"
            _run_cmd([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(inp), "-vn", "-t", str(MAX_DURATION_SECONDS + 2),
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_f32le", str(orig_wav),
            ])
            mix_np, sr = sf.read(orig_wav, dtype="float32", always_2d=True)
            frames = len(mix_np)
            duration = frames / sr
            if duration > MAX_DURATION_SECONDS:
                raise ValueError(f"雲端體驗版限 {MAX_DURATION_SECONDS // 60} 分鐘以內音訊")
            if duration < 0.5:
                raise ValueError("音訊過短，無法處理")

            t0 = time.perf_counter()
            stem_map: dict | None = None
            instrumental = None
            drums = None

            if mode == "band6":
                if model == "htdemucs_6s":
                    stem_map = self._run_htdemucs(mix_np, frames)
                else:
                    cands = self._run_roformer("bs_sw", orig_wav, work / "sw_out", None)
                    stem_map = {}
                    for key, _, _ in BAND_STEMS:
                        f = _match_stem(cands, key)
                        if f is None:
                            raise RuntimeError(f"BS-RoFormer-SW 未產生 {key} 音軌")
                        arr, _ = sf.read(f, dtype="float32", always_2d=True)
                        stem_map[key] = _align(arr, frames)
            else:
                if model == "htdemucs_6s":
                    dmap = self._run_htdemucs(mix_np, frames)
                    drums = dmap["drums"]
                    instrumental = mix_np - dmap["vocals"]
                else:
                    cands = self._run_roformer(model, orig_wav, work / "sep_out", "Instrumental")
                    inst_f = next(
                        (c for c in cands if c.is_file() and any(k in c.name.lower() for k in ("instrumental", "no_vocals", "(other)"))),
                        cands[0] if cands else None,
                    )
                    if inst_f is None:
                        raise RuntimeError("模型未產生伴奏軌")
                    arr, _ = sf.read(inst_f, dtype="float32", always_2d=True)
                    instrumental = _align(arr, frames)
                    if mode == "cancel" and semitones != 0:
                        # Extract clean drums from the instrumental using HTDemucs (fast, MIT) for phase cancellation.
                        dmap = self._run_htdemucs(instrumental, frames)
                        drums = dmap["drums"]

            sep_seconds = round(time.perf_counter() - t0, 2)

            def encode_file(arr, out_path: Path) -> bytes:
                if fmt == "wav":
                    sf.write(out_path, arr, sr, subtype="PCM_16")
                else:
                    raw = out_path.with_suffix(".tmp.wav")
                    sf.write(raw, arr, sr, subtype="FLOAT")
                    _run_cmd([
                        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(raw), "-c:a", "libmp3lame", "-b:a", "256k", str(out_path),
                    ])
                    raw.unlink(missing_ok=True)
                return out_path.read_bytes()

            codec_ext = "wav" if fmt == "wav" else "mp3"

            if mode == "band6":
                assert stem_map is not None
                to_shift = []
                shifted_map = {}
                for key, _, _ in BAND_STEMS:
                    src_p = work / f"{key}.wav"
                    sf.write(src_p, stem_map[key], sr, subtype="FLOAT")
                    target_st = 0 if (key == "drums" and keep_drums) else semitones
                    if target_st == 0:
                        shifted_map[key] = stem_map[key]
                    else:
                        to_shift.append((key, src_p, work / f"{key}_s.wav", target_st))
                t_shift0 = time.perf_counter()
                if to_shift:
                    def _run_shift(item):
                        k, sp, dp, st = item
                        _pitch_shift(sp, dp, st, frames)
                        arr, _ = sf.read(dp, dtype="float32", always_2d=True)
                        return k, arr
                    with ThreadPoolExecutor(max_workers=min(6, len(to_shift))) as pool:
                        for k, arr in pool.map(_run_shift, to_shift):
                            shifted_map[k] = arr
                shift_seconds = round(time.perf_counter() - t_shift0, 2)

                t_enc0 = time.perf_counter()
                peak = max(float(np.max(np.abs(sum(shifted_map.values())))), 1e-12)
                gain = min(1.0, 0.99 / peak)

                def _encode_stem(spec_item):
                    key, _, prefix = spec_item
                    target_st = 0 if (key == "drums" and keep_drums) else semitones
                    tag = f"{target_st:+d}st" if target_st else "原調"
                    fname = f"{prefix}_{tag}.{codec_ext}"
                    return fname, encode_file(shifted_map[key] * gain, work / fname)

                with ThreadPoolExecutor(max_workers=len(BAND_STEMS)) as pool:
                    encoded_items = list(pool.map(_encode_stem, BAND_STEMS))

                zip_buf = io.BytesIO()
                with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_STORED) as zf:
                    for fname, data in encoded_items:
                        zf.writestr(fname, data)
                enc_seconds = round(time.perf_counter() - t_enc0, 2)
                print(
                    f"ARIA_TIMING mode=band6 model={model} dur={duration:.1f}s "
                    f"sep={sep_seconds}s shift={shift_seconds}s encode={enc_seconds}s",
                    flush=True,
                )
                return {
                    "bytes": zip_buf.getvalue(),
                    "filename": f"{title}_樂團6軌.zip",
                    "media_type": "application/zip",
                    "sep_seconds": sep_seconds,
                    "duration": round(duration, 2),
                }

            inst_p = work / "inst.wav"
            sf.write(inst_p, instrumental, sr, subtype="FLOAT")
            if semitones == 0:
                out_arr = instrumental
            elif mode == "cancel" and drums is not None:
                non_drums = instrumental - drums
                nd_p = work / "non_drums.wav"
                nd_s_p = work / "non_drums_s.wav"
                sf.write(nd_p, non_drums, sr, subtype="FLOAT")
                _pitch_shift(nd_p, nd_s_p, semitones, frames)
                nd_shifted, _ = sf.read(nd_s_p, dtype="float32", always_2d=True)
                out_arr = drums + nd_shifted
            else:
                dir_p = work / "direct_s.wav"
                _pitch_shift(inst_p, dir_p, semitones, frames)
                out_arr, _ = sf.read(dir_p, dtype="float32", always_2d=True)

            peak = max(float(np.max(np.abs(out_arr))), 1e-12)
            out_arr = out_arr * min(1.0, 0.99 / peak)
            tag = f"{semitones:+d}st" if semitones else "原調"
            mode_tag = "相消保鼓" if (mode == "cancel" and semitones) else "伴奏"
            out_name = f"{title}_{mode_tag}_{tag}.{codec_ext}"
            out_bytes = encode_file(out_arr, work / out_name)
            return {
                "bytes": out_bytes,
                "filename": out_name,
                "media_type": "audio/wav" if fmt == "wav" else "audio/mpeg",
                "sep_seconds": sep_seconds,
                "duration": round(duration, 2),
            }


@app.function(cpu=1.0, memory=2048, scaledown_window=30, timeout=420)
@modal.asgi_app()
def web_api():
    from urllib.parse import quote
    from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, Response

    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    allow_origins = [
        o.strip() for o in os.environ.get("ARIA_ALLOW_ORIGINS", "*").split(",") if o.strip()
    ]
    api.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Aria-Sep-Seconds", "X-Aria-Duration"],
    )

    def _verify_passcode(request: Request) -> None:
        passcode = os.environ.get("ARIA_ACCESS_CODE", "").strip()
        if passcode and request.headers.get("x-aria-passcode", "") != passcode:
            raise HTTPException(401, "通行碼不正確")

    def _build_audio_response(res: dict) -> Response:
        encoded_name = quote(res["filename"])
        return Response(
            content=res["bytes"],
            media_type=res["media_type"],
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
                "X-Aria-Sep-Seconds": str(res["sep_seconds"]),
                "X-Aria-Duration": str(res["duration"]),
            },
        )

    async def _validate_upload(request: Request, file: UploadFile) -> bytes:
        _verify_passcode(request)
        client_ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (
            request.client.host if request.client else "unknown"
        )
        try:
            _check_rate_limit(client_ip)
        except RuntimeError as exc:
            raise HTTPException(429, str(exc))

        raw = await file.read()
        if not raw:
            raise HTTPException(400, "檔案是空的")
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"檔案上限為 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        return raw

    @api.get("/api/health")
    def health():
        return {
            "ok": True,
            "service": APP_NAME,
            "model": "RoFormer + HTDemucs_6s",
            "models": ["karaoke", "bs1297", "bs_sw", "htdemucs_6s"],
            "max_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
            "max_seconds": MAX_DURATION_SECONDS,
            "daily_limit": DAILY_LIMIT_PER_IP,
            "async_jobs": True,
        }

    @api.post("/api/jobs")
    async def create_job(
        request: Request,
        file: UploadFile = File(...),
        mode: str = Form("cancel"),
        model: str = Form("karaoke"),
        semitones: int = Form(0),
        keep_drums: bool = Form(True),
        format: str = Form("mp3"),
    ):
        raw = await _validate_upload(request, file)
        call = await AriaCloudEngine().process.spawn.aio(
            audio_bytes=raw,
            filename=file.filename or "audio.mp3",
            mode=mode,
            model=model,
            semitones=semitones,
            keep_drums=keep_drums,
            fmt=format,
        )
        return JSONResponse({"job_id": call.object_id, "state": "queued"}, status_code=202)

    @api.get("/api/jobs/{job_id}")
    async def get_job(job_id: str, request: Request):
        _verify_passcode(request)
        if not re.fullmatch(r"fc-[A-Za-z0-9]+", job_id):
            raise HTTPException(400, "無效的任務編號")
        try:
            call = modal.FunctionCall.from_id(job_id)
            res = await call.get.aio(timeout=0)
        except TimeoutError:
            return JSONResponse({"job_id": job_id, "state": "running"}, status_code=202)
        except modal.exception.NotFoundError:
            raise HTTPException(404, "找不到此任務或已過期")
        except modal.exception.OutputExpiredError:
            raise HTTPException(410, "任務結果已過期，請重新上傳")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except Exception as exc:
            raise HTTPException(500, f"雲端處理失敗：{str(exc)[:240]}")
        return _build_audio_response(res)

    @api.delete("/api/jobs/{job_id}")
    async def cancel_job(job_id: str, request: Request):
        _verify_passcode(request)
        if not re.fullmatch(r"fc-[A-Za-z0-9]+", job_id):
            raise HTTPException(400, "無效的任務編號")
        try:
            call = modal.FunctionCall.from_id(job_id)
            await call.cancel.aio()
        except Exception:
            pass
        return {"ok": True, "job_id": job_id}

    @api.post("/api/separate")
    async def separate(
        request: Request,
        file: UploadFile = File(...),
        mode: str = Form("cancel"),
        model: str = Form("karaoke"),
        semitones: int = Form(0),
        keep_drums: bool = Form(True),
        format: str = Form("mp3"),
    ):
        raw = await _validate_upload(request, file)
        try:
            res = await AriaCloudEngine().process.remote.aio(
                audio_bytes=raw,
                filename=file.filename or "audio.mp3",
                mode=mode,
                model=model,
                semitones=semitones,
                keep_drums=keep_drums,
                fmt=format,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except Exception as exc:
            raise HTTPException(500, f"雲端處理失敗：{str(exc)[:240]}")
        return _build_audio_response(res)

    return api
