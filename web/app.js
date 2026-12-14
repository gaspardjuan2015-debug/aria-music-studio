const $=id=>document.getElementById(id);
let token='',repoUrl='https://github.com/gaspardjuan2015-debug/aria-music-studio',source=null,mode='file',jobId=null,currentJob=null,busy=false,uploading=false,pitch=0,track='preview',pollTimer=null,peaks=[];
const audio=$('audio');
let playbackChoice=0;
let modelCatalog=[];
let instrumentReady=false;
function modelInfo(){const m=modelCatalog.find(x=>x.id===$('model').value);$('modelDetail').textContent=$('model').value;$('modelDescription').textContent=m?.ready?(m?.description||''):`找不到此模型檔案，請先至 GitHub（${repoUrl}）下載對應模型並放入 models/ 資料夾。`;$('modelReady').textContent=m?.ready?'● 已就緒':'⚠ 找不到模型（請至 GitHub 下載）';localStorage.setItem('aria-model',$('model').value)}
$('model').onchange=modelInfo;
const labels={original:'原曲',instrumental:'原調伴奏',preview:'轉調伴奏',direct:'A · 整首轉調',remixed:'B · 分軌轉調'};
function stemInfo(){$('stemDetail').hidden=!$('stemMode').checked;$('stemHint').textContent=$('stemMode').checked?'開啟：鼓保留原調，其餘樂器各自轉調':'關閉：整首 R3 高品質轉調'}
$('stemMode').onchange=stemInfo;stemInfo();
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,6000)}
async function api(path,options={}){const r=await fetch('/api'+path,{...options,headers:{'X-Aria-Token':token,...options.headers}});if(!r.ok){let e;try{e=await r.json()}catch{e={detail:'無法連線，請確認本機服務仍在運行'}}throw Error(typeof e.detail==='string'?e.detail:'請檢查輸入資料')}return r.json()}
function fmt(s){s=Math.max(0,Math.floor(s||0));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
function signed(n){return n>0?'＋'+n:String(n).replace('-','−')}
function setPitch(n){pitch=Math.max(-12,Math.min(12,Number(n)));$('pitch').value=pitch;$('pitchValue').textContent=signed(pitch);$('pitch').setAttribute('aria-valuetext',pitch===0?'原調':`${pitch>0?'升':'降'} ${Math.abs(pitch)} 個半音`);document.querySelectorAll('[data-pitch]').forEach(x=>x.classList.toggle('selected',Number(x.dataset.pitch)===pitch));$('minus').disabled=busy||pitch===-12;$('plus').disabled=busy||pitch===12}
$('pitch').oninput=e=>setPitch(e.target.value);$('minus').onclick=()=>setPitch(pitch-1);$('plus').onclick=()=>setPitch(pitch+1);$('resetPitch').onclick=()=>setPitch(0);document.querySelectorAll('[data-pitch]').forEach(x=>x.onclick=()=>setPitch(x.dataset.pitch));
function setMode(m){mode=m;$('filePane').hidden=m!=='file';$('urlPane').hidden=m!=='url';for(const v of ['file','url']){$(v+'Tab').classList.toggle('selected',m===v);$(v+'Tab').setAttribute('aria-selected',String(m===v))}}
$('fileTab').onclick=()=>setMode('file');$('urlTab').onclick=()=>setMode('url');
[$('fileTab'),$('urlTab')].forEach(x=>x.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();setMode(mode==='file'?'url':'file');$(mode+'Tab').focus()}});
function setBusy(b){busy=b;['startBtn','originalBtn','fileTab','urlTab','dropzone','urlInput','pitch','format','model','stemMode','resetPitch',...[]].forEach(id=>$(id).disabled=b);document.querySelectorAll('[data-pitch]').forEach(x=>x.disabled=b);setPitch(pitch);$('startBtn').firstElementChild.textContent=b?'正在製作伴奏…':'製作我的伴奏'}
function upload(file){if(!file||busy||uploading)return;if(file.size>500*1024*1024)return toast('檔案上限為 500 MB');uploading=true;source=null;$('startBtn').disabled=true;$('fileTitle').textContent=file.name;$('fileDescription').textContent='匯入中…';const form=new FormData();form.append('file',file);const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload');xhr.setRequestHeader('X-Aria-Token',token);xhr.upload.onprogress=e=>{$('fileDescription').textContent=e.lengthComputable?`正在匯入 ${Math.round(e.loaded/e.total*100)}%`:'正在匯入…'};xhr.onload=()=>{uploading=false;$('startBtn').disabled=false;let r;try{r=JSON.parse(xhr.responseText)}catch{r={detail:'匯入失敗'}}if(xhr.status>=200&&xhr.status<300){source=r;$('fileDescription').textContent=`已匯入 · ${(r.bytes/1024/1024).toFixed(1)} MB · 點一下更換`;$('sourceFoot').textContent='音訊已保存在本機，準備開始製作'}else{$('fileDescription').textContent='匯入失敗，請重新選擇';toast(r.detail)}};xhr.onerror=()=>{uploading=false;$('startBtn').disabled=false;$('fileDescription').textContent='連線中斷，請重新選擇';toast('無法連線至本機服務')};xhr.send(form)}
$('dropzone').onclick=()=>$('fileInput').click();$('fileInput').onchange=e=>{upload(e.target.files[0]);e.target.value=''};
for(const event of ['dragenter','dragover'])$('dropzone').addEventListener(event,e=>{e.preventDefault();if(!busy)$('dropzone').classList.add('dragging')});for(const event of ['dragleave','drop'])$('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('dragging')});$('dropzone').addEventListener('drop',e=>upload(e.dataTransfer.files[0]));window.addEventListener('dragover',e=>e.preventDefault());window.addEventListener('drop',e=>e.preventDefault());
$('startBtn').onclick=async()=>{if(uploading)return;if(mode==='file'&&!source)return toast('先選擇或拖入一首歌曲');if(mode==='url'&&!$('urlInput').value.trim())return toast('請先貼上歌曲網址');const chosen=modelCatalog.find(x=>x.id===$('model').value);if(chosen&&!chosen.ready)return toast(`找不到模型（${chosen.id}），請先至 GitHub 下載對應模型放入 models/`);if($('stemMode').checked&&!instrumentReady)return toast('找不到樂器分軌模型（SCNet XL IHF），請先至 GitHub 下載放入 models/scnet_xl_ihf/ 或關閉實驗開關');try{setBusy(true);const j=await api('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source_id:mode==='file'?source.source_id:null,url:mode==='url'?$('urlInput').value.trim():'',semitones:pitch,format:$('format').value,model:$('model').value,pitch_mode:$('stemMode').checked?'stems':'direct'})});audio.pause();resetPlayer();jobId=j.id;$('jobPanel').hidden=false;$('logText').hidden=true;await poll();$('jobPanel').scrollIntoView({behavior:'smooth',block:'nearest'})}catch(e){setBusy(false);toast(e.message)}};
function resetPlayer(){playbackChoice++;clearStems();audio.onloadedmetadata=null;$('abHint').hidden=true;document.querySelectorAll('[data-track=direct],[data-track=remixed]').forEach(x=>x.hidden=true);document.querySelector('[data-track=preview]').hidden=false;$('originalResult').hidden=true;audio.pause();audio.removeAttribute('src');audio.load();$('waveEmpty').hidden=false;$('playBtn').disabled=true;$('folderBtn').disabled=true;$('seek').disabled=true;$('downloadBtn').classList.add('disabled');$('downloadBtn').setAttribute('aria-disabled','true');$('downloadBtn').removeAttribute('href');document.querySelectorAll('[data-track]').forEach(x=>x.disabled=true);$('trackTitle').textContent='伴奏製作中';$('trackMeta').textContent='完成後即可試聽';$('duration').textContent='0:00';$('currentTime').textContent='0:00';peaks=[];drawWave()}
async function poll(){clearTimeout(pollTimer);if(!jobId)return;const requestedJob=jobId;try{const s=await api('/jobs/'+requestedJob);if(jobId!==requestedJob)return;currentJob=s;renderJob(s);if(['running','starting'].includes(s.state)){pollTimer=setTimeout(poll,1000)}else{setBusy(false);if(s.state==='complete')loadResult(s)}}catch(e){$('jobStatus').textContent='暫時無法連線，正在重新連線…';pollTimer=setTimeout(poll,3000)}}
function renderJob(s){const running=['running','starting'].includes(s.state);setBusy(running);if(running&&s.action!=='original'&&s.semitones!=null){setPitch(s.semitones);$('stemMode').checked=s.pitch_mode==='stems';stemInfo();$('format').value=s.format||'wav';if(s.model){$('model').value=s.model;modelInfo()}if(s.url){setMode('url');$('urlInput').value=s.url}else if(s.source_id){source={source_id:s.source_id,title:s.title};setMode('file');$('fileTitle').textContent=s.title;$('fileDescription').textContent='已匯入 · 點一下更換'}}$('jobPanel').hidden=false;$('jobEyebrow').textContent=s.state==='complete'?'READY TO PLAY':s.state==='failed'?'LET’S TRY AGAIN':s.state==='cancelled'?'CANCELLED':'IN THE MAKING';$('jobTitle').textContent=s.title||'伴奏製作';$('jobModel').textContent=s.action==='original'?'原曲音訊 · 未分離／未轉調':s.model?'本次模型 · '+s.model+(s.engine?' · '+s.engine:'')+(s.mdx_segment_size?' · Segment '+s.mdx_segment_size+' / '+s.mdx_overlap_mode:'')+(s.fallback_reason?' · 已改用 CPU':''):'';$('steps').hidden=s.action==='original';if(s.action!=='original')$('jobModel').textContent+=' · R3 高品質'+(s.pitch_mode==='stems'?' · SCNet XL IHF · 鼓不轉調'+(s.instrument_compute?' · 樂器 '+s.instrument_compute.toUpperCase():''):' · 整首轉調');document.querySelectorAll('#steps span')[2].textContent=s.pitch_mode==='stems'?'03 樂器分離／轉調／混回':'03 保速轉調';$('originalBtn').firstElementChild.textContent=s.action==='original'&&running?'下載中…':'下載原曲';if(s.action==='original'){$('originalHint').textContent=s.stage||'準備下載';if(running)$('startBtn').firstElementChild.textContent='原曲下載中…'}$('jobStatus').textContent=(s.stage||'準備中')+(s.progress!=null&&running?` · ${Math.round(s.progress)}%`:'');$('elapsed').textContent=s.elapsed?`完成耗時 ${fmt(s.elapsed)}`:s.started&&running?`已用 ${fmt(Date.now()/1000-s.started)}`:'';$('cancelBtn').hidden=!running;$('retryBtn').hidden=!['failed','cancelled'].includes(s.state);$('progressBar').classList.toggle('indeterminate',running&&s.progress==null);$('progressBar').style.width=s.state==='complete'?'100%':(s.progress||0)+'%';document.querySelectorAll('#steps span').forEach((x,i)=>{x.classList.toggle('active',i===s.step&&running);x.classList.toggle('done',i<s.step||s.state==='complete')});$('jobError').hidden=s.state!=='failed';$('jobError').textContent=s.error||'';if(s.state==='cancelled')$('jobStatus').textContent='製作已停止。你可以重新嘗試，或匯入另一首歌曲。'}
function loadResult(s){renderStems(s);const original=s.action==='original';$('abHint').hidden=!s.ab_available;document.querySelector('[data-track=preview]').hidden=!!s.ab_available;document.querySelectorAll('[data-track=direct],[data-track=remixed]').forEach(x=>x.hidden=!s.ab_available);if(s.zero_bypass)$('abHint').textContent='0 半音：A / B 均保留原調伴奏，已略過樂器分離與轉調。';else if(s.zero_pitch)$('abHint').textContent='0 半音：已分離四個樂器音軌，保留原調；各軌合成為 B 版。';else $('abHint').textContent='同一份原調伴奏 · 同一半音 · 共用峰值保護增益。切換 A / B 保留播放位置；B 的鼓保持原調。';$('waveEmpty').hidden=true;peaks=s.peaks||[];document.querySelectorAll('[data-track]').forEach(x=>x.disabled=original&&x.dataset.track!=='original');$('playBtn').disabled=false;$('folderBtn').disabled=false;$('seek').disabled=false;$('trackTitle').textContent=s.title;$('duration').textContent=fmt(s.duration);$('listenHeading').innerHTML='<span class="section-number">03</span> '+(original?'試聽原曲音訊':'試聽你的新版本');$('downloadBtn').textContent=original?'儲存原曲 ↓':'匯出伴奏 ↓';$('downloadBtn').href=`/api/jobs/${jobId}/audio/export?download=true`;$('downloadBtn').classList.remove('disabled');$('downloadBtn').setAttribute('aria-disabled','false');$('downloadBtn').setAttribute('download',s.export);if(original){setMode('url');$('urlInput').value=s.url||$('urlInput').value;$('originalTitle').textContent=s.title;$('originalFormat').textContent=`${s.original_format||'來源格式'} · ${s.preservation||'原曲音訊'}${s.source_cached?' · 重用本機檔案':''}`;$('originalSave').href=$('downloadBtn').href;$('originalSave').setAttribute('download',s.export);$('originalResult').hidden=false;$('originalHint').textContent='原曲已準備好；也可接著選擇模型製作伴奏'}switchTrack(original?'original':s.ab_available?'remixed':'preview');drawWave()}

function updateDownloadButton(kind){
 if(!currentJob||!jobId)return;
 const baseTitle=(currentJob.title||'Aria').replace(/[<>:"/\\|?*]/g,'_').trim()||'Aria';
 if(currentJob.action==='original'){
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/export?download=true`;
  $('downloadBtn').textContent='儲存原曲 ↓';
  $('downloadBtn').setAttribute('download',currentJob.export||`${baseTitle}_原曲`);
  return;
 }
 if(kind==='original'){
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/original?download=true`;
  $('downloadBtn').textContent='匯出原曲 ↓';
  $('downloadBtn').setAttribute('download',`${baseTitle}_原曲.wav`);
 }else if(kind==='instrumental'){
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/instrumental?download=true`;
  $('downloadBtn').textContent='匯出原調伴奏 ↓';
  $('downloadBtn').setAttribute('download',currentJob.export_instrumental||`${baseTitle}_原調伴奏.wav`);
 }else if(kind==='direct'){
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/export_direct?download=true`;
  $('downloadBtn').textContent='匯出 A 整首 ↓';
  $('downloadBtn').setAttribute('download',currentJob.export_direct||currentJob.export);
 }else if(kind==='remixed'){
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/export_remixed?download=true`;
  $('downloadBtn').textContent='匯出 B 分軌 ↓';
  $('downloadBtn').setAttribute('download',currentJob.export_remixed||currentJob.export);
 }else{
  const semi=currentJob.semitones??0;
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/export?download=true`;
  $('downloadBtn').textContent=semi?`匯出轉調伴奏（${signed(semi)} 半音）↓`:'匯出原調伴奏 ↓';
  $('downloadBtn').setAttribute('download',currentJob.export);
 }
}
function switchTrack(kind){const choice=++playbackChoice;updateDownloadButton(kind);const time=audio.currentTime||0;const playing=!audio.paused;track=kind;peaks=currentJob?.waveforms?.[kind]||currentJob?.peaks||[];audio.src=`/api/jobs/${jobId}/audio/${kind}`;audio.onloadedmetadata=()=>{audio.currentTime=Math.min(time,audio.duration||0);$('duration').textContent=fmt(audio.duration);if(playing&&choice===playbackChoice)audio.play().catch(()=>toast('請點播放開始試聽'))};document.querySelectorAll('[data-track]').forEach(x=>{x.classList.toggle('selected',x.dataset.track===kind);x.setAttribute('aria-pressed',String(x.dataset.track===kind))});$('trackMeta').textContent=currentJob?.action==='original'?`原曲音訊 · ${currentJob.original_format} · 未分離／未轉調`:`${labels[kind]} · 44.1 kHz · ${['preview','direct','remixed'].includes(kind)?`${signed(currentJob?.semitones??0)} 半音`:'原始調性'}`;drawWave()}
document.querySelectorAll('[data-track]').forEach(x=>x.onclick=()=>switchTrack(x.dataset.track));
$('playBtn').onclick=()=>{if(audio.paused)audio.play().catch(()=>toast('無法播放，請檢查輸出檔案'));else audio.pause()};audio.onplay=()=>{$('playBtn').textContent='Ⅱ';$('playBtn').setAttribute('aria-label','暫停')};audio.onpause=()=>{$('playBtn').textContent='▶';$('playBtn').setAttribute('aria-label','播放')};audio.ontimeupdate=()=>{$('currentTime').textContent=fmt(audio.currentTime);$('seek').value=audio.duration?audio.currentTime/audio.duration*100:0;drawWave()};audio.onerror=()=>{if(audio.getAttribute('src'))toast('音訊無法載入，請重新整理或開啟輸出資料夾')};$('seek').oninput=()=>{if(audio.duration)audio.currentTime=Number($('seek').value)/100*audio.duration};
function drawWave(){const c=$('waveform'),dpr=window.devicePixelRatio||1,w=c.clientWidth,h=c.clientHeight;if(!w)return;c.width=w*dpr;c.height=h*dpr;const ctx=c.getContext('2d');ctx.scale(dpr,dpr);const count=Math.floor(w/5),position=audio.duration?audio.currentTime/audio.duration:0;for(let i=0;i<count;i++){const p=peaks.length?peaks[Math.floor(i/count*peaks.length)]:.04+.1*Math.pow(Math.sin(i*.17),2)*Math.pow(Math.cos(i*.049),2);const height=Math.max(2,Math.min(.92,peaks.length?p/Math.max(...peaks,.001)*.85:p)*h*.85);ctx.fillStyle=peaks.length?(i/count<=position?'#e1d4f8':'#766888'):'#38313f';ctx.beginPath();ctx.roundRect(i*5,(h-height)/2,2,height,1);ctx.fill()}}
new ResizeObserver(drawWave).observe($('waveform'));
$('cancelBtn').onclick=async()=>{try{$('cancelBtn').disabled=true;await api('/jobs/'+jobId+'/cancel',{method:'POST'});await poll()}catch(e){toast(e.message)}finally{$('cancelBtn').disabled=false}};
$('retryBtn').onclick=async()=>{try{resetPlayer();await api('/jobs/'+jobId+'/retry',{method:'POST'});setBusy(true);await poll()}catch(e){toast(e.message)}};
$('folderBtn').onclick=async()=>{try{await api('/jobs/'+jobId+'/open-folder',{method:'POST'})}catch(e){toast(e.message)}};
$('logBtn').onclick=async()=>{if(!$('logText').hidden){$('logText').hidden=true;return}try{$('logText').textContent=(await api('/jobs/'+jobId+'/log')).text||'記錄準備中';$('logText').hidden=false}catch(e){toast(e.message)}};
$('settingsBtn').onclick=()=>$('settings').showModal();$('closeSettings').onclick=()=>$('settings').close();$('settings').onclick=e=>{if(e.target===$('settings')){const r=$('settings').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('settings').close()}};
$('reduceMotion').checked=localStorage.getItem('aria-reduce-motion')==='true';function motion(){document.body.classList.toggle('reduce-motion',$('reduceMotion').checked);localStorage.setItem('aria-reduce-motion',$('reduceMotion').checked)}motion();$('reduceMotion').onchange=motion;
async function history(){try{const rows=await api('/jobs');$('historySection').hidden=false;$('historyList').replaceChildren();$('historyNav').classList.add('active');$('workspaceNav').classList.remove('active');if(!rows.length){const p=document.createElement('p');p.textContent='還沒有製作記錄。完成第一首伴奏，就會出現在這裡。';p.className='source-note';$('historyList').append(p)}for(const row of rows){const b=document.createElement('button');b.className='history-card';const left=document.createElement('div'),title=document.createElement('strong'),meta=document.createElement('small'),right=document.createElement('span');title.textContent=row.title;meta.textContent=row.action==='original'?`${new Date(row.created*1000).toLocaleString('zh-TW')} · 原曲下載 · ${row.original_format||'來源音訊格式'}`:`${new Date(row.created*1000).toLocaleString('zh-TW')} · ${signed(row.semitones)} 半音 · ${row.format.toUpperCase()} · ${row.model||'UVR-MDX-NET-Inst_HQ_3.onnx'} · ${row.pitch_mode==='stems'?'分軌 · SCNet XL IHF · 鼓不轉調':'整首 R3'}`;right.textContent={complete:'試聽版本 ↗',failed:'查看失敗原因',cancelled:'已取消',running:'處理中'}[row.state]||row.stage;left.append(title,meta);b.append(left,right);b.onclick=async()=>{if(busy&&jobId!==row.id)return toast('請先完成或取消目前的製作');clearTimeout(pollTimer);jobId=row.id;if(row.action!=='original'){setPitch(row.semitones);$('stemMode').checked=row.pitch_mode==='stems';stemInfo();$('format').value=row.format;if(row.model){$('model').value=row.model;modelInfo()}}resetPlayer();await poll();$('jobPanel').scrollIntoView({block:'start',behavior:'smooth'})};$('historyList').append(b)}$('historySection').scrollIntoView({block:'start',behavior:'smooth'})}catch(e){toast(e.message)}}
$('historyNav').onclick=history;function workspace(){$('historySection').hidden=true;$('workspaceNav').classList.add('active');$('historyNav').classList.remove('active');window.scrollTo({top:0,behavior:'smooth'})}$('workspaceNav').onclick=workspace;$('closeHistory').onclick=workspace;
document.addEventListener('keydown',e=>{if(e.code==='Space'&&!['INPUT','TEXTAREA','SELECT','BUTTON','A'].includes(document.activeElement.tagName)&&!$('settings').open&&!$('playBtn').disabled){e.preventDefault();$('playBtn').click()}});
(async()=>{try{const c=await api('/config');token=c.token;if(c.repo_url)repoUrl=c.repo_url;modelCatalog=c.models||[];instrumentReady=!!c.instrument_model?.ready;$('stemReady').textContent=instrumentReady?'● SCNet XL IHF 已就緒':'⚠ 找不到樂器模型，請先至 GitHub 下載 SCNet XL IHF 放入 models/scnet_xl_ihf/';const saved=localStorage.getItem('aria-model');if(modelCatalog.some(m=>m.id===saved))$('model').value=saved;modelInfo();const anyReady=modelCatalog.some(m=>m.ready);$('engineStatus').textContent=anyReady&&c.rubberband_ready?'本機引擎已就緒 · '+(c.hardware?.label||'CPU'):(!anyReady?'找不到模型（請至 GitHub 下載）':'引擎尚未準備好');if(c.hardware?.mode!=='cuda'){const msg=c.hardware?.reason||'未偵測到受支援的 NVIDIA 獨立顯卡（AMD／Intel 顯卡目前不支援 GPU 加速），將自動改用 CPU 進行分離。';$('hardwareNotice').textContent=msg;$('hardwareNotice').hidden=false;$('engineStatus').title=msg}else{$('hardwareNotice').hidden=true}$('outputPath').textContent=c.output_dir;const rows=await api('/jobs');const active=rows.find(x=>['running','starting'].includes(x.state));if(active){jobId=active.id;poll()}else if(rows[0]?.state==='complete'){jobId=rows[0].id;poll()}}catch(e){$('engineStatus').textContent='服務未連線';toast(e.message)}setPitch(0);drawWave()})();

$('compactHistory').onclick=history;$('compactSettings').onclick=()=>$('settings').showModal();

$('originalBtn').onclick=async()=>{const url=$('urlInput').value.trim();if(!url)return toast('請先貼上歌曲網址');try{setBusy(true);const j=await api('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,action:'original'})});resetPlayer();$('trackTitle').textContent='原曲下載中';jobId=j.id;$('jobPanel').hidden=false;$('logText').hidden=true;await poll()}catch(e){setBusy(false);toast(e.message)}};


// All audition sources share one playback lane, including A/B and original.
document.addEventListener('play',event=>{
 if(event.target.tagName==='AUDIO'){playbackChoice++;document.querySelectorAll('audio').forEach(a=>{if(a!==event.target)a.pause()})}
},true);
function clearStems(){
 document.querySelectorAll('#stemTracks audio').forEach(a=>{a.pause();a.removeAttribute('src');a.load()});
 $('stemTracks').replaceChildren();$('stemsPanel').hidden=true;$('stemsDownload').removeAttribute('href');
}
function renderStems(s){
 clearStems();
 if(s.state!=='complete'||s.pitch_mode!=='stems'||!s.stem_tracks?.length)return;
 $('stemsPanel').hidden=false;
 $('stemsSummary').textContent=`${s.stem_tracks.length} 個音軌 · ${signed(s.semitones)} 半音 · 鼓保持原調`;
 $('stemsDownload').hidden=!s.stems_zip_available;
 if(s.stems_zip_available)$('stemsDownload').href=`/api/jobs/${s.id}/stems/all?download=true`;
 $('stemsMissing').hidden=s.stem_tracks.length===4;
 for(const stem of s.stem_tracks){
  const row=document.createElement('article');row.className='stem-track';row.dataset.stem=stem.id;
  const heading=document.createElement('div');heading.className='stem-track-heading';
  const icon=document.createElement('span');icon.className='stem-symbol';icon.textContent={drums:'◉',bass:'≋',other:'✦',vocals:'∿'}[stem.id];
  const title=document.createElement('div');const name=document.createElement('h3');name.textContent=stem.label;
  const detail=document.createElement('p');detail.textContent=stem.id==='drums'?'原調 · 保留節奏':`${signed(stem.semitones)} 半音`+(stem.id==='other'?' · 含混回所需的剩餘聲音':'');title.append(name,detail);
  const save=document.createElement('a');save.className='stem-save';save.href=`/api/jobs/${s.id}/stems/${stem.id}?download=true`;save.download=stem.filename;save.textContent='下載 WAV ↓';save.setAttribute('aria-label',`下載${stem.label} WAV`);heading.append(icon,title,save);
  const player=document.createElement('audio');player.preload='metadata';player.src=`/api/jobs/${s.id}/stems/${stem.id}`;
  const controls=document.createElement('div');controls.className='stem-controls';
  const play=document.createElement('button');play.className='play-button';play.textContent='▶';play.setAttribute('aria-label',`播放${stem.label}`);
  const seek=document.createElement('input');seek.type='range';seek.min=0;seek.max=100;seek.step=.1;seek.value=0;seek.disabled=true;seek.setAttribute('aria-label',`${stem.label}播放位置`);
  const time=document.createElement('span');time.className='stem-time';time.textContent='0:00 / '+fmt(s.duration);
  const message=document.createElement('p');message.className='stem-error';message.hidden=true;message.setAttribute('role','status');
  play.onclick=()=>{if(player.paused)player.play().catch(()=>toast('音軌無法播放，請重新載入此製作記錄'));else player.pause()};
  player.onplay=()=>{play.textContent='Ⅱ';play.setAttribute('aria-label',`暫停${stem.label}`);row.classList.add('playing')};
  player.onpause=()=>{play.textContent='▶';play.setAttribute('aria-label',`播放${stem.label}`);row.classList.remove('playing')};
  player.onloadedmetadata=()=>{seek.disabled=false;time.textContent='0:00 / '+fmt(player.duration)};
  player.ontimeupdate=()=>{seek.value=player.duration?player.currentTime/player.duration*100:0;time.textContent=fmt(player.currentTime)+' / '+fmt(player.duration)};
  seek.oninput=()=>{if(Number.isFinite(player.duration))player.currentTime=Number(seek.value)/100*player.duration};
  player.onerror=()=>{play.disabled=true;seek.disabled=true;save.removeAttribute('href');message.hidden=false;message.textContent='音軌無法載入，請重新開啟此製作記錄。'};
  controls.append(play,seek,time);row.append(heading,controls,player,message);$('stemTracks').append(row);
 }
}
