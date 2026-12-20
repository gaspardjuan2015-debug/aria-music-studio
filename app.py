"""Aria Studio: loopback-only orchestration, with one cancellable audio worker."""
import json, os, re, secrets, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
sys.path.insert(0, str(Path(__file__).resolve().parent))
from instrument_pitch import ready as instruments_ready, MODEL_ID, MODEL_LABEL, STEM_EXPORTS
import model_hub

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True)
TOKEN = secrets.token_urlsafe(32)
PORT = int(os.environ.get('ARIA_PORT', '18749'))
REPO_URL = 'https://github.com/gaspardjuan2015-debug/aria-music-studio'
MIN_DISK_UPLOAD_MB = 512
MIN_DISK_ORIGINAL_MB = 300
MIN_DISK_DIRECT_MB = 1024
MIN_DISK_STEMS_MB = 2048
HARDWARE = {'mode':'cpu','label':'CPU','reason':'未偵測到受支援的 NVIDIA CUDA 獨立顯卡（AMD／Intel 顯卡目前不支援 GPU 加速），將自動改用 CPU 進行分離。'}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
lock = threading.RLock()
processes = {}
MODEL = 'UVR-MDX-NET-Inst_HQ_3.onnx'
MODELS = {
    MODEL: {'label':'Inst HQ 3 · 一般伴奏','description':'目前預設的伴奏模型，適合作為第一個比較版本。'},
    'UVR_MDXNET_KARA_2.onnx': {'label':'KARA 2 · 卡拉 OK','description':'UVR 的卡拉 OK 模型，可比較另一種分離結果。'},
}

@app.middleware('http')
async def protect(request: Request, call_next):
    if request.headers.get('host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}'):
        return JSONResponse({'detail': '僅允許本機連線'}, status_code=403)
    if request.method not in ('GET', 'HEAD'):
        if request.headers.get('x-aria-token') != TOKEN:
            return JSONResponse({'detail': '連線已更新，請重新整理頁面'}, status_code=403)
        origin = request.headers.get('origin')
        if origin and origin not in (f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}'):
            return JSONResponse({'detail': '來源不允許'}, status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'"
    return response

def folder(jid):
    if len(jid) != 32 or any(c not in '0123456789abcdef' for c in jid):
        raise HTTPException(404, '找不到工作')
    path = DATA / jid
    if not path.is_dir(): raise HTTPException(404, '找不到工作')
    return path

def read_status(path):
    status_file = path / 'status.json'
    for attempt in range(8):
        try:
            return json.loads(status_file.read_text('utf-8'))
        except FileNotFoundError:
            if attempt < 2:
                time.sleep(0.015)
                continue
            return {'state': 'starting', 'stage': '準備工作', 'progress': None}
        except (PermissionError, OSError, json.JSONDecodeError):
            if attempt < 7:
                time.sleep(min(0.02 * (attempt + 1), 0.15))
                continue
            return {'state': 'running', 'stage': '更新進度中', 'progress': None}

def write_status(path, value):
    payload = json.dumps(value, ensure_ascii=False)
    target = path / 'status.json'
    temp = path / f'server-status.{os.getpid()}.{threading.get_ident()}.tmp'
    written = False
    last_exc = None
    for attempt in range(15):
        try:
            if not written or not temp.exists():
                temp.write_text(payload, 'utf-8')
                written = True
            temp.replace(target)
            return
        except (PermissionError, OSError) as exc:
            last_exc = exc
            time.sleep(min(0.02 * (2 ** min(attempt, 4)), 0.25))
    try:
        temp.unlink(missing_ok=True)
    except OSError:
        pass
    if last_exc is not None:
        raise last_exc

def read_job_spec(path):
    job_file = path / 'job.json'
    if not job_file.is_file():
        raise HTTPException(404, '找不到工作')
    try:
        data = json.loads(job_file.read_text('utf-8'))
    except (OSError, ValueError):
        raise HTTPException(500, '工作設定檔已損毀')
    if not isinstance(data, dict):
        raise HTTPException(500, '工作設定檔格式錯誤')
    return data

def has_active_job():
    return any(p.poll() is None and read_status(DATA/jid)['state'] in ('running','starting') for jid,p in processes.items())

def launch(path):
    with lock:
        if has_active_job():
            raise HTTPException(409, '另一首歌曲正在處理，請先完成或取消')
        initial_spec=json.loads((path/'job.json').read_text('utf-8'))
        write_status(path, {'state':'running','stage':'準備原曲下載' if initial_spec.get('action')=='original' else '準備引擎','progress':None})
        log = (path / 'worker.log').open('ab')
        p = subprocess.Popen([sys.executable, '-u', str(ROOT/'worker.py'), str(path)], cwd=ROOT,
            env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8'},
            stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        log.close()
        processes[path.name] = p
        def watch():
            code = p.wait()
            with lock:
                current = read_status(path)
                if processes.get(path.name) is p and current['state'] in ('running', 'starting'):
                    current.update(state='failed', stage='處理意外停止', error=f'音訊引擎結束（代碼 {code}），請重試或查看工作記錄。')
                    write_status(path, current)
        threading.Thread(target=watch, daemon=True).start()

class Job(BaseModel):
    source_id: str | None = None
    url: str = ''
    semitones: int = Field(default=0, ge=-12, le=12)
    format: str = 'wav'
    model: str | None = MODEL
    action: str = 'accompaniment'
    compute: str = 'auto'
    pitch_mode: str = 'direct'
    keep_drums_pitch: bool = True

def disk_free_mb(path=DATA):
    return shutil.disk_usage(path).free / (1024 * 1024)

def required_disk_mb(action, pitch_mode):
    if action == 'original':
        return MIN_DISK_ORIGINAL_MB
    if action == 'band6':
        return MIN_DISK_STEMS_MB
    return MIN_DISK_STEMS_MB if pitch_mode == 'stems' else MIN_DISK_DIRECT_MB

def ensure_disk_space(min_mb, task_label):
    free_mb = disk_free_mb(DATA)
    if free_mb < min_mb:
        raise HTTPException(507, f'硬碟剩餘空間不足（目前僅剩 {int(free_mb)} MB，{task_label}至少需要 {min_mb} MB），請清理磁碟空間後再試。')

def clean_download_stem(title):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', Path(title or 'Aria').stem).strip(' .')[:75] or 'Aria'

class ModelDownloadRequest(BaseModel):
    id: str

class CustomDirRequest(BaseModel):
    path: str = ''

class OpenModelFolderRequest(BaseModel):
    target: str = 'models'

def _public_models():
    return [
        {k: v for k, v in item.items() if k != 'model_dir'}
        for item in model_hub.discover_models(ROOT, DATA)
    ]

@app.get('/api/config')
def config():
    models = _public_models()
    settings = model_hub.load_settings(DATA)
    default_entry = next((m for m in models if m['id'] == MODEL), None)
    return {'name':'Aria Studio','version':'1.3.2','repo_url':REPO_URL,'token':TOKEN,'pid':os.getpid(),'root':str(ROOT),'python':sys.executable,'engine':'UVR MDX-Net · '+HARDWARE['label'],'hardware':HARDWARE,
        'mdx_settings':{'segment_size':512,'overlap':'UVR Default'},
        'instrument_model':{'id':MODEL_ID,'label':MODEL_LABEL,'ready':instruments_ready(ROOT)},
        'band_model':{k:v for k,v in model_hub.band_6stem_status(ROOT,DATA).items() if k!='model_dir'},
        'model':MODEL,'model_ready':bool(default_entry and default_entry['ready']),
        'models':models,
        'recommended_models':model_hub.recommended_status(ROOT, DATA),
        'custom_models_dir':settings.get('custom_models_dir',''),
        'model_download':model_hub.DOWNLOADER.status(),
        'rubberband_ready':(ROOT/'bin/rubberband.exe').exists(),
        'disk_free_mb':int(disk_free_mb(DATA)),
        'min_disk_mb':{'upload':MIN_DISK_UPLOAD_MB,'original':MIN_DISK_ORIGINAL_MB,'direct':MIN_DISK_DIRECT_MB,'stems':MIN_DISK_STEMS_MB},
        'output_dir':str(DATA), 'max_mb':500}

@app.get('/api/models')
def list_models():
    settings = model_hub.load_settings(DATA)
    return {
        'models': _public_models(),
        'recommended': model_hub.recommended_status(ROOT, DATA),
        'custom_models_dir': settings.get('custom_models_dir', ''),
        'instrument_model': {'id': MODEL_ID, 'label': MODEL_LABEL, 'ready': instruments_ready(ROOT)},
        'band_model': {k: v for k, v in model_hub.band_6stem_status(ROOT, DATA).items() if k != 'model_dir'},
        'download': model_hub.DOWNLOADER.status(),
        'disk_free_mb': int(disk_free_mb(DATA)),
    }

@app.post('/api/models/download')
def download_model(req: ModelDownloadRequest):
    try:
        return model_hub.DOWNLOADER.start(ROOT, DATA, req.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except RuntimeError as exc:
        code = 507 if '硬碟剩餘空間不足' in str(exc) else 409
        raise HTTPException(code, str(exc))

@app.post('/api/models/download/cancel')
def cancel_model_download():
    return model_hub.DOWNLOADER.cancel()

@app.post('/api/models/custom-dir')
def set_custom_models_dir(req: CustomDirRequest):
    try:
        clean = model_hub.validate_custom_dir(req.path)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    saved = model_hub.save_settings(DATA, {'custom_models_dir': clean})
    return {
        'custom_models_dir': saved['custom_models_dir'],
        'models': _public_models(),
        'recommended': model_hub.recommended_status(ROOT, DATA),
    }

@app.post('/api/models/open-folder')
def open_model_folder(req: OpenModelFolderRequest):
    if req.target == 'custom':
        custom = model_hub.load_settings(DATA).get('custom_models_dir', '')
        if not custom or not Path(custom).is_dir():
            raise HTTPException(404, '尚未設定有效的自訂模型資料夾')
        os.startfile(custom)
        return {'ok': True}
    target = ROOT / 'models'
    target.mkdir(parents=True, exist_ok=True)
    os.startfile(str(target))
    return {'ok': True}

@app.post('/api/upload')
async def upload(file: UploadFile = File(...)):
    ensure_disk_space(MIN_DISK_UPLOAD_MB, '匯入音訊')
    ext = Path(file.filename or '').suffix.lower()
    if ext not in ('.wav','.mp3','.flac','.m4a','.aac','.ogg','.opus','.wma','.aif','.aiff','.mp4','.webm'):
        raise HTTPException(400, '請選擇 WAV、MP3、FLAC、M4A 或其他常見音訊檔')
    path = DATA / uuid.uuid4().hex
    path.mkdir()
    target = path / ('upload' + ext)
    total = 0
    try:
        with target.open('wb') as out:
            while chunk := await file.read(1024*1024):
                total += len(chunk)
                if total > 500*1024*1024:
                    raise HTTPException(413, '檔案上限為 500 MB')
                out.write(chunk)
        if total == 0:
            raise HTTPException(400, '檔案是空的')
        meta = {'title':Path(file.filename).name, 'input':'upload'+ext,'created':time.time()}
        (path/'source.json').write_text(json.dumps(meta,ensure_ascii=False),'utf-8')
    except BaseException:
        shutil.rmtree(path, ignore_errors=True)
        raise
    return {'source_id':path.name, 'title':meta['title'],'bytes':total}

@app.post('/api/jobs')
def create_job(job: Job):
    if job.pitch_mode not in ('direct','stems'): raise HTTPException(400,'未知轉調模式')
    if job.compute not in ('auto','cpu'): raise HTTPException(400,'未知運算模式')
    if job.action not in ('accompaniment','original','band6'): raise HTTPException(400,'未知工作類型')
    if job.action=='accompaniment':
        if job.pitch_mode=='stems' and not instruments_ready(ROOT): raise HTTPException(400,f'找不到樂器分軌模型（SCNet XL IHF），請先至 GitHub（{REPO_URL}）下載對應模型並放入 models/scnet_xl_ihf/，或關閉實驗開關')
        if job.format not in ('wav','flac','mp3'): raise HTTPException(400,'匯出格式不支援')
        if not job.model: raise HTTPException(400,'請選擇分離模型')
        if job.model not in MODELS:
            entry = model_hub.resolve_model_entry(ROOT, DATA, job.model)
            if not entry:
                raise HTTPException(400,'此模型尚未支援或不在模型資料夾內，請先於引擎設定確認。')
        else:
            entry = model_hub.resolve_model_entry(ROOT, DATA, job.model)
        if not entry or not entry.get('ready'):
            raise HTTPException(400,f'找不到模型檔案（{job.model}），請先至 GitHub（{REPO_URL}）依 README 說明下載對應模型並放入 models/ 資料夾')
    elif job.action=='band6':
        if job.format not in ('wav','flac','mp3'): raise HTTPException(400,'匯出格式不支援')
        band_info = model_hub.band_6stem_status(ROOT, DATA)
        if not band_info.get('ready'):
            raise HTTPException(400,'找不到樂團 6 軌模型（BS-RoFormer-SW），請先至「引擎設定 → 模型庫」下載。')
    ensure_disk_space(required_disk_mb(job.action, job.pitch_mode), '下載原曲' if job.action=='original' else ('樂團 6 軌分離' if job.action=='band6' else ('樂器分軌伴奏製作' if job.pitch_mode=='stems' else '製作伴奏')))
    with lock:
        if has_active_job(): raise HTTPException(409,'已有工作正在處理')
        if job.source_id:
            source = folder(job.source_id)
            if not (source/'source.json').exists(): raise HTTPException(400,'請重新匯入檔案')
        else:
            host = (urlparse(job.url).hostname or '').lower()
            allowed = ('youtube.com','youtu.be','bilibili.com','b23.tv','music.163.com','163cn.tv')
            if urlparse(job.url).scheme not in ('http','https') or not any(host==d or host.endswith('.'+d) for d in allowed):
                raise HTTPException(400,'請貼上 YouTube、bilibili 或網易雲音樂的單曲網址')
        path = DATA / uuid.uuid4().hex
        path.mkdir()
        spec = job.model_dump()
        if job.action=='original': spec.update(semitones=0,model=None,format='source',pitch_mode='direct')
        elif job.action=='band6': spec.update(model='BS-Roformer-SW.ckpt',pitch_mode='direct')
        spec['created'] = time.time()
        if job.source_id:
            meta = json.loads((source/'source.json').read_text('utf-8'))
            spec['input_path'] = str(source/meta['input'])
            spec['title'] = meta['title']
        else: spec['title'] = '網址歌曲'
        (path/'job.json').write_text(json.dumps(spec,ensure_ascii=False),'utf-8')
        launch(path)
    return {'id':path.name}

@app.get('/api/jobs')
def jobs():
    result=[]
    for p in DATA.iterdir():
        if not p.is_dir() or not (p/'job.json').is_file():
            continue
        try:
            spec=json.loads((p/'job.json').read_text('utf-8'))
            if not isinstance(spec, dict):
                continue
            state=read_status(p)
            if state['state'] in ('running','starting') and (p.name not in processes or processes[p.name].poll() is not None):
                state.update(state='failed',stage='先前工作已中斷',error='服務曾重新啟動，請重試。')
            result.append({'id':p.name,'title':state.get('title',spec.get('title','未命名工作')),'created':spec.get('created',0),
                'semitones':spec.get('semitones',0),'format':spec.get('format','wav'),'model':spec.get('model'),
                'pitch_mode':spec.get('pitch_mode','direct'),'action':spec.get('action','accompaniment'),
                'keep_drums_pitch':spec.get('keep_drums_pitch',True),
                **state,**stem_availability(p,spec,state),**band_availability(p,spec,state)})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(result,key=lambda x:x['created'],reverse=True)[:30]

@app.get('/api/jobs/{jid}')
def status(jid: str):
    path=folder(jid)
    spec=read_job_spec(path)
    state=read_status(path)
    if state['state'] in ('running','starting') and (jid not in processes or processes[jid].poll() is not None):
        state.update(state='failed',stage='先前工作已中斷',error='服務曾重新啟動，請重試。')
    return {'id':jid,'title':spec.get('title','未命名工作'),'model':spec.get('model'),'semitones':spec.get('semitones',0),
        'format':spec.get('format','wav'),'pitch_mode':spec.get('pitch_mode','direct'),'url':spec.get('url',''),
        'source_id':spec.get('source_id'),'action':spec.get('action','accompaniment'),
        'keep_drums_pitch':spec.get('keep_drums_pitch',True),**state,**stem_availability(path,spec,state),**band_availability(path,spec,state)}

def band_file(path, filename):
    if not filename or '/' in filename or '\\' in filename or '..' in filename:
        return None
    candidate = path / 'band_exports' / filename
    if candidate.resolve().parent != (path.resolve() / 'band_exports') or not candidate.is_file():
        return None
    return candidate

def band_availability(path, spec, state):
    result = {'band_tracks': [], 'band_zip_available': False}
    if state.get('state') != 'complete' or spec.get('action') != 'band6' or state.get('band_exports_version') != 1:
        return result
    valid = []
    for item in (state.get('band_tracks') or []):
        f = band_file(path, item.get('filename', ''))
        if f:
            valid.append({**item, 'bytes': f.stat().st_size})
    result['band_tracks'] = valid
    result['band_zip_available'] = len(valid) == 6 and band_file(path, '樂團6軌.zip') is not None
    return result

@app.get('/api/jobs/{jid}/band/{kind}')
def band_audio(jid: str, kind: str, download: bool = False):
    path = folder(jid)
    spec = read_job_spec(path)
    available = band_availability(path, spec, read_status(path))
    if kind == 'all':
        if not available['band_zip_available']:
            raise HTTPException(404, '樂團 6 軌壓縮檔尚未就緒或音軌已移除')
        return FileResponse(band_file(path, '樂團6軌.zip'), media_type='application/zip', filename='樂團6軌.zip')
    item = next((x for x in available['band_tracks'] if x['id'] == kind), None)
    if item is None:
        raise HTTPException(404, '找不到此樂團音軌')
    f = band_file(path, item['filename'])
    ext = f.suffix.lower()
    media = {'.wav': 'audio/wav', '.flac': 'audio/flac', '.mp3': 'audio/mpeg'}.get(ext, 'application/octet-stream')
    return FileResponse(f, media_type=media, filename=item['filename'] if download else None)

def stem_file(path, filename):
    candidate=path/'stem_exports'/filename
    # Resolve symlinks/junctions too. Only this job's export directory is public.
    if candidate.resolve().parent != path.resolve()/'stem_exports' or not candidate.is_file():return None
    return candidate

def stem_availability(path, spec, state):
    result={'stem_tracks':[], 'stems_zip_available':False}
    if state.get('state')!='complete' or state.get('stem_exports_version')!=1 or spec.get('pitch_mode')!='stems' or spec.get('action','accompaniment')!='accompaniment':return result
    for key,(label,filename) in STEM_EXPORTS.items():
        f=stem_file(path,filename)
        if f:
            stem_semi = 0 if (key=='drums' or state.get('stem_pitch_applied') is False) else spec['semitones']
            result['stem_tracks'].append({'id':key,'label':label,'filename':filename,'bytes':f.stat().st_size,
                'semitones':stem_semi})
    result['stems_zip_available']=len(result['stem_tracks'])==4 and stem_file(path,'樂器分軌.zip') is not None
    return result

@app.get('/api/jobs/{jid}/stems/{kind}')
def stem_audio(jid: str, kind: str, download: bool=False):
    path=folder(jid)
    spec=read_job_spec(path)
    available=stem_availability(path,spec,read_status(path))
    if kind=='all':
        if not available['stems_zip_available']:raise HTTPException(404,'分軌壓縮檔尚未就緒或音軌已移除')
        filename='樂器分軌.zip'
    else:
        item=next((x for x in available['stem_tracks'] if x['id']==kind),None)
        if item is None:raise HTTPException(404,'找不到此樂器音軌')
        filename=item['filename']
    return FileResponse(stem_file(path,filename),media_type='application/zip' if kind=='all' else 'audio/wav',
                        filename=filename if download or kind=='all' else None)

@app.post('/api/jobs/{jid}/cancel')
def cancel(jid: str):
    path=folder(jid)
    with lock:
        p=processes.get(jid)
        if p and p.poll() is None:
            subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
            p.wait(timeout=10)
            write_status(path,{'state':'cancelled','stage':'已取消','progress':None})
    return {'ok':True}

@app.post('/api/jobs/{jid}/retry')
def retry(jid: str):
    path=folder(jid)
    spec=read_job_spec(path)
    action=spec.get('action','accompaniment')
    pitch_mode=spec.get('pitch_mode','direct')
    if action=='accompaniment':
        if pitch_mode=='stems' and not instruments_ready(ROOT): raise HTTPException(400,f'找不到樂器分軌模型（SCNet XL IHF），請先至 GitHub（{REPO_URL}）下載對應模型並放入 models/scnet_xl_ihf/')
        if spec.get('model'):
            entry = model_hub.resolve_model_entry(ROOT, DATA, spec['model'])
            if not entry or not entry.get('ready'):
                raise HTTPException(400,f'找不到模型檔案（{spec["model"]}），請先至 GitHub（{REPO_URL}）依 README 說明下載對應模型並放入 models/ 資料夾')
    elif action=='band6':
        if not model_hub.band_6stem_status(ROOT, DATA).get('ready'):
            raise HTTPException(400,'找不到樂團 6 軌模型（BS-RoFormer-SW），請先至「引擎設定 → 模型庫」下載。')
    ensure_disk_space(required_disk_mb(action, pitch_mode), '下載原曲' if action=='original' else ('樂團 6 軌分離' if action=='band6' else ('樂器分軌伴奏製作' if pitch_mode=='stems' else '製作伴奏')))
    with lock:
        if read_status(path)['state']=='complete': raise HTTPException(400,'已完成，請建立新的製作版本')
        if has_active_job(): raise HTTPException(409,'另一首歌曲正在處理，請先完成或取消')
        for temp_dir in ('stems', 'instruments', 'stem_exports', 'band_raw', 'band_work', 'band_exports'):
            target_dir = path / temp_dir
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
        for temp_file in path.glob('*.tmp'):
            try:
                temp_file.unlink(missing_ok=True)
            except OSError:
                pass
        launch(path)
    return {'id':jid}

@app.get('/api/jobs/{jid}/audio/{kind}')
def audio(jid: str, kind: str, download: bool=False):
    path=folder(jid)
    spec=read_job_spec(path)
    state=read_status(path)
    names={'original':'original.wav','instrumental':'instrumental.wav','preview':'preview.wav','export':state.get('export',''),
           'export_instrumental':state.get('export_instrumental',''),
           'direct':'direct.wav','remixed':'remixed.wav','export_direct':state.get('export_direct',''),'export_remixed':state.get('export_remixed','')}
    if kind not in names: raise HTTPException(404,'音訊尚未準備完成')
    name=names[kind]
    download_name=name
    if download and kind=='original':
        if spec.get('action')=='original' and state.get('export') and (path/state['export']).is_file():
            name=state['export']
            download_name=name
        else:
            download_name=clean_download_stem(state.get('title') or spec.get('title'))+'_原曲.wav'
    elif download and kind=='instrumental':
        exp_inst=state.get('export_instrumental','')
        if exp_inst and (path/exp_inst).is_file():
            name=exp_inst
            download_name=exp_inst
        else:
            download_name=clean_download_stem(state.get('title') or spec.get('title'))+'_原調伴奏.wav'
    if not name: raise HTTPException(404,'音訊尚未準備完成')
    f=path/name
    if not f.is_file(): raise HTTPException(404,'音訊尚未準備完成')
    if kind not in ('original','instrumental') and state['state']!='complete': raise HTTPException(409,'音訊還在處理')
    return FileResponse(f,filename=download_name if download else None)

@app.get('/api/jobs/{jid}/log')
def log(jid: str):
    p=folder(jid)/'worker.log'
    return {'text':p.read_text('utf-8',errors='replace')[-16000:] if p.exists() else ''}

@app.post('/api/jobs/{jid}/open-folder')
def open_folder(jid: str):
    os.startfile(str(folder(jid)))
    return {'ok':True}

@app.get('/')
def home(): return FileResponse(ROOT/'web/index.html')
app.mount('/static',StaticFiles(directory=ROOT/'web'),name='static')

if __name__=='__main__':
    try:
        probe = subprocess.run([sys.executable, '-I', str(ROOT/'hardware.py'), '--quick'],capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW,timeout=45)
        HARDWARE = json.loads(probe.stdout.decode('utf-8').strip().splitlines()[-1])
    except Exception as exc:
        HARDWARE = {'mode':'cpu','label':'CPU','reason':str(exc)}
    import uvicorn
    import asyncio
    # Local HTTP uses no asyncio subprocesses. Selector avoids Windows AcceptEx
    # failures when readiness probes disconnect during a cold startup.
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=PORT,log_level='warning'))
    asyncio.run(server.serve(),loop_factory=asyncio.SelectorEventLoop)
