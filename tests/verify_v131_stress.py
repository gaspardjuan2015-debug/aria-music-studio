"""Aria Studio v1.3.1 API regression + 180s RTX 5060 Ti GPU stress test."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
PORT = 18799
BASE = f'http://127.0.0.1:{PORT}'


def api(method, path, body=None, token=None, headers=None, expect_status=None):
    hdrs = dict(headers or {})
    if token:
        hdrs['x-aria-token'] = token
    data = None
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode('utf-8')
        hdrs['Content-Type'] = 'application/json'
    elif isinstance(body, (bytes, bytearray)):
        data = bytes(body)
    req = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            status = resp.status
            ct = resp.headers.get('Content-Type', '')
    except urllib.error.HTTPError as e:
        raw = e.read()
        status = e.code
        ct = e.headers.get('Content-Type', '') if e.headers else ''
    if expect_status is not None:
        if isinstance(expect_status, tuple):
            assert status in expect_status, f'{method} {path}: got {status}, expected {expect_status}, body={raw[:300]}'
        else:
            assert status == expect_status, f'{method} {path}: got {status}, expected {expect_status}, body={raw[:300]}'
    parsed = json.loads(raw.decode('utf-8')) if 'application/json' in ct and raw else raw
    return status, parsed


def upload_bytes(filename, content, token, expect_status=200):
    boundary = '----AriaV131Boundary' + uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\n'.encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode('utf-8'),
        b'Content-Type: application/octet-stream\r\n\r\n',
        content,
        f'\r\n--{boundary}--\r\n'.encode(),
    ]
    body = b''.join(parts)
    return api(
        'POST',
        '/api/upload',
        body=body,
        token=token,
        headers={'Content-Type': f'multipart/form-data; boundary={boundary}'},
        expect_status=expect_status,
    )


def generate_test_wav(path: Path, duration_sec: float = 180.0, sr: int = 44100):
    """Generate a rich stereo musical synthetic track (drums + bass + chords + vocal-like lead)."""
    n = int(duration_sec * sr)
    t = np.linspace(0.0, duration_sec, n, endpoint=False, dtype=np.float32)

    # Kick drum every 0.5s (120 BPM)
    beat_phase = t % 0.5
    kick = np.sin(2 * np.pi * (55.0 + 95.0 * np.exp(-beat_phase * 28.0)) * beat_phase) * np.exp(-beat_phase * 14.0)

    # Bass line alternating roots every 2s
    bass_freqs = np.where((t % 4.0) < 2.0, 110.0, 146.83).astype(np.float32)
    bass = 0.22 * np.sin(2 * np.pi * bass_freqs * t)

    # Stereo pad / guitar chords
    left_chord = 0.14 * np.sin(2 * np.pi * 220.0 * t) + 0.12 * np.sin(2 * np.pi * 329.63 * t)
    right_chord = 0.14 * np.sin(2 * np.pi * 261.63 * t) + 0.12 * np.sin(2 * np.pi * 392.0 * t)

    # Center vocal-like vibrato melody (600-900 Hz)
    vib = 1.0 + 0.008 * np.sin(2 * np.pi * 5.5 * t)
    lead_freq = np.where((t % 3.0) < 1.5, 523.25, 659.25).astype(np.float32) * vib
    lead = 0.25 * np.sin(2 * np.pi * lead_freq * t) + 0.08 * np.sin(4 * np.pi * lead_freq * t)

    left = np.clip(0.32 * kick + bass + left_chord + lead, -0.9, 0.9).astype(np.float32)
    right = np.clip(0.32 * kick + bass + right_chord + lead, -0.9, 0.9).astype(np.float32)
    stereo = np.stack([left, right], axis=1)
    sf.write(path, stereo, sr, subtype='PCM_16')
    return path


def wait_job_with_stress_polling(jid, timeout_sec=360, poll_hz=8.0):
    """Poll /api/jobs/{jid} and /api/jobs aggressively from 2 threads to stress NTFS status.json locking."""
    stop = threading.Event()
    stats = {'polls': 0, 'list_polls': 0, 'http_500': 0, 'other_errors': [], 'max_progress': 0.0}

    def list_poller():
        while not stop.is_set():
            try:
                code, _ = api('GET', '/api/jobs')
                stats['list_polls'] += 1
                if code >= 500:
                    stats['http_500'] += 1
            except Exception as exc:
                stats['other_errors'].append(f'list:{exc}')
            time.sleep(0.25)

    t = threading.Thread(target=list_poller, daemon=True)
    t.start()
    started = time.perf_counter()
    last_state = None
    try:
        while time.perf_counter() - started < timeout_sec:
            code, data = api('GET', f'/api/jobs/{jid}')
            stats['polls'] += 1
            if code >= 500:
                stats['http_500'] += 1
            elif isinstance(data, dict):
                last_state = data
                p = data.get('progress')
                if isinstance(p, (int, float)) and p > stats['max_progress']:
                    stats['max_progress'] = float(p)
                if data.get('state') in ('complete', 'failed', 'cancelled'):
                    break
            time.sleep(1.0 / poll_hz)
    finally:
        stop.set()
        t.join(timeout=5)
    stats['wall_seconds'] = round(time.perf_counter() - started, 2)
    return last_state, stats


def main():
    created_dirs = []
    report = {'version': '1.3.1', 'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'), 'tests': {}}

    # Start isolated v1.3.1 test server on PORT 18799
    env = {**os.environ, 'ARIA_PORT': str(PORT), 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8'}
    server_proc = subprocess.Popen(
        [sys.executable, str(ROOT / 'app.py')],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

    try:
        # Wait for server ready
        cfg = None
        for _ in range(90):
            try:
                code, data = api('GET', '/api/config')
                if code == 200 and isinstance(data, dict):
                    cfg = data
                    break
            except Exception:
                pass
            time.sleep(0.5)
        assert cfg is not None, 'Server failed to start on port ' + str(PORT)
        token = cfg['token']
        print(f"[SERVER READY] version={cfg['version']} engine={cfg['engine']} hardware={cfg['hardware']}", flush=True)
        assert cfg['version'] == '1.3.1', f"Expected version 1.3.1, got {cfg['version']}"
        assert cfg['hardware']['mode'] == 'cuda', f"Expected CUDA GPU, got {cfg['hardware']}"
        report['hardware'] = cfg['hardware']
        report['tests']['config_version'] = {'passed': True, 'version': cfg['version']}

        # --- API Bug Fix Unit Checks ---
        data_root = ROOT / 'data'

        # 1. Empty upload -> 400 and NO orphan folder left behind
        before = set(p.name for p in data_root.iterdir())
        code, _ = upload_bytes('empty.wav', b'', token, expect_status=400)
        after = set(p.name for p in data_root.iterdir())
        assert before == after, f'Orphan folder leaked on empty upload: {after - before}'
        report['tests']['upload_empty_cleanup'] = {'passed': True, 'status': code}
        print('[PASS] upload_empty_cleanup', flush=True)

        # 2. Corrupt job.json in data/ must not break GET /api/jobs
        corrupt_id = uuid.uuid4().hex
        corrupt_dir = data_root / corrupt_id
        corrupt_dir.mkdir()
        created_dirs.append(corrupt_dir)
        (corrupt_dir / 'job.json').write_text('{corrupt json', 'utf-8')
        code, listing = api('GET', '/api/jobs', expect_status=200)
        assert isinstance(listing, list), 'GET /api/jobs did not return list'
        assert all(item['id'] != corrupt_id for item in listing)
        # Single job endpoint returns clean 500 JSON instead of unhandled crash
        code_single, _ = api('GET', f'/api/jobs/{corrupt_id}', expect_status=500)
        report['tests']['corrupt_job_isolation'] = {'passed': True, 'list_status': code, 'single_status': code_single}
        print('[PASS] corrupt_job_isolation', flush=True)

        # 3. Direct upload of 180s stereo test WAV (also check GET /api/jobs/{source_id} -> 404)
        with tempfile.TemporaryDirectory() as tmp:
            wav_180 = generate_test_wav(Path(tmp) / 'stress_180s.wav', duration_sec=180.0)
            wav_12 = generate_test_wav(Path(tmp) / 'short_12s.wav', duration_sec=12.0)
            _, up_180 = upload_bytes('stress_180s.wav', wav_180.read_bytes(), token, expect_status=200)
            _, up_12 = upload_bytes('short_12s.wav', wav_12.read_bytes(), token, expect_status=200)
        src_180 = up_180['source_id']
        src_12 = up_12['source_id']
        created_dirs.extend([data_root / src_180, data_root / src_12])

        code_src_as_job, _ = api('GET', f'/api/jobs/{src_180}', expect_status=404)
        report['tests']['source_id_as_job_404'] = {'passed': True, 'status': code_src_as_job}
        print('[PASS] source_id_as_job_404', flush=True)

        # --- Stress Test 1A: Inst HQ 3 · 180s stereo · +2st · WAV + 8Hz concurrent polling ---
        print('[RUN] Test 1A: Inst HQ 3 180s +2st WAV with 8Hz concurrent polling...', flush=True)
        _, j1 = api('POST', '/api/jobs', {
            'source_id': src_180, 'semitones': 2, 'format': 'wav',
            'model': 'UVR-MDX-NET-Inst_HQ_3.onnx', 'action': 'accompaniment',
            'compute': 'auto', 'pitch_mode': 'direct'
        }, token=token, expect_status=200)
        jid1 = j1['id']
        created_dirs.append(data_root / jid1)
        st1, poll1 = wait_job_with_stress_polling(jid1, timeout_sec=300, poll_hz=8.0)
        assert st1 and st1['state'] == 'complete', f'Test 1A failed: {st1}'
        assert st1['compute'] == 'cuda', f"Test 1A fell back to CPU! fallback={st1.get('fallback_reason')}"
        assert not st1.get('fallback_reason'), f"Unexpected fallback_reason: {st1.get('fallback_reason')}"
        assert st1.get('mdx_step_matched') is True
        assert poll1['http_500'] == 0, f"HTTP 500 during polling: {poll1}"
        assert (data_root / jid1 / st1['export']).is_file()
        report['tests']['inst_hq3_180s_plus2_wav'] = {
            'passed': True, 'compute': st1['compute'], 'engine': st1['engine'],
            'separation_seconds': st1['separation_seconds'], 'wall_seconds': poll1['wall_seconds'],
            'duration': round(st1['duration'], 2), 'polls': poll1['polls'], 'list_polls': poll1['list_polls'],
            'http_500': poll1['http_500'], 'export': st1['export']
        }
        print(f"[PASS] Test 1A: sep={st1['separation_seconds']}s wall={poll1['wall_seconds']}s polls={poll1['polls']} http500={poll1['http_500']}", flush=True)

        # --- Stress Test 1B: Inst HQ 3 · 180s stereo · -2st · MP3 ---
        print('[RUN] Test 1B: Inst HQ 3 180s -2st MP3...', flush=True)
        _, j1b = api('POST', '/api/jobs', {
            'source_id': src_180, 'semitones': -2, 'format': 'mp3',
            'model': 'UVR-MDX-NET-Inst_HQ_3.onnx', 'action': 'accompaniment',
            'compute': 'auto', 'pitch_mode': 'direct'
        }, token=token, expect_status=200)
        jid1b = j1b['id']
        created_dirs.append(data_root / jid1b)
        st1b, poll1b = wait_job_with_stress_polling(jid1b, timeout_sec=300, poll_hz=6.0)
        assert st1b and st1b['state'] == 'complete' and st1b['compute'] == 'cuda' and not st1b.get('fallback_reason'), f'Test 1B failed: {st1b}'
        assert poll1b['http_500'] == 0 and st1b['export'].endswith('.mp3')
        report['tests']['inst_hq3_180s_minus2_mp3'] = {
            'passed': True, 'compute': st1b['compute'], 'separation_seconds': st1b['separation_seconds'],
            'wall_seconds': poll1b['wall_seconds'], 'polls': poll1b['polls'], 'export': st1b['export']
        }
        print(f"[PASS] Test 1B: sep={st1b['separation_seconds']}s wall={poll1b['wall_seconds']}s", flush=True)

        # --- Stress Test 2: Inst HQ 3 + SCNet XL IHF (stems) · 180s stereo · -2st · FLAC + 4-stem ZIP ---
        print('[RUN] Test 2: Inst HQ 3 + SCNet XL IHF 180s -2st FLAC + 4-stem ZIP...', flush=True)
        _, j2 = api('POST', '/api/jobs', {
            'source_id': src_180, 'semitones': -2, 'format': 'flac',
            'model': 'UVR-MDX-NET-Inst_HQ_3.onnx', 'action': 'accompaniment',
            'compute': 'auto', 'pitch_mode': 'stems'
        }, token=token, expect_status=200)
        jid2 = j2['id']
        created_dirs.append(data_root / jid2)
        st2, poll2 = wait_job_with_stress_polling(jid2, timeout_sec=420, poll_hz=6.0)
        assert st2 and st2['state'] == 'complete', f'Test 2 failed: {st2}'
        assert st2['compute'] == 'cuda' and not st2.get('fallback_reason'), f'MDX fell back: {st2}'
        assert st2.get('instrument_compute') == 'cuda' and not st2.get('instrument_fallback_reason'), f'SCNet fell back: {st2}'
        assert st2.get('ab_available') is True and st2.get('drums_pitch_applied') is False
        assert st2.get('stems_zip_available') is True and len(st2.get('stem_tracks', [])) == 4
        assert poll2['http_500'] == 0
        # Download & inspect 4-stem ZIP via HTTP
        _, zip_bytes = api('GET', f'/api/jobs/{jid2}/stems/all', expect_status=200)
        with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
            names = sorted(zf.namelist())
            assert len(names) == 4, f'Expected 4 stems in ZIP, got {names}'
        report['tests']['inst_hq3_scnet_180s_minus2_flac_zip'] = {
            'passed': True, 'mdx_compute': st2['compute'], 'mdx_seconds': st2['separation_seconds'],
            'scnet_compute': st2['instrument_compute'], 'scnet_seconds': st2['instrument_seconds'],
            'scnet_peak_vram_mb': st2['instrument_peak_vram_mb'], 'wall_seconds': poll2['wall_seconds'],
            'polls': poll2['polls'], 'http_500': poll2['http_500'], 'zip_entries': names, 'export': st2['export']
        }
        print(f"[PASS] Test 2: mdx={st2['separation_seconds']}s scnet={st2['instrument_seconds']}s vram={st2['instrument_peak_vram_mb']}MB zip={len(names)} files", flush=True)

        # --- Stress Test 3: KARA 2 · 180s stereo · -2st · WAV with 10Hz concurrent polling ---
        print('[RUN] Test 3: KARA 2 180s -2st WAV with 10Hz concurrent polling...', flush=True)
        _, j3 = api('POST', '/api/jobs', {
            'source_id': src_180, 'semitones': -2, 'format': 'wav',
            'model': 'UVR_MDXNET_KARA_2.onnx', 'action': 'accompaniment',
            'compute': 'auto', 'pitch_mode': 'direct'
        }, token=token, expect_status=200)
        jid3 = j3['id']
        created_dirs.append(data_root / jid3)
        st3, poll3 = wait_job_with_stress_polling(jid3, timeout_sec=300, poll_hz=10.0)
        assert st3 and st3['state'] == 'complete', f'Test 3 failed: {st3}'
        assert st3['compute'] == 'cuda' and not st3.get('fallback_reason'), f"KARA 2 fell back! {st3.get('fallback_reason')}"
        assert poll3['http_500'] == 0
        report['tests']['kara2_180s_minus2_wav'] = {
            'passed': True, 'compute': st3['compute'], 'engine': st3['engine'],
            'separation_seconds': st3['separation_seconds'], 'wall_seconds': poll3['wall_seconds'],
            'polls': poll3['polls'], 'list_polls': poll3['list_polls'], 'http_500': poll3['http_500']
        }
        print(f"[PASS] Test 3 (KARA 2): sep={st3['separation_seconds']}s wall={poll3['wall_seconds']}s polls={poll3['polls']} http500={poll3['http_500']}", flush=True)

        # --- Test 4: Cancel + Retry cleanup test ---
        print('[RUN] Test 4: Cancel + Retry temp dir cleanup...', flush=True)
        _, j4 = api('POST', '/api/jobs', {
            'source_id': src_12, 'semitones': 1, 'format': 'wav',
            'model': 'UVR_MDXNET_KARA_2.onnx', 'action': 'accompaniment',
            'compute': 'auto', 'pitch_mode': 'direct'
        }, token=token, expect_status=200)
        jid4 = j4['id']
        job4_dir = data_root / jid4
        created_dirs.append(job4_dir)
        time.sleep(1.0)
        api('POST', f'/api/jobs/{jid4}/cancel', token=token, expect_status=200)
        _, st4_cancelled = api('GET', f'/api/jobs/{jid4}', expect_status=200)
        assert st4_cancelled['state'] == 'cancelled', f'Expected cancelled, got {st4_cancelled}'

        # Plant stale files in stems/ and instruments/ to verify retry() purges them
        (job4_dir / 'stems').mkdir(exist_ok=True)
        (job4_dir / 'instruments').mkdir(exist_ok=True)
        stale_stem = job4_dir / 'stems' / 'stale_marker.txt'
        stale_inst = job4_dir / 'instruments' / 'stale_marker.txt'
        stale_stem.write_text('old', 'utf-8')
        stale_inst.write_text('old', 'utf-8')

        api('POST', f'/api/jobs/{jid4}/retry', token=token, expect_status=200)
        st4, poll4 = wait_job_with_stress_polling(jid4, timeout_sec=180, poll_hz=5.0)
        assert st4 and st4['state'] == 'complete' and st4['compute'] == 'cuda' and not st4.get('fallback_reason'), f'Retry failed: {st4}'
        assert not stale_stem.exists(), 'retry() did not purge stale stems/'
        assert not stale_inst.exists(), 'retry() did not purge stale instruments/'
        report['tests']['cancel_and_retry_cleanup'] = {
            'passed': True, 'compute': st4['compute'], 'separation_seconds': st4['separation_seconds'],
            'stale_purged': True
        }
        print(f"[PASS] Test 4 (Cancel+Retry): sep={st4['separation_seconds']}s stale_purged=True", flush=True)

        report['all_passed'] = True
        out_path = ROOT / 'tests' / 'v131-stress-verification.json'
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf-8')
        print('\nALL V1.3.1 TESTS PASSED! Saved report to:', out_path, flush=True)
    finally:
        server_proc.terminate()
        try:
            server_proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server_proc.kill()
        for d in created_dirs:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    main()
