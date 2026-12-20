"""Real audio pipeline. All inputs and stems stay on this computer."""
import json, os, re, shutil, subprocess, sys, threading, time, traceback
from pathlib import Path
from fractions import Fraction
ROOT=Path(__file__).resolve().parent
if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8',errors='replace')
if hasattr(sys.stderr,'reconfigure'): sys.stderr.reconfigure(encoding='utf-8',errors='replace')
os.environ['PATH']=str(ROOT/'bin')+os.pathsep+os.environ['PATH']
os.environ['OMP_NUM_THREADS']='4'
os.environ['PYTHONUTF8']='1'
os.environ['NUMBA_NUM_THREADS']='4'
os.environ.setdefault('TORCHINDUCTOR_CACHE_DIR',str(ROOT/'runtime-cache/inductor'))
os.environ.setdefault('USERNAME','aria-local')
BIN=ROOT/'bin'

def command(args):
    p=subprocess.run([str(a) for a in args],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if p.returncode:
        raise RuntimeError(p.stderr.decode('utf-8',errors='replace')[-2500:] or f'{Path(args[0]).name} 結束代碼 {p.returncode}')
    return p

def cached_source(url):
    if not url: return None
    for record in sorted((ROOT/'data').glob('*/job.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:
            job=json.loads(record.read_text('utf-8'))
            if job.get('url','').strip()!=url.strip(): continue
            saved=json.loads((record.parent/'status.json').read_text('utf-8'))
            if saved['state']!='complete': continue
            ref=record.parent/'source-cache.json'
            candidates=[Path(json.loads(ref.read_text('utf-8'))['path'])] if ref.exists() else list(record.parent.glob('download.*'))
            if job.get('action')=='original' and saved.get('export'):
                candidates.append(record.parent/saved['export'])
            for candidate in candidates:
                candidate=candidate.resolve()
                if candidate.is_relative_to((ROOT/'data').resolve()) and candidate.is_file() and candidate.suffix not in ('.part','.ytdl'):
                    return {'path':str(candidate),'title':saved['title'],'duration':saved.get('duration')}
        except (OSError,ValueError,KeyError): continue
    return None

def clean_title(title):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',Path(title).stem).strip(' .')[:75] or 'Aria'

def main(path):
    import numpy as np
    import soundfile as sf
    spec=json.loads((path/'job.json').read_text('utf-8'))
    state={'state':'running','stage':'準備音訊','progress':None,'title':spec['title'],'started':time.time(),
        'semitones':spec['semitones'],'format':spec['format'],'model':spec['model'],'action':spec.get('action','accompaniment')}
    state_lock=threading.RLock()
    def update(**kwargs):
        with state_lock:
            state.update(kwargs)
            payload=json.dumps(state,ensure_ascii=False)
            target=path/'status.json'
            temp=path/f'status.{os.getpid()}.{threading.get_ident()}.tmp'
            terminal=kwargs.get('state') in ('complete','failed','cancelled')
            retries=25 if terminal else 12
            written=False
            last_exc=None
            for attempt in range(retries):
                try:
                    if not written or not temp.exists():
                        temp.write_text(payload,'utf-8')
                        written=True
                    temp.replace(target)
                    return
                except (PermissionError, OSError) as exc:
                    last_exc=exc
                    time.sleep(min(0.02*(2**min(attempt,4)),0.25))
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            if terminal and last_exc is not None:
                print(f'Warning: failed to persist terminal status.json after {retries} retries: {last_exc}',flush=True)
                raise last_exc
            if last_exc is not None:
                print(f'Warning: skipped transient status.json lock ({last_exc})',flush=True)
    try:
        min_disk_mb=300 if spec.get('action')=='original' else (2048 if spec.get('pitch_mode')=='stems' else 1024)
        free_mb=shutil.disk_usage(path).free/(1024*1024)
        if free_mb<min_disk_mb:
            raise RuntimeError(f'硬碟剩餘空間不足（目前僅剩 {int(free_mb)} MB，此任務至少需要 {min_disk_mb} MB），請清理磁碟空間後再試。')
        update(stage='讀取本機音訊' if spec.get('input_path') else '檢查免費音源',step=0)
        source=spec.get('input_path')
        expected_duration=None
        cache=cached_source(spec.get('url')) if not source else None
        if cache:
            source=cache['path'];expected_duration=cache['duration']
            update(stage='重用已下載的原曲',title=cache['title'],source_cached=True)
        if not source:
            import yt_dlp
            last=[0]
            def hook(d):
                if time.time()-last[0]<0.35 and d['status']=='downloading': return
                last[0]=time.time()
                total=d.get('total_bytes') or d.get('total_bytes_estimate')
                update(stage='下載音訊' if d['status']=='downloading' else '下載完成',
                    progress=round(d.get('downloaded_bytes',0)/total*100,1) if total else None,
                    downloaded=d.get('downloaded_bytes',0),total=total)
            opts={'format':'bestaudio/best','outtmpl':str(path/'download.%(ext)s'),'noplaylist':True,
                'max_filesize':500*1024*1024,'socket_timeout':25,'retries':2,'fragment_retries':2,
                'ffmpeg_location':str(BIN),'progress_hooks':[hook],
                'js_runtimes':{'node':{'path':str(BIN/'node.exe') if (BIN/'node.exe').exists() else (shutil.which('node') or 'node')}},
                'quiet':False, 'no_warnings':False}
            with yt_dlp.YoutubeDL(opts) as ydl:
                info=ydl.extract_info(spec['url'],download=False)
                if info.get('_type') in ('playlist','multi_video'): raise RuntimeError('請提供單首歌曲網址，不支援播放清單。')
                if info.get('is_live'): raise RuntimeError('目前不支援直播音訊，請選擇已發布的歌曲。')
                if info.get('availability') in ('premium_only','subscriber_only','needs_auth'):
                    raise RuntimeError('這個音源需要會員或登入；請改用可免費取得的歌曲。')
                if (info.get('duration') or 0)>1800: raise RuntimeError('第一版支援 30 分鐘以內的單首音訊。')
                update(title=info.get('title','網址歌曲'))
                expected_duration=info.get('duration')
                info=ydl.process_ie_result(info,download=True)
                source=ydl.prepare_filename(info)
            if not Path(source).exists(): raise RuntimeError('音源未提供可免費下載的完整檔案。')
        update(stage='整理音訊',progress=None,step=0)
        original=path/'original.wav'
        command([BIN/'ffmpeg.exe','-hide_banner','-loglevel','error','-y','-i',source,
            '-vn','-t','1801','-ar','44100','-ac','2','-c:a','pcm_f32le',original])
        meta=sf.info(original)
        if meta.duration>1800: raise RuntimeError('第一版支援 30 分鐘以內的音訊。')
        if meta.duration<0.2: raise RuntimeError('音訊過短，請選擇可播放的歌曲。')
        if expected_duration and meta.duration+max(3,expected_duration*.03)<expected_duration:
            raise RuntimeError('來源只提供試聽片段或不完整音訊，未當作完整歌曲製作。請改用可免費取得的完整音源。')
        if spec.get('url'):
            (path/'source-cache.json').write_text(json.dumps({'path':str(Path(source).resolve()),'url':spec['url']},ensure_ascii=False),'utf-8')
        if spec.get('action')=='original':
            update(stage='保存原曲音訊',duration=meta.duration,progress=None)
            # Output universal M4A: keep/remux AAC/ALAC losslessly without re-encoding;
            # transcode other codecs (e.g. YouTube Opus/WebM) to AAC 256 kbps M4A.
            # source-cache.json still points to the raw download so future separation uses original bits.
            probe=subprocess.run([str(BIN/'ffmpeg.exe'),'-hide_banner','-i',str(source)],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
            description=probe.stderr.decode('utf-8',errors='replace')
            has_video=bool(re.search(r'Stream #.*Video:',description))
            codec_match=re.search(r'Audio: ([a-zA-Z0-9_]+)',description)
            codec=codec_match.group(1).lower() if codec_match else 'unknown'
            name=clean_title(state['title'])+'_原曲.m4a'
            dest=path/name
            if codec in ('aac','alac'):
                if Path(source).suffix.lower()=='.m4a' and not has_video:
                    shutil.copy2(source,dest)
                    preservation='保留來源 M4A 音訊，未重編碼'
                else:
                    command([BIN/'ffmpeg.exe','-hide_banner','-loglevel','error','-y','-i',source,'-vn','-map','0:a:0','-c:a','copy','-movflags','+faststart',dest])
                    preservation='音訊未重編碼，已封裝為 M4A'+('（並移除影片畫面）' if has_video else '')
                transcoded=False
            else:
                update(stage='轉檔為 M4A（AAC 256 kbps）',duration=meta.duration,progress=None)
                command([BIN/'ffmpeg.exe','-hide_banner','-loglevel','error','-y','-i',source,'-vn','-map','0:a:0','-c:a','aac','-b:a','256k','-movflags','+faststart',dest])
                preservation=f'已從 {codec.upper()} 轉為 M4A（AAC 256 kbps）'
                transcoded=True
            samples,rate=sf.read(original,always_2d=True)
            mono=np.max(np.abs(samples),axis=1)
            peaks=[float(np.max(x)) if len(x) else 0 for x in np.array_split(mono,180)]
            update(state='complete',stage='原曲音訊已下載（M4A）',progress=100,step=4,export=name,peaks=peaks,
                waveforms={'original':peaks},duration=meta.duration,elapsed=round(time.time()-state['started'],1),
                separation_applied=False,pitch_applied=False,original_format='M4A',
                original_codec='aac' if transcoded else codec,remuxed=has_video,transcoded=transcoded,
                source_cached=bool(cache),preservation=preservation)
            return
        if spec.get('action')=='band6':
            from model_hub import band_6stem_status
            from band_engine import run_band6_pipeline
            band_info=band_6stem_status(ROOT,ROOT/'data')
            if not band_info.get('ready'):
                raise RuntimeError('找不到樂團 6 軌模型（BS-RoFormer-SW），請先至「引擎設定 → 模型庫」下載。')
            update(duration=meta.duration,prep_seconds=round(time.time()-state['started'],3),stage='載入 BS-RoFormer-SW 六軌模型',step=1)
            run_band6_pipeline(ROOT,path,{**spec,'_started':state['started']},band_info,update,command)
            return
        update(duration=meta.duration,prep_seconds=round(time.time()-state['started'],3),stage='載入 UVR 伴奏模型',step=1)
        from audio_separator.separator import Separator
        import torch
        import onnxruntime as ort
        from model_hub import resolve_model_entry
        model_entry=resolve_model_entry(ROOT,ROOT/'data',spec['model'])
        if not model_entry or not model_entry.get('ready'):
            raise RuntimeError(f'找不到模型檔案（{spec["model"]}），請先於設定中下載或放入模型資料夾。')
        model_dir=Path(model_entry['model_dir'])
        model_arch=model_entry.get('arch','mdx')
        torch.set_num_threads(4)
        torch.backends.cuda.matmul.allow_tf32=False
        torch.backends.cudnn.allow_tf32=False
        device='cpu'
        fallback=None
        if spec.get('compute','auto')!='cpu' and torch.cuda.is_available():
            try:
                if model_arch=='mdx':
                    if hasattr(ort,'preload_dlls'): ort.preload_dlls()
                    if 'CUDAExecutionProvider' not in ort.get_available_providers():
                        raise RuntimeError('ONNX CUDA 引擎不可用')
                (torch.ones(4,device='cuda')*2).sum().item()
                device='cuda'
            except Exception as exc:
                fallback=str(exc)[:500]
        def _mdxc_batch_size(target):
            if target!='cuda': return 1
            try:
                free_mb=torch.cuda.mem_get_info(0)[0]/(1024*1024)
                return 2 if free_mb>=9000 else 1
            except Exception:
                return 1
        def load_separator(target):
            common_kwargs=dict(
                model_file_dir=str(model_dir),output_dir=str(path/'stems'),
                output_format='WAV',output_single_stem='Instrumental',sample_rate=44100,info_only=True,
                mdx_params={'hop_length':1024,'segment_size':512,'overlap':0.25,'batch_size':1,'enable_denoise':False},
                mdxc_params={'segment_size':256,'override_model_segment_size':False,'batch_size':_mdxc_batch_size(target),'overlap':4,'pitch_shift':0},
                use_autocast=(target=='cuda' and model_arch=='mdxc'),
            )
            sep=Separator(**common_kwargs)
            sep.torch_device_cpu=torch.device('cpu')
            sep.torch_device=torch.device(target)
            sep.onnx_execution_provider=[('CUDAExecutionProvider',{'device_id':0,'cudnn_conv_algo_search':'HEURISTIC','use_tf32':'0'})] if target=='cuda' else ['CPUExecutionProvider']
            sep.load_model(spec['model'])
            if model_arch=='mdx':
                mdx=sep.model_instance
                # UVR classic MDX Default: step = hop*(segment-1) - n_fft.
                # audio-separator computes int((1-overlap)*chunk_size); Fraction
                # preserves that integer exactly, without rounding a percentage.
                chunk=mdx.hop_length*(mdx.segment_size-1)
                mdx.overlap=Fraction(mdx.n_fft,chunk)
                exact_step=int((1-mdx.overlap)*chunk)
                assert exact_step==chunk-mdx.n_fft and exact_step>0
                update(mdx_segment_size=mdx.segment_size,mdx_overlap_mode='UVR Default',
                       mdx_n_fft=mdx.n_fft,mdx_chunk_samples=chunk,mdx_step_samples=exact_step,
                       mdx_overlap_fraction=str(mdx.overlap),mdx_overlap_ratio=float(mdx.overlap),
                       mdx_native_dim_t=mdx.dim_t)
                runner=sep.model_instance.model_run
                sessions=[c.cell_contents for c in (getattr(runner,'__closure__',None) or ()) if isinstance(c.cell_contents,ort.InferenceSession)]
                if sessions:
                    providers=sessions[0].get_providers()
                    if target=='cuda' and 'CUDAExecutionProvider' not in providers:
                        raise RuntimeError('模型未能啟用 CUDA，改用 CPU')
                else:
                    providers=['PyTorch '+str(next(runner.parameters()).device)]
                    if target=='cuda' and not providers[0].startswith('PyTorch cuda'):
                        raise RuntimeError('模型未載入 GPU')
                    observed=[False]
                    def record_inference(module, inputs, output):
                        if not observed[0]:
                            update(mdx_inference_device=str(output.device),mdx_inference_dtype=str(output.dtype),
                                   mdx_inference_frames=inputs[0].shape[-1])
                            observed[0]=True
                    runner.register_forward_hook(record_inference)
                engine_prefix='UVR MDX-Net'
            elif model_arch=='mdxc':
                providers=['PyTorch '+target]
                engine_prefix='RoFormer / MDXC'
                update(stage='載入 RoFormer 模型',mdx_segment_size=None,mdx_overlap_mode='MDXC overlap 4')
            else:
                providers=['PyTorch '+target]
                engine_prefix='VR Arch'
                update(mdx_segment_size=None,mdx_overlap_mode='VR Default')
            update(compute=target,providers=providers,model_arch=model_arch,
                   gpu=torch.cuda.get_device_name(0) if target=='cuda' else None,
                   engine=f'{engine_prefix} · '+('GPU · '+torch.cuda.get_device_name(0) if target=='cuda' else 'CPU'),
                   fallback_reason=fallback)
            print('ARIA_COMPUTE',model_arch,target,providers,flush=True)
            return sep
        load_started=time.perf_counter()
        try:
            separator=load_separator(device)
        except Exception as exc:
            if device!='cuda': raise
            fallback=str(exc)[:500];device='cpu'
            update(stage='GPU 無法使用，改用 CPU',fallback_reason=fallback)
            separator=load_separator('cpu')
        update(model_load_seconds=round(time.perf_counter()-load_started,3))
        # Hook real chunk progress loops for MDX and MDXC (RoFormer) architectures.
        import audio_separator.separator.architectures.mdx_separator as mdx_module
        import audio_separator.separator.architectures.mdxc_separator as mdxc_module
        pass_count=[0]
        def chunk_progress(iterable, **kwargs):
            pass_count[0]+=1
            if model_arch=='mdx' and pass_count[0]==1:
                observed_step=getattr(iterable,'step',None)
                expected_step=state.get('mdx_step_samples')
                update(
                    mdx_observed_step_samples=observed_step,
                    mdx_step_matched=(observed_step==expected_step) if observed_step is not None else None,
                )
                if observed_step is not None and observed_step!=expected_step:
                    print(f'Warning: MDX step mismatch observed={observed_step} expected={expected_step}',flush=True)
            label='提取純伴奏' if pass_count[0]==1 else '重建伴奏音訊'
            try:
                count=len(iterable)
            except TypeError:
                count=0
            for index,item in enumerate(iterable):
                yield item
                if count>0:
                    update(stage=label,progress=round((index+1)/count*100,1))
        mdx_module.tqdm=chunk_progress
        mdxc_module.tqdm=chunk_progress
        update(stage='提取純伴奏',progress=None)
        separation_started=time.perf_counter()
        try:
            outputs=separator.separate(str(original))
        except Exception as exc:
            if device!='cuda': raise
            raw_exc=str(exc)
            if 'out of memory' in raw_exc.lower():
                fallback='GPU 顯存不足（CUDA OOM），已自動切換 CPU：'+raw_exc[:400]
            else:
                fallback=raw_exc[:500]
            device='cpu'
            print('GPU failed; retry CPU:',fallback,flush=True)
            del separator
            import gc
            gc.collect();torch.cuda.empty_cache()
            pass_count[0]=0
            update(stage='GPU 處理失敗，改用 CPU 重試',progress=None,fallback_reason=fallback)
            separator=load_separator('cpu')
            outputs=separator.separate(str(original))
        update(separation_seconds=round(time.perf_counter()-separation_started,3))
        candidates=[Path(x) if Path(x).is_absolute() else path/'stems'/x for x in outputs]
        stem=next((x for x in candidates if x.exists() and any(k in x.name.lower() for k in ('instrumental','no_vocals','(other)'))),None)
        if stem is None and len(candidates)==1 and candidates[0].exists():
            stem=candidates[0]
        if stem is None: raise RuntimeError('模型未產生伴奏軌，請查看工作記錄。')
        shutil.copy2(stem,path/'instrumental.wav')
        del separator
        import gc
        gc.collect()
        if torch.cuda.is_available(): torch.cuda.empty_cache()
        from instrument_pitch import process as process_pitch
        tracks=process_pitch(ROOT,path,spec,device,update,command)
        export_started=time.perf_counter()
        update(stage='製作匯出檔',step=3,progress=None)
        title=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',Path(state['title']).stem).strip(' .')[:75] or 'Aria'
        signed=f"{spec['semitones']:+d}" if spec['semitones'] else '0'
        name=f"{title}_伴奏_{signed}st.{spec['format']}"
        codecs={'wav':['-c:a','pcm_s24le'],'flac':['-c:a','flac'],'mp3':['-c:a','libmp3lame','-b:a','320k']}
        command([BIN/'ffmpeg.exe','-hide_banner','-loglevel','error','-y','-i',path/'preview.wav',*codecs[spec['format']],path/name])
        if spec['semitones']==0 and spec.get('pitch_mode')!='stems':
            update(export_instrumental=name)
        else:
            inst_export_name=f"{title}_原調伴奏.{spec['format']}"
            command([BIN/'ffmpeg.exe','-hide_banner','-loglevel','error','-y','-i',path/'instrumental.wav',*codecs[spec['format']],path/inst_export_name])
            update(export_instrumental=inst_export_name)
        if spec.get('pitch_mode')=='stems':
            for kind,label in [('direct','A_整首'),('remixed','B_分軌')]:
                export_name=f"{title}_{label}_{signed}st.{spec['format']}"
                command([BIN/'ffmpeg.exe','-hide_banner','-loglevel','error','-y','-i',path/(kind+'.wav'),*codecs[spec['format']],path/export_name])
                update(**{'export_'+kind:export_name})
        waveforms={}
        for kind in ('original','instrumental','preview',*tracks):
            data,sr=sf.read(path/(kind+'.wav'),always_2d=True)
            mono=np.max(np.abs(data),axis=1)
            waveforms[kind]=[float(np.max(x)) if len(x) else 0 for x in np.array_split(mono,180)]
        peaks=waveforms['preview']
        update(state='complete',stage='伴奏已準備好',progress=100,step=4,export=name,peaks=peaks,
            waveforms=waveforms,duration=len(data)/sr,
            export_seconds=round(time.perf_counter()-export_started,3),
            elapsed=round(time.time()-state['started'],1))
    except Exception as e:
        traceback.print_exc()
        raw=str(e)
        hint='處理失敗，請重試或展開工作記錄。'
        if '硬碟剩餘空間不足' in raw or 'no space left' in raw.lower(): hint=raw if '硬碟剩餘空間不足' in raw else '硬碟剩餘空間不足，請清理磁碟空間後再試。'
        elif any(x in raw.lower() for x in ('geo','country','region','地區')): hint='此音源在目前地區無法取得，請改用其他免費音源或本機檔案。'
        elif any(x in raw.lower() for x in ('sign in','login','403','bot','會員','登入')): hint='來源要求登入、會員或拒絕下載。請改用可免費取得的歌曲，或匯入本機音訊。'
        elif any(x in raw.lower() for x in ('unsupported url','404','not available','unavailable')): hint='網址無法取得音訊，可能已下架或不受支援。請確認是單曲／影片頁面。'
        update(state='failed',stage='未能完成',error=hint,detail=raw[-1800:],progress=None)

if __name__=='__main__': main(Path(sys.argv[1]))
