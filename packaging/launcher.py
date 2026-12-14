"""Portable launcher: bundled Python only, per-folder identity, no console window."""
import ctypes, json, os, socket, subprocess, sys, time, urllib.request, webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'runtime-cache'
STATE.mkdir(exist_ok=True)
RECORD = STATE / 'instance.json'
NO_WINDOW = subprocess.CREATE_NO_WINDOW

def info(port):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                f'http://127.0.0.1:{port}/api/config', timeout=1) as r:
            result = json.load(r)
        if Path(result.get('root', '')).resolve() == ROOT and result.get('name') == 'Aria Studio':
            return result
    except Exception:
        pass

def message(text):
    ctypes.windll.user32.MessageBoxW(None, text, 'Aria Studio', 0x40)

def main():
    # A named mutex prevents two simultaneous clicks from creating two servers.
    import hashlib
    key = hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:24]
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, 'Local\\AriaStudio-' + key)
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    if kernel.WaitForSingleObject(handle, 45000) not in (0, 128):
        raise RuntimeError('另一個啟動程序尚未完成，請稍後再試。')
    try:
        old = json.loads(RECORD.read_text('utf-8')) if RECORD.exists() else {}
        active = info(old.get('port', 0))
        if '--stop' in sys.argv:
            if active:
                subprocess.run([str(Path(os.environ['SystemRoot'])/'System32/taskkill.exe'),
                                '/PID', str(active['pid']), '/T', '/F'],
                               creationflags=NO_WINDOW, capture_output=True, check=True)
            RECORD.unlink(missing_ok=True)
            return
        if active:
            port = old['port']
        else:
            env = dict(os.environ)
            for k in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV'):
                env.pop(k, None)
            env.update(PATH=str(ROOT/'bin') + os.pathsep + str(Path(os.environ['SystemRoot'])/'System32'),
                       PYTHONUTF8='1', PYTHONIOENCODING='utf-8',
                       NUMBA_CACHE_DIR=str(STATE/'numba'), MPLCONFIGDIR=str(STATE/'matplotlib'),
                       XDG_CACHE_HOME=str(STATE), HF_HOME=str(STATE/'huggingface'),
                       TORCH_HOME=str(STATE/'torch'))
            env['CUDA_CACHE_PATH']=str(STATE/'cuda')
            env['TORCHINDUCTOR_CACHE_DIR']=str(STATE/'inductor')
            env.setdefault('USERNAME','aria-local')
            (STATE/'cuda').mkdir(exist_ok=True)
            for attempt in range(3):
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', 0))
                    port = sock.getsockname()[1]
                env['ARIA_PORT'] = str(port)
                with (STATE/'server.log').open('ab') as log:
                    process = subprocess.Popen([str(ROOT/'runtime/python.exe'), '-I', '-u', str(ROOT/'app.py')],
                                               cwd=ROOT, env=env, stdout=log, stderr=log, creationflags=NO_WINDOW)
                for _ in range(300):
                    active = info(port)
                    if active and active['pid'] == process.pid:
                        break
                    if process.poll() is not None:
                        break
                    time.sleep(.2)
                if active and active['pid'] == process.pid:
                    RECORD.write_text(json.dumps({'port':port, 'pid':process.pid}), 'utf-8')
                    break
                if process.poll() is None:
                    process.terminate()
                    process.wait(5)
            else:
                raise RuntimeError('無法啟動。請查看 runtime-cache\\server.log。')
        if '--no-browser' not in sys.argv:
            webbrowser.open(f'http://127.0.0.1:{port}/')
    finally:
        kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.ReleaseMutex(handle)
        kernel.CloseHandle(handle)

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        import traceback
        (STATE/'launcher-error.log').write_text(traceback.format_exc(), 'utf-8')
        message('啟動或停止失敗：\n' + str(exc))
        sys.exit(1)
