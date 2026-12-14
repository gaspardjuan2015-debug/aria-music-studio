"""Automated acceptance tests for Aria Studio v1.3.2 PM specs:
1. WYSIWYG export behavior across original / instrumental / preview / A / B tracks
2. Non-NVIDIA (AMD/Intel/CPU-only) hardware fallback messaging
3. Missing model guidance pointing to GitHub repository
4. Disk space pre-check (HTTP 507) before upload, job creation, and retry
5. Syntax verification of web/app.js and Python modules
"""
from collections import namedtuple
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as aria_app
import hardware

DiskUsage = namedtuple('DiskUsage', ['total', 'used', 'free'])


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class V132AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        aria_app.PORT = cls.port
        cls.base = f'http://127.0.0.1:{cls.port}'
        cls.server = uvicorn.Server(
            uvicorn.Config(aria_app.app, host='127.0.0.1', port=cls.port, log_level='error')
        )
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        cls.session = requests.Session()
        cls.session.trust_env = False
        cls.session.headers['X-Aria-Token'] = aria_app.TOKEN
        for _ in range(50):
            try:
                if cls.session.get(cls.base + '/api/config', timeout=1).status_code == 200:
                    return
            except requests.RequestException:
                time.sleep(0.1)
        raise RuntimeError('Test server failed to start')

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=5)
        cls.session.close()

    def test_config_exposes_v132_metadata(self):
        r = self.session.get(self.base + '/api/config', timeout=5)
        self.assertEqual(r.status_code, 200)
        cfg = r.json()
        self.assertEqual(cfg['version'], '1.3.2')
        self.assertIn('github.com/gaspardjuan2015-debug/aria-music-studio', cfg['repo_url'])
        self.assertIsInstance(cfg['disk_free_mb'], int)
        self.assertEqual(cfg['min_disk_mb']['original'], 300)
        self.assertEqual(cfg['min_disk_mb']['direct'], 1024)
        self.assertEqual(cfg['min_disk_mb']['stems'], 2048)

    def test_non_nvidia_hardware_message_mentions_amd_intel(self):
        with patch('torch.cuda.is_available', return_value=False):
            info = hardware.probe(quick=True)
        self.assertEqual(info['mode'], 'cpu')
        self.assertIn('AMD', info['reason'])
        self.assertIn('Intel', info['reason'])
        self.assertIn('CPU', info['reason'])

    def test_missing_mdx_model_guides_to_github(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            (fake_root / 'models').mkdir()
            with patch.object(aria_app, 'ROOT', fake_root):
                r = self.session.post(
                    self.base + '/api/jobs',
                    json={'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'action': 'accompaniment'},
                    timeout=5,
                )
        self.assertEqual(r.status_code, 400)
        detail = r.json()['detail']
        self.assertIn('找不到模型檔案', detail)
        self.assertIn('GitHub', detail)
        self.assertIn('aria-music-studio', detail)

    def test_missing_scnet_model_guides_to_github(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            (fake_root / 'models').mkdir()
            (fake_root / 'models' / aria_app.MODEL).write_bytes(b'stub')
            with patch.object(aria_app, 'ROOT', fake_root), patch.object(aria_app, 'instruments_ready', return_value=False):
                r = self.session.post(
                    self.base + '/api/jobs',
                    json={
                        'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                        'action': 'accompaniment',
                        'pitch_mode': 'stems',
                    },
                    timeout=5,
                )
        self.assertEqual(r.status_code, 400)
        detail = r.json()['detail']
        self.assertIn('找不到樂器分軌模型', detail)
        self.assertIn('GitHub', detail)

    def test_disk_space_precheck_blocks_upload_and_jobs(self):
        low_disk = DiskUsage(total=10 * 1024**3, used=9.9 * 1024**3, free=100 * 1024**2)
        with patch('shutil.disk_usage', return_value=low_disk):
            r_up = self.session.post(
                self.base + '/api/upload',
                files={'file': ('demo.wav', b'RIFF....WAVE')},
                timeout=5,
            )
            self.assertEqual(r_up.status_code, 507)
            self.assertIn('硬碟剩餘空間不足', r_up.json()['detail'])

            r_orig = self.session.post(
                self.base + '/api/jobs',
                json={'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'action': 'original'},
                timeout=5,
            )
            self.assertEqual(r_orig.status_code, 507)
            self.assertIn('300 MB', r_orig.json()['detail'])

            r_acc = self.session.post(
                self.base + '/api/jobs',
                json={'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'action': 'accompaniment'},
                timeout=5,
            )
            self.assertEqual(r_acc.status_code, 507)
            self.assertIn('1024 MB', r_acc.json()['detail'])

            r_stems = self.session.post(
                self.base + '/api/jobs',
                json={
                    'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                    'action': 'accompaniment',
                    'pitch_mode': 'stems',
                },
                timeout=5,
            )
            self.assertEqual(r_stems.status_code, 507)
            self.assertIn('2048 MB', r_stems.json()['detail'])

    def test_wysiwyg_audio_downloads_return_distinct_files_and_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_data = Path(tmp)
            jid = 'a' * 32
            jdir = fake_data / jid
            jdir.mkdir()
            (jdir / 'job.json').write_text(
                json.dumps({'title': 'TestSong', 'action': 'accompaniment', 'semitones': -2, 'format': 'mp3', 'pitch_mode': 'stems'}),
                'utf-8',
            )
            (jdir / 'original.wav').write_bytes(b'ORIG_DATA')
            (jdir / 'instrumental.wav').write_bytes(b'INST_RAW')
            (jdir / 'TestSong_原調伴奏.mp3').write_bytes(b'INST_MP3')
            (jdir / 'TestSong_伴奏_-2st.mp3').write_bytes(b'SHIFT_MP3')
            (jdir / 'TestSong_A_整首_-2st.mp3').write_bytes(b'DIRECT_MP3')
            (jdir / 'TestSong_B_分軌_-2st.mp3').write_bytes(b'REMIX_MP3')
            (jdir / 'status.json').write_text(
                json.dumps({
                    'state': 'complete',
                    'title': 'TestSong',
                    'export': 'TestSong_伴奏_-2st.mp3',
                    'export_instrumental': 'TestSong_原調伴奏.mp3',
                    'export_direct': 'TestSong_A_整首_-2st.mp3',
                    'export_remixed': 'TestSong_B_分軌_-2st.mp3',
                }, ensure_ascii=False),
                'utf-8',
            )
            with patch.object(aria_app, 'DATA', fake_data):
                r_orig = self.session.get(f'{self.base}/api/jobs/{jid}/audio/original?download=true', timeout=5)
                self.assertEqual(r_orig.status_code, 200)
                self.assertEqual(r_orig.content, b'ORIG_DATA')
                self.assertIn('TestSong', r_orig.headers.get('content-disposition', ''))

                r_inst = self.session.get(f'{self.base}/api/jobs/{jid}/audio/instrumental?download=true', timeout=5)
                self.assertEqual(r_inst.status_code, 200)
                self.assertEqual(r_inst.content, b'INST_MP3')

                r_exp = self.session.get(f'{self.base}/api/jobs/{jid}/audio/export?download=true', timeout=5)
                self.assertEqual(r_exp.status_code, 200)
                self.assertEqual(r_exp.content, b'SHIFT_MP3')

                r_dir = self.session.get(f'{self.base}/api/jobs/{jid}/audio/export_direct?download=true', timeout=5)
                self.assertEqual(r_dir.status_code, 200)
                self.assertEqual(r_dir.content, b'DIRECT_MP3')

                r_rem = self.session.get(f'{self.base}/api/jobs/{jid}/audio/export_remixed?download=true', timeout=5)
                self.assertEqual(r_rem.status_code, 200)
                self.assertEqual(r_rem.content, b'REMIX_MP3')

    def test_js_syntax_and_python_compile(self):
        p_js = subprocess.run(['node', '--check', str(ROOT / 'web' / 'app.js')], capture_output=True, text=True)
        self.assertEqual(p_js.returncode, 0, p_js.stderr)
        for py_file in ('app.py', 'worker.py', 'hardware.py'):
            p_py = subprocess.run([sys.executable, '-m', 'py_compile', str(ROOT / py_file)], capture_output=True, text=True)
            self.assertEqual(p_py.returncode, 0, p_py.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
