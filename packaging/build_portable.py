"""Run with the project's .venv Python. Build clean, folder-based Windows x64 ZIP."""
import hashlib, json, os, shutil, subprocess, sys, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GPU = '--gpu' in sys.argv
OUT = ROOT / 'release'
DEST = OUT / ('Aria Studio GPU Portable' if GPU else 'Aria Studio Portable')
OUT.mkdir(exist_ok=True)
if DEST.exists():
    assert DEST.resolve().parent == OUT.resolve() and DEST.name in ('Aria Studio Portable','Aria Studio GPU Portable')
    if any((DEST/'data').glob('*')) or (DEST/'runtime-cache/instance.json').exists():
        raise RuntimeError('Staging folder contains work or a service record; preserve it before rebuilding.')
    shutil.rmtree(DEST)
DEST.mkdir()

def copytree(src, dst):
    shutil.copytree(src, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo', '.git'))

for name in ('app.py', 'worker.py', 'hardware.py', 'instrument_pitch.py', 'scnet_engine.py'):
    shutil.copy2(ROOT/name, DEST/name)
shutil.copy2(ROOT/('requirements-gpu-lock.txt' if GPU else 'requirements-lock.txt'),DEST/'requirements-lock.txt')
for name in ('models', 'web', 'vendor_scnet'):
    copytree(ROOT/name, DEST/name)
copytree(ROOT/'packaging', DEST/'source/packaging')
shutil.copy2(ROOT/'packaging/launcher.py', DEST/'launcher.py')
shutil.copy2(ROOT/'packaging/portable-readme.txt', DEST/'使用說明.txt')
for name in ('README.md','CHANGELOG.md'):
    shutil.copy2(ROOT/name,DEST/name)
for name in ('MODEL-SELECTION.md','VERIFICATION.md'):
    shutil.copy2(ROOT/'docs'/name,DEST/name)
if GPU:
    readme=DEST/'使用說明.txt'
    readme.write_text(readme.read_text('utf-8').replace('Aria Studio 1.0','Aria Studio 1.2').replace('本版使用 CPU','本版自動選擇 GPU／CPU'),'utf-8')
    with (DEST/'使用說明.txt').open('a',encoding='utf-8') as f:
        f.write('\nGPU 版 1.2：自動使用相容 NVIDIA 顯卡；已附 CUDA 12.8 / cuDNN 執行元件，不需另裝 CUDA Toolkit。\n需要相容的 NVIDIA 顯示卡驅動程式。若 GPU 不可用會使用 CPU；本次實際運算方式顯示於製作結果。\n本版使用相同模型、FP32、分離參數與 Rubber Band R3，可選 SCNet XL IHF 分軌轉調，鼓不轉調，其他各自 R3 轉調後混回。\n首次使用模型的 GPU 初始化可能較久；請保留 runtime-cache 以重用快取。\n下載與 Rubber Band 轉調仍由原流程處理；GPU 主要加速伴奏分離。\n')
(DEST/'data').mkdir()
(DEST/'runtime-cache').mkdir()
runtime = DEST/'runtime'
runtime.mkdir()
base = Path(sys.base_prefix)
for name in ('python.exe', 'pythonw.exe', 'python3.dll', 'python312.dll', 'LICENSE.txt', 'vcruntime140.dll', 'vcruntime140_1.dll'):
    shutil.copy2(base/name, runtime/name)
copytree(base/'DLLs', runtime/'DLLs')
shutil.copytree(base/'Lib', runtime/'Lib', ignore=shutil.ignore_patterns('site-packages', '__pycache__', '*.pyc'))
copytree(Path(sys.prefix)/'Lib/site-packages', runtime/'Lib/site-packages')
# Local CRT DLLs make native packages independent of an installed VC runtime.
for pattern in ('msvcp140*.dll', 'vcruntime140*.dll', 'concrt140.dll'):
    for file in (Path(os.environ['SystemRoot'])/'System32').glob(pattern):
        shutil.copy2(file, runtime/file.name)
bin_dir = DEST/'bin'
bin_dir.mkdir()
for name in ('ffmpeg.exe', 'rubberband.exe', 'sndfile.dll'):
    shutil.copy2(ROOT/'bin'/name, bin_dir/name)
copytree(ROOT/'bin/rubberband4/rubberband-4.0.0-gpl-executable-windows', DEST/'licenses/RubberBand')
node = Path(os.environ.get('ARIA_BUILD_NODE', shutil.which('node') or ''))
if not node.is_file():
    raise RuntimeError('Build requires Node executable, optionally set ARIA_BUILD_NODE.')
shutil.copy2(node, bin_dir/'node.exe')
node_version = subprocess.check_output([str(node),'--version'], text=True).strip()
licenses = DEST/'licenses'
downloads = {
    'Node-LICENSE.txt':f'https://raw.githubusercontent.com/nodejs/node/{node_version}/LICENSE',
    'UVR-README.md':'https://raw.githubusercontent.com/Anjok07/ultimatevocalremovergui/master/README.md',
    'FFmpeg-COPYING.GPLv3':'https://raw.githubusercontent.com/FFmpeg/FFmpeg/b6d7c4c/COPYING.GPLv3',
}
cache = ROOT/'packaging/vendor-licenses'
cache.mkdir(exist_ok=True)
for name,url in downloads.items():
    target=cache/name
    if not target.exists():
        urllib.request.urlretrieve(url,target)
    shutil.copy2(target,licenses/name)
notice = '''# 第三方元件

此免安裝包附完整 Python 3.12 執行環境、Python 套件、Node、FFmpeg、Rubber Band 及兩個 UVR 模型。
Python 授權在 runtime/LICENSE.txt。Python 套件的原授權保留在各 .dist-info / licenses 目錄。
各元件授權各自適用；本工具的 app.py、worker.py、launcher.py 及啟動器原始碼隨包提供。

- Node: https://nodejs.org/ 。版本見 portable-manifest.json；授權在 licenses/Node-LICENSE.txt。
- audio-separator (MIT): https://github.com/nomadkaraoke/python-audio-separator
- UVR / 模型來源: https://github.com/Anjok07/ultimatevocalremovergui 、https://github.com/TRvlvr/model_repo 、https://github.com/TRvlvr/application_data 。模型保留原檔與名稱，感謝 UVR 與 Anjok07 等開發者；MIT 授權說明見 licenses/UVR-README.md 的 License / Credits 章節。
- Rubber Band 4.0.0 (GPL v2 or later): https://breakfastquay.com/rubberband/ 。授權及說明在 licenses/RubberBand；原始碼 https://breakfastquay.com/files/releases/rubberband-4.0.0.tar.bz2 。隨附 libsndfile 遵循 LGPL。
- FFmpeg git-2020-06-03-b6d7c4c (GPL v3 build): https://ffmpeg.org/ 。COPYING 在 licenses；建置配置見 ffmpeg-build.txt；該版本原始碼 https://github.com/FFmpeg/FFmpeg/tree/b6d7c4c 。
- yt-dlp / yt-dlp-ejs: https://github.com/yt-dlp/yt-dlp 、https://github.com/yt-dlp/ejs
- SCNet XL IHF (MIT): https://github.com/ZFTurbo/Music-Source-Separation-Training ; source and licenses in vendor_scnet. IHF checkpoint included.
- PyTorch: https://pytorch.org/ ; ONNX Runtime: https://onnxruntime.ai/
- Microsoft Visual C++ runtime DLL: Microsoft 元件，隨包提供供本應用程式使用。
- GPU 版 CUDA / cuDNN：由官方 PyTorch CUDA wheel 隨附，授權位於 runtime/Lib/site-packages/torch 的 LICENSE/NOTICE 與相關授權檔；https://developer.nvidia.com/cuda-toolkit 。

本發行包不含任何使用者音訊、下載歌曲、測試音訊或歷史工作。
'''
(DEST/'THIRD-PARTY-NOTICES.md').write_text(notice,'utf-8')
(licenses/'ffmpeg-build.txt').write_bytes(subprocess.check_output([str(bin_dir/'ffmpeg.exe'),'-version']))
csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
subprocess.run([str(csc),'/nologo','/target:winexe','/platform:x64','/reference:System.Windows.Forms.dll',
                '/out:'+str(DEST/'Aria Studio.exe'),str(ROOT/'packaging/Launcher.cs')],check=True)
shutil.copy2(DEST/'Aria Studio.exe',DEST/'Stop Aria Studio.exe')
manifest = {'version':'1.3.1-gpu' if GPU else '1.3.1-portable','python':sys.version.split()[0], 'node':node_version,
            'files':{str(p.relative_to(DEST)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(DEST.rglob('*')) if p.is_file()}}
(DEST/'portable-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf-8')
archive=OUT/('AriaStudio-1.3.1-Windows-x64-GPU-Portable.zip' if GPU else 'AriaStudio-1.3.1-Windows-x64-Portable.zip')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
    for p in sorted(DEST.rglob('*')):
        if p.is_file():z.write(p,p.relative_to(OUT))
result={'zip':str(archive),'bytes':archive.stat().st_size,
        'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
        'unpacked_bytes':sum(p.stat().st_size for p in DEST.rglob('*') if p.is_file())}
(OUT/('gpu-build-result.json' if GPU else 'build-result.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
