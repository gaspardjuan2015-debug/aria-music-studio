const $=id=>document.getElementById(id);
let token='',repoUrl='https://github.com/gaspardjuan2015-debug/aria-music-studio',source=null,mode='file',jobId=null,currentJob=null,busy=false,uploading=false,pitch=0,track='preview',pollTimer=null,peaks=[];
let step=1,stepTimers=[],viewExitTimer=null,autoAdvancing=false,wasRunningJob=false;
const audio=$('audio');
let playbackChoice=0;
let modelCatalog=[];
let instrumentReady=false;
const labels={original:'原曲',instrumental:'原調伴奏',preview:'轉調伴奏',direct:'A · 整首轉調',remixed:'B · 相消保鼓'};

/* ---------- Toast / API / Format Helpers ---------- */
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,6000)}
async function api(path,options={}){const r=await fetch('/api'+path,{...options,headers:{'X-Aria-Token':token,...options.headers}});if(!r.ok){let e;try{e=await r.json()}catch{e={detail:'無法連線，請確認本機服務仍在運行'}}throw Error(typeof e.detail==='string'?e.detail:'請檢查輸入資料')}return r.json()}
function fmt(s){s=Math.max(0,Math.floor(s||0));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
function signed(n){return n>0?'＋'+n:String(n).replace('-','−')}

/* ---------- Damped Sliding Pill Thumb Engine ---------- */
function moveThumb(group,{instant=false}={}){
  if(!group)return;
  let thumb=group.querySelector('.seg-thumb');
  if(!thumb){thumb=document.createElement('span');thumb.className='seg-thumb';thumb.setAttribute('aria-hidden','true');group.prepend(thumb)}
  const sel=group.querySelector('button.sel,button.selected');
  if(!sel||sel.hidden||sel.offsetWidth===0){
    thumb.style.opacity='0';
    thumb.style.transform=`translate3d(${thumb.dataset.x||'0'}px,0,0) scale(.92)`;
    return;
  }
  const x=sel.offsetLeft,w=sel.offsetWidth;
  if(instant)thumb.style.transition='none';
  thumb.style.width=`${w}px`;
  thumb.style.transform=`translate3d(${x}px,0,0) scale(1)`;
  thumb.style.opacity='1';
  thumb.dataset.x=String(x);
  if(instant){void thumb.offsetWidth;thumb.style.transition=''}
}
window.addEventListener('resize',()=>{document.querySelectorAll('.seg-group').forEach(g=>moveThumb(g,{instant:true}))});

/* ---------- Sequential Stepper + Fast-Exit Horizontal View Stack ---------- */
const fills=['0%','33.33%','66.66%','100%'];
const miniOrbHtml=n=>`<div class="mini-halo" aria-hidden="true"></div><div class="mini-shell"><div class="mini-layer ml1" aria-hidden="true"></div><div class="mini-layer ml2" aria-hidden="true"></div><div class="mini-layer ml3" aria-hidden="true"></div><span class="mini-num">0${n}</span></div>`;
function clearStepTimers(){stepTimers.forEach(t=>clearTimeout(t));stepTimers=[]}

function closeHistoryView(){
  $('historySection').hidden=true;
  $('stepperWrap').hidden=false;
  $('viewStack').hidden=false;
  $('workspaceNav').classList.add('active');
  $('historyNav').classList.remove('active');
}

function setStep(next,{force=false,instant=false}={}){
  closeAllSelects();
  closeHistoryView();
  if(next===step&&!force)return;
  clearStepTimers();
  clearTimeout(viewExitTimer);viewExitTimer=null;

  const prev=step;
  const forward=next>prev;
  const dist=Math.abs(next-prev);
  step=next;

  const views=Array.from(document.querySelectorAll('.view'));
  const prevEl=views[prev-1];
  const nextEl=views[next-1];

  const mountNext=()=>{
    views.forEach(v=>{if(v!==nextEl)v.className='view'});
    if(nextEl){
      nextEl.className='view active';
      if(!instant){
        void nextEl.offsetWidth;
        nextEl.classList.add(forward?'enter-from-right':'enter-from-left');
      }
    }
    if(step===1)moveThumb($('srcTabs'),{instant:true});
    if(step===2){updateChosenSong();moveThumb($('presetTabs'),{instant:true})}
    if(step===4){moveThumb($('trackTabs'),{instant:true});drawWave()}
  };

  if(!instant&&prevEl&&prevEl!==nextEl){
    views.forEach(v=>{if(v!==prevEl)v.className='view'});
    prevEl.className=`view leaving ${forward?'exit-left':'exit-right'}`;
    viewExitTimer=setTimeout(mountNext,130);
  }else{
    mountNext();
  }

  const lineDur=instant||dist===0?0:(dist===1?380:Math.min(560,290+dist*95));
  const fillEl=$('stepFill');
  fillEl.style.transitionDuration=`${lineDur}ms`;
  fillEl.style.width=fills[next-1];

  const stepEls=Array.from(document.querySelectorAll('.stepper .step'));
  const setNodeDone=(el,pop)=>{el.classList.remove('active');el.classList.add('done');const node=el.querySelector('.node');node.className=pop?'node done pop-done':'node done';node.textContent='✓'};
  const setNodeIdle=(el,n)=>{el.classList.remove('active','done');const node=el.querySelector('.node');node.className='node';node.textContent=`0${n}`};

  if(instant){
    stepEls.forEach((el,idx)=>{
      const n=idx+1;
      if(n<next)setNodeDone(el,false);
      else if(n===next){el.classList.remove('done');el.classList.add('active');const node=el.querySelector('.node');node.className='node aurora';node.innerHTML=miniOrbHtml(n)}
      else setNodeIdle(el,n);
    });
    return;
  }

  stepEls.forEach((el,idx)=>{
    const n=idx+1;
    if(forward){
      if(n<prev)setNodeDone(el,false);
      else if(n===prev)setNodeDone(el,true);
      else setNodeIdle(el,n);
    }else{
      if(n<next)setNodeDone(el,false);
      else setNodeIdle(el,n);
    }
  });
  if(forward&&dist>1){
    for(let mid=prev+1;mid<next;mid++){
      const frac=(mid-prev)/dist;
      stepTimers.push(setTimeout(()=>setNodeDone(stepEls[mid-1],true),Math.round(lineDur*frac*0.92)));
    }
  }
  stepTimers.push(setTimeout(()=>{
    const target=stepEls[next-1];
    target.classList.remove('done');
    target.classList.add('active');
    const node=target.querySelector('.node');
    node.className='node aurora bloom';
    node.innerHTML=miniOrbHtml(next);
  },Math.max(0,lineDur-24)));
}

document.querySelectorAll('[data-goto]').forEach(el=>{
  el.onclick=()=>{
    const n=Number(el.dataset.goto);
    if(n===2&&!busy)updateChosenSong();
    setStep(n);
  };
});

function updateChosenSong(){
  if(mode==='file'&&source){
    $('chosenSongName').textContent=source.title||$('fileTitle').textContent||'本機音檔';
    $('chosenSongMeta').textContent=`· ${(source.bytes/1024/1024).toFixed(1)} MB · 本機音訊`;
  }else if(mode==='url'&&$('urlInput').value.trim()){
    const u=$('urlInput').value.trim();
    $('chosenSongName').textContent=u.length>46?u.slice(0,46)+'…':u;
    $('chosenSongMeta').textContent='· 公開網址音源';
  }else{
    $('chosenSongName').textContent='尚未選擇歌曲';
    $('chosenSongMeta').textContent='· 請先於步驟 01 匯入音檔或貼上網址';
  }
}

/* ---------- Custom Architectural Animated Dropdowns ---------- */
const cselects=Array.from(document.querySelectorAll('.cselect'));
function closeAllSelects(except=null){
  cselects.forEach(cs=>{if(cs===except)return;cs.classList.remove('open');cs.querySelector('.cselect-btn').setAttribute('aria-expanded','false')});
}
function syncCSelect(selId){
  const cs=document.querySelector(`.cselect[data-for="${selId}"]`);
  if(!cs)return;
  const sel=$(selId);
  const opt=sel.options[Math.max(0,sel.selectedIndex)];
  if(opt)cs.querySelector('.cselect-label').textContent=opt.textContent;
  cs.querySelectorAll('.cselect-opt').forEach((b,i)=>b.setAttribute('aria-selected',String(i===sel.selectedIndex)));
}
cselects.forEach(cs=>{
  const sel=$(cs.dataset.for),btn=cs.querySelector('.cselect-btn'),menu=cs.querySelector('.cselect-menu');
  let kbIdx=Math.max(0,sel.selectedIndex);
  const renderOpts=()=>{
    const opts=Array.from(sel.options);
    menu.innerHTML='';
    opts.forEach((opt,i)=>{
      const li=document.createElement('li');li.role='option';
      const b=document.createElement('button');b.type='button';
      b.className='cselect-opt'+(i===kbIdx?' kb':'');
      b.setAttribute('aria-selected',String(i===sel.selectedIndex));
      const t=document.createElement('span');t.textContent=opt.textContent;
      const ck=document.createElement('span');ck.className='opt-check';ck.textContent='✓';
      b.append(t,ck);
      b.onclick=e=>{
        e.stopPropagation();
        sel.selectedIndex=i;kbIdx=i;
        sel.dispatchEvent(new Event('change'));
        syncCSelect(sel.id);
        closeAllSelects();
      };
      b.onmouseenter=()=>{kbIdx=i;menu.querySelectorAll('.cselect-opt').forEach((el,j)=>el.classList.toggle('kb',j===i))};
      li.appendChild(b);menu.appendChild(li);
    });
  };
  renderOpts();
  cs._renderOpts=renderOpts;
  btn.onclick=e=>{
    e.stopPropagation();
    if(sel.disabled)return;
    const willOpen=!cs.classList.contains('open');
    closeAllSelects(cs);
    if(willOpen){kbIdx=Math.max(0,sel.selectedIndex);renderOpts();cs.classList.add('open');btn.setAttribute('aria-expanded','true')}
    else{cs.classList.remove('open');btn.setAttribute('aria-expanded','false')}
  };
  btn.onkeydown=e=>{
    const opts=Array.from(sel.options);
    if(!opts.length)return;
    if(e.key==='Escape'){closeAllSelects();return}
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();
      if(!cs.classList.contains('open')){btn.click();return}
      kbIdx=(kbIdx+(e.key==='ArrowDown'?1:-1)+opts.length)%opts.length;
      menu.querySelectorAll('.cselect-opt').forEach((el,j)=>el.classList.toggle('kb',j===kbIdx));
    }else if((e.key==='Enter'||e.key===' ')&&cs.classList.contains('open')){
      e.preventDefault();menu.querySelectorAll('.cselect-opt')[kbIdx]?.click();
    }
  };
});
document.addEventListener('click',()=>closeAllSelects());

/* ---------- Model / Stem / Pitch / Mode Controls ---------- */
function rebuildModelSelect(models,preferredId=''){
  modelCatalog=Array.isArray(models)?models:[];
  const sel=$('model');
  const prev=preferredId||sel.value||localStorage.getItem('aria-model')||'';
  sel.innerHTML='';
  if(!modelCatalog.length){
    const opt=document.createElement('option');
    opt.value='';opt.textContent='尚未偵測到模型（請於引擎設定下載或指定資料夾）';
    sel.appendChild(opt);
  }else{
    for(const m of modelCatalog){
      const opt=document.createElement('option');
      opt.value=m.id;
      const badge=m.ready?'':'（未安裝）';
      const srcTag=m.source==='custom'?' · 自訂':'';
      opt.textContent=`${m.label}${srcTag}${badge}`;
      sel.appendChild(opt);
    }
    if(modelCatalog.some(m=>m.id===prev))sel.value=prev;
    else{
      const firstReady=modelCatalog.find(m=>m.ready);
      sel.value=firstReady?firstReady.id:modelCatalog[0].id;
    }
  }
  const cs=document.querySelector('.cselect[data-for="model"]');
  if(cs&&cs._renderOpts)cs._renderOpts();
  modelInfo();
}
function modelInfo(){
  const m=modelCatalog.find(x=>x.id===$('model').value);
  $('modelDetail').textContent=$('model').value||'—';
  $('modelDescription').textContent=m?.ready?(m?.description||''):`找不到此模型檔案，請於「引擎設定」直接下載推薦模型，或放入 models/ 資料夾。`;
  $('modelReady').textContent=m?.ready?'● 已就緒':'⚠ 找不到模型';
  syncCSelect('model');
  if($('model').value)localStorage.setItem('aria-model',$('model').value);
}
$('model').onchange=modelInfo;
$('format').onchange=()=>syncCSelect('format');

function stemInfo(){
  $('stemDetail').hidden=!$('stemMode').checked;
  $('stemHint').textContent=$('stemMode').checked?'開啟：SCNet 抓鼓 → 原伴奏相消無鼓一次轉調 → 加回原調鼓':'關閉：整首 R3 高品質轉調';
}
$('stemMode').onchange=stemInfo;stemInfo();

function setPitch(n){
  pitch=Math.max(-12,Math.min(12,Number(n)));
  $('pitch').value=pitch;
  const pv=$('pitchValue');
  pv.textContent=signed(pitch);
  pv.classList.remove('pop');void pv.offsetWidth;pv.classList.add('pop');
  clearTimeout(setPitch.t);setPitch.t=setTimeout(()=>pv.classList.remove('pop'),160);
  $('pitch').setAttribute('aria-valuetext',pitch===0?'原調':`${pitch>0?'升':'降'} ${Math.abs(pitch)} 個半音`);
  document.querySelectorAll('[data-pitch]').forEach(x=>{const on=Number(x.dataset.pitch)===pitch;x.classList.toggle('selected',on);x.classList.toggle('sel',on)});
  moveThumb($('presetTabs'));
  $('minus').disabled=busy||pitch===-12;
  $('plus').disabled=busy||pitch===12;
}
$('pitch').oninput=e=>setPitch(e.target.value);
$('minus').onclick=()=>setPitch(pitch-1);
$('plus').onclick=()=>setPitch(pitch+1);
$('resetPitch').onclick=()=>setPitch(0);
document.querySelectorAll('[data-pitch]').forEach(x=>x.onclick=()=>setPitch(x.dataset.pitch));

function setMode(m,{animate=true}={}){
  if(mode===m&&!animate)return;
  mode=m;
  $('filePane').hidden=m!=='file';
  $('urlPane').hidden=m!=='url';
  if(animate){
    const pane=m==='file'?$('filePane'):$('urlPane');
    pane.classList.remove('pane-in-left','pane-in-right');
    void pane.offsetWidth;
    pane.classList.add(m==='file'?'pane-in-left':'pane-in-right');
  }
  for(const v of ['file','url']){
    $(v+'Tab').classList.toggle('selected',m===v);
    $(v+'Tab').classList.toggle('sel',m===v);
    $(v+'Tab').setAttribute('aria-selected',String(m===v));
  }
  moveThumb($('srcTabs'));
}
$('fileTab').onclick=()=>setMode('file');
$('urlTab').onclick=()=>setMode('url');
[$('fileTab'),$('urlTab')].forEach(x=>x.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();setMode(mode==='file'?'url':'file');$(mode+'Tab').focus()}});

function setBusy(b){
  busy=b;
  ['startBtn','originalBtn','urlNextBtn','toStep2','fileTab','urlTab','dropzone','urlInput','pitch','format','model','stemMode','resetPitch'].forEach(id=>{if($(id))$(id).disabled=b});
  document.querySelectorAll('.cselect-btn').forEach(btn=>btn.disabled=b);
  if(b)closeAllSelects();
  document.querySelectorAll('[data-pitch]').forEach(x=>x.disabled=b);
  setPitch(pitch);
  const sb=$('startBtn').querySelector('span');
  if(sb)sb.textContent=b?'正在製作伴奏…':'製作我的伴奏';
}

/* ---------- Step 01 Upload & Navigation ---------- */
function upload(file){
  if(!file||busy||uploading)return;
  if(file.size>500*1024*1024)return toast('檔案上限為 500 MB');
  uploading=true;source=null;$('startBtn').disabled=true;
  $('dropzone').classList.remove('loaded');$('dropPlus').textContent='…';
  $('fileTitle').textContent=file.name;$('fileDescription').textContent='匯入中…';
  const form=new FormData();form.append('file',file);
  const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload');xhr.setRequestHeader('X-Aria-Token',token);
  xhr.upload.onprogress=e=>{$('fileDescription').textContent=e.lengthComputable?`正在匯入 ${Math.round(e.loaded/e.total*100)}%`:'正在匯入…'};
  xhr.onload=()=>{
    uploading=false;$('startBtn').disabled=false;
    let r;try{r=JSON.parse(xhr.responseText)}catch{r={detail:'匯入失敗'}}
    if(xhr.status>=200&&xhr.status<300){
      source=r;
      $('dropzone').classList.add('loaded');$('dropPlus').textContent='✓';
      $('fileDescription').textContent=`已匯入 · ${(r.bytes/1024/1024).toFixed(1)} MB · 點一下更換`;
      $('sourceFoot').textContent='音訊已保存在本機，點下一步設定調性';
      updateChosenSong();
    }else{
      $('dropPlus').textContent='＋';
      $('fileDescription').textContent='匯入失敗，請重新選擇';
      toast(r.detail);
    }
  };
  xhr.onerror=()=>{uploading=false;$('startBtn').disabled=false;$('dropPlus').textContent='＋';$('fileDescription').textContent='連線中斷，請重新選擇';toast('無法連線至本機服務')};
  xhr.send(form);
}
$('dropzone').onclick=()=>$('fileInput').click();
$('fileInput').onchange=e=>{upload(e.target.files[0]);e.target.value=''};
for(const event of ['dragenter','dragover'])$('dropzone').addEventListener(event,e=>{e.preventDefault();if(!busy)$('dropzone').classList.add('dragging')});
for(const event of ['dragleave','drop'])$('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('dragging')});
$('dropzone').addEventListener('drop',e=>upload(e.dataTransfer.files[0]));
window.addEventListener('dragover',e=>e.preventDefault());
window.addEventListener('drop',e=>e.preventDefault());

$('toStep2').onclick=()=>{
  if(uploading)return toast('音檔匯入中，請稍候');
  if(mode==='file'&&!source)return toast('先選擇或拖入一首歌曲');
  if(mode==='url'&&!$('urlInput').value.trim())return toast('請先貼上歌曲網址');
  updateChosenSong();setStep(2);
};
$('urlNextBtn').onclick=()=>{
  if(!$('urlInput').value.trim())return toast('請先貼上歌曲網址');
  updateChosenSong();setStep(2);
};

/* ---------- Start / Cancel / Retry / Original Download ---------- */
$('startBtn').onclick=async()=>{
  if(uploading)return;
  if(mode==='file'&&!source)return toast('先選擇或拖入一首歌曲');
  if(mode==='url'&&!$('urlInput').value.trim())return toast('請先貼上歌曲網址');
  const chosen=modelCatalog.find(x=>x.id===$('model').value);
  if(chosen&&!chosen.ready)return toast(`找不到模型（${chosen.id}），請先至 GitHub 下載對應模型放入 models/`);
  if($('stemMode').checked&&!instrumentReady)return toast('找不到樂器分軌模型（SCNet XL IHF），請先至 GitHub 下載放入 models/scnet_xl_ihf/ 或關閉實驗開關');
  try{
    setBusy(true);
    const j=await api('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source_id:mode==='file'?source.source_id:null,url:mode==='url'?$('urlInput').value.trim():'',semitones:pitch,format:$('format').value,model:$('model').value,pitch_mode:$('stemMode').checked?'stems':'direct'})});
    audio.pause();resetPlayer();jobId=j.id;wasRunningJob=true;autoAdvancing=false;
    $('logCollapse').classList.remove('open');$('logBtn').setAttribute('aria-expanded','false');$('logBtn').textContent='查看工作記錄';
    $('toStep4Btn').hidden=true;
    setStep(3);
    await poll();
  }catch(e){setBusy(false);toast(e.message)}
};

$('originalBtn').onclick=async()=>{
  const url=$('urlInput').value.trim();
  if(!url)return toast('請先貼上歌曲網址');
  try{
    setBusy(true);
    const j=await api('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,action:'original'})});
    resetPlayer();$('trackTitle').textContent='原曲下載中';jobId=j.id;wasRunningJob=true;autoAdvancing=false;
    $('logCollapse').classList.remove('open');$('logBtn').setAttribute('aria-expanded','false');$('logBtn').textContent='查看工作記錄';
    $('toStep4Btn').hidden=true;
    setStep(3);
    await poll();
  }catch(e){setBusy(false);toast(e.message)}
};

function resetPlayer(){
  playbackChoice++;clearStems();audio.onloadedmetadata=null;
  $('abHint').hidden=true;
  document.querySelectorAll('[data-track=direct],[data-track=remixed]').forEach(x=>x.hidden=true);
  document.querySelector('[data-track=preview]').hidden=false;
  $('originalResult').hidden=true;
  audio.pause();audio.removeAttribute('src');audio.load();
  $('waveEmpty').hidden=false;$('playBtn').disabled=true;$('folderBtn').disabled=true;$('seek').disabled=true;
  $('downloadBtn').classList.add('disabled');$('downloadBtn').setAttribute('aria-disabled','true');$('downloadBtn').removeAttribute('href');
  document.querySelectorAll('[data-track]').forEach(x=>x.disabled=true);
  $('trackTitle').textContent='伴奏製作中';$('trackMeta').textContent='完成後即可試聽';
  $('duration').textContent='0:00';$('currentTime').textContent='0:00';
  peaks=[];drawWave();
}

async function poll(){
  clearTimeout(pollTimer);if(!jobId)return;
  const requestedJob=jobId;
  try{
    const s=await api('/jobs/'+requestedJob);
    if(jobId!==requestedJob)return;
    currentJob=s;renderJob(s);
    if(['running','starting'].includes(s.state)){
      wasRunningJob=true;
      pollTimer=setTimeout(poll,1000);
    }else{
      setBusy(false);
      if(s.state==='complete'){
        loadResult(s);
        $('toStep4Btn').hidden=false;
        if(wasRunningJob&&step===3&&!autoAdvancing){
          autoAdvancing=true;wasRunningJob=false;
          setTimeout(()=>{autoAdvancing=false;if(step===3&&currentJob?.state==='complete')setStep(4)},460);
        }
      }
    }
  }catch(e){
    $('jobStatus').textContent='暫時無法連線，正在重新連線…';
    pollTimer=setTimeout(poll,3000);
  }
}

function renderJob(s){
  const running=['running','starting'].includes(s.state);
  setBusy(running);
  if(running&&s.action!=='original'&&s.semitones!=null){
    setPitch(s.semitones);
    $('stemMode').checked=s.pitch_mode==='stems';stemInfo();
    $('format').value=s.format||'wav';syncCSelect('format');
    if(s.model){$('model').value=s.model;modelInfo()}
    if(s.url){setMode('url',{animate:false});$('urlInput').value=s.url}
    else if(s.source_id){source={source_id:s.source_id,title:s.title,bytes:s.bytes||0};setMode('file',{animate:false});$('fileTitle').textContent=s.title;$('fileDescription').textContent='已匯入 · 點一下更換'}
    updateChosenSong();
  }
  $('jobEyebrow').textContent=s.state==='complete'?'READY TO PLAY':s.state==='failed'?'LET’S TRY AGAIN':s.state==='cancelled'?'CANCELLED':'IN THE MAKING';
  $('jobTitle').textContent=s.title||'伴奏製作';
  $('jobModel').textContent=s.action==='original'?'原曲音訊 · 未分離／未轉調':s.model?'本次模型 · '+s.model+(s.engine?' · '+s.engine:'')+(s.mdx_segment_size?' · Segment '+s.mdx_segment_size+' / '+s.mdx_overlap_mode:'')+(s.fallback_reason?' · 已改用 CPU':''):'';
  $('steps').hidden=s.action==='original';
  if(s.action!=='original')$('jobModel').textContent+=' · R3 高品質'+(s.pitch_mode==='stems'?' · SCNet XL IHF · 反向相消保鼓'+(s.instrument_compute?' · 樂器 '+s.instrument_compute.toUpperCase():''):' · 整首轉調');
  document.querySelectorAll('#steps span')[2].textContent=s.pitch_mode==='stems'?'03 抓鼓／相消轉調／混回':'03 保速轉調';
  $('originalBtn').firstElementChild.textContent=s.action==='original'&&running?'下載中…':'下載原曲（不去人聲）';
  if(s.action==='original'){$('originalHint').textContent=s.stage||'準備下載';if(running)$('startBtn').firstElementChild.textContent='原曲下載中…'}
  $('jobStatus').textContent=(s.stage||'準備中')+(s.progress!=null&&running?` · ${Math.round(s.progress)}%`:'');
  $('jobPct').textContent=s.state==='complete'?'100%':s.state==='failed'?'!':s.state==='cancelled'?'—':(s.progress!=null?`${Math.round(s.progress)}%`:'···');
  $('elapsed').textContent=s.elapsed?`完成耗時 ${fmt(s.elapsed)}`:s.started&&running?`已用 ${fmt(Date.now()/1000-s.started)}`:'';
  $('cancelBtn').hidden=!running;
  $('retryBtn').hidden=!['failed','cancelled'].includes(s.state);
  $('toStep4Btn').hidden=s.state!=='complete';
  $('progressBar').classList.toggle('indeterminate',running&&s.progress==null);
  $('progressBar').style.width=s.state==='complete'?'100%':(s.progress||0)+'%';
  document.querySelectorAll('#steps span').forEach((x,i)=>{x.classList.toggle('active',i===s.step&&running);x.classList.toggle('done',i<s.step||s.state==='complete')});
  $('jobError').hidden=s.state!=='failed';$('jobError').textContent=s.error||'';
  if(s.state==='cancelled')$('jobStatus').textContent='製作已停止。你可以重新嘗試，或匯入另一首歌曲。';
}

function loadResult(s){
  renderStems(s);
  const original=s.action==='original';
  $('abHint').hidden=!s.ab_available;
  document.querySelector('[data-track=preview]').hidden=!!s.ab_available;
  document.querySelectorAll('[data-track=direct],[data-track=remixed]').forEach(x=>x.hidden=!s.ab_available);
  if(s.zero_bypass)$('abHint').textContent='0 半音：A / B 均保留原調伴奏，已略過樂器分離與轉調。';
  else if(s.zero_pitch)$('abHint').textContent='0 半音：已保留原調伴奏（無須轉調）。';
  else if(s.drum_mix_method==='phase_cancellation')$('abHint').textContent='同一份原調伴奏 · 同一半音 · 共用峰值保護增益。B 版以「原伴奏 − 鼓」反向相消只轉調一次，再混回原調鼓。';
  else $('abHint').textContent='同一份原調伴奏 · 同一半音 · 共用峰值保護增益。切換 A / B 保留播放位置；B 的鼓保持原調。';
  $('waveEmpty').hidden=true;peaks=s.peaks||[];
  document.querySelectorAll('[data-track]').forEach(x=>x.disabled=original&&x.dataset.track!=='original');
  $('playBtn').disabled=false;$('folderBtn').disabled=false;$('seek').disabled=false;
  $('trackTitle').textContent=s.title;$('duration').textContent=fmt(s.duration);
  $('listenHeading').textContent=s.title||(original?'試聽原曲音訊':'試聽你的新版本');
  $('downloadLabel').textContent=original?'儲存原曲':'匯出伴奏';
  $('downloadBtn').href=`/api/jobs/${jobId}/audio/export?download=true`;
  $('downloadBtn').classList.remove('disabled');$('downloadBtn').setAttribute('aria-disabled','false');$('downloadBtn').setAttribute('download',s.export);
  if(original){
    setMode('url',{animate:false});$('urlInput').value=s.url||$('urlInput').value;
    $('originalTitle').textContent=s.title;
    $('originalFormat').textContent=`${s.original_format||'來源格式'} · ${s.preservation||'原曲音訊'}${s.source_cached?' · 重用本機檔案':''}`;
    $('originalSave').href=$('downloadBtn').href;$('originalSave').setAttribute('download',s.export);
    $('originalResult').hidden=false;$('originalHint').textContent='原曲已準備好；也可接著選擇模型製作伴奏';
  }
  switchTrack(original?'original':s.ab_available?'remixed':'preview');
  moveThumb($('trackTabs'),{instant:true});
  drawWave();
}

function updateDownloadButton(kind){
  if(!currentJob||!jobId)return;
  const baseTitle=(currentJob.title||'Aria').replace(/[<>:"/\\|?*]/g,'_').trim()||'Aria';
  const lbl=$('downloadLabel');
  if(currentJob.action==='original'){
    $('downloadBtn').href=`/api/jobs/${jobId}/audio/export?download=true`;
    if(lbl)lbl.textContent='儲存原曲';
    $('downloadBtn').setAttribute('download',currentJob.export||`${baseTitle}_原曲`);
    return;
  }
  if(kind==='original'){
    $('downloadBtn').href=`/api/jobs/${jobId}/audio/original?download=true`;
    if(lbl)lbl.textContent='匯出原曲';
    $('downloadBtn').setAttribute('download',`${baseTitle}_原曲.wav`);
  }else if(kind==='instrumental'){
    $('downloadBtn').href=`/api/jobs/${jobId}/audio/instrumental?download=true`;
    if(lbl)lbl.textContent='匯出原調伴奏';
    $('downloadBtn').setAttribute('download',currentJob.export_instrumental||`${baseTitle}_原調伴奏.wav`);
  }else if(kind==='direct'){
    $('downloadBtn').href=`/api/jobs/${jobId}/audio/export_direct?download=true`;
    if(lbl)lbl.textContent='匯出 A 整首';
    $('downloadBtn').setAttribute('download',currentJob.export_direct||currentJob.export);
  }else if(kind==='remixed'){
    $('downloadBtn').href=`/api/jobs/${jobId}/audio/export_remixed?download=true`;
    if(lbl)lbl.textContent='匯出 B 相消';
    $('downloadBtn').setAttribute('download',currentJob.export_remixed||currentJob.export);
  }else{
    const semi=currentJob.semitones??0;
    $('downloadBtn').href=`/api/jobs/${jobId}/audio/export?download=true`;
    if(lbl)lbl.textContent=semi?`匯出轉調伴奏（${signed(semi)}）`:'匯出原調伴奏';
    $('downloadBtn').setAttribute('download',currentJob.export);
  }
}

function switchTrack(kind){const choice=++playbackChoice;updateDownloadButton(kind);const time=audio.currentTime||0;const playing=!audio.paused;track=kind;peaks=currentJob?.waveforms?.[kind]||currentJob?.peaks||[];audio.src=`/api/jobs/${jobId}/audio/${kind}`;audio.onloadedmetadata=()=>{audio.currentTime=Math.min(time,audio.duration||0);$('duration').textContent=fmt(audio.duration);if(playing&&choice===playbackChoice)audio.play().catch(()=>toast('請點播放開始試聽'))};document.querySelectorAll('[data-track]').forEach(x=>{const on=x.dataset.track===kind;x.classList.toggle('selected',on);x.classList.toggle('sel',on);x.setAttribute('aria-pressed',String(on))});if(typeof moveThumb==='function')moveThumb($('trackTabs'));$('trackTitle').textContent=currentJob?.action==='original'?(currentJob.title||'原曲音訊'):(labels[kind]||currentJob?.title||'');$('trackMeta').textContent=currentJob?.action==='original'?`原曲音訊 · ${currentJob.original_format} · 未分離／未轉調`:`44.1 kHz · ${['preview','direct','remixed'].includes(kind)?`${signed(currentJob?.semitones??0)} 半音`:'原始調性'} · 所見即所得匯出`;drawWave()}
document.querySelectorAll('[data-track]').forEach(x=>x.onclick=()=>switchTrack(x.dataset.track));

/* ---------- Playback & Crisp Fine-Line Waveform ---------- */
$('playBtn').onclick=()=>{if(audio.paused)audio.play().catch(()=>toast('無法播放，請檢查輸出檔案'));else audio.pause()};
audio.onplay=()=>{$('playBtn').textContent='Ⅱ';$('playBtn').setAttribute('aria-label','暫停')};
audio.onpause=()=>{$('playBtn').textContent='▶';$('playBtn').setAttribute('aria-label','播放')};
audio.ontimeupdate=()=>{$('currentTime').textContent=fmt(audio.currentTime);$('seek').value=audio.duration?audio.currentTime/audio.duration*100:0;drawWave()};
audio.onerror=()=>{if(audio.getAttribute('src'))toast('音訊無法載入，請重新整理或開啟輸出資料夾')};
$('seek').oninput=()=>{if(audio.duration)audio.currentTime=Number($('seek').value)/100*audio.duration};

function drawWave(){
  const c=$('waveform'),dpr=window.devicePixelRatio||1,w=c.clientWidth,h=c.clientHeight;
  if(!w)return;
  c.width=w*dpr;c.height=h*dpr;
  const ctx=c.getContext('2d');ctx.scale(dpr,dpr);
  const stepPx=5,count=Math.floor(w/stepPx),position=audio.duration?audio.currentTime/audio.duration:0;
  const maxPeak=peaks.length?Math.max(...peaks,.001):1;
  for(let i=0;i<count;i++){
    const p=peaks.length?peaks[Math.floor(i/count*peaks.length)]/maxPeak:.08+.16*Math.pow(Math.sin(i*.17),2)*Math.pow(Math.cos(i*.049),2);
    const barH=Math.max(4,Math.min(.86,p)*h*.78);
    ctx.fillStyle=peaks.length?(i/count<=position?'#0A0A0A':'#DDDDD7'):'#EBEBE6';
    ctx.beginPath();ctx.roundRect(i*stepPx,(h-barH)/2,2.2,barH,1.1);ctx.fill();
  }
  if(peaks.length){
    const px=Math.max(3,Math.min(w-3,position*w));
    ctx.fillStyle='#0A0A0A';
    ctx.fillRect(px-.5,0,1,h);
    ctx.beginPath();ctx.arc(px,3.5,3,0,Math.PI*2);ctx.fill();
  }
}
new ResizeObserver(drawWave).observe($('waveform'));

/* ---------- Action Buttons / Accordions / Dialogs ---------- */
$('cancelBtn').onclick=async()=>{try{$('cancelBtn').disabled=true;await api('/jobs/'+jobId+'/cancel',{method:'POST'});await poll()}catch(e){toast(e.message)}finally{$('cancelBtn').disabled=false}};
$('retryBtn').onclick=async()=>{try{resetPlayer();await api('/jobs/'+jobId+'/retry',{method:'POST'});setBusy(true);wasRunningJob=true;await poll()}catch(e){toast(e.message)}};
$('toStep4Btn').onclick=()=>setStep(4);
$('folderBtn').onclick=async()=>{try{await api('/jobs/'+jobId+'/open-folder',{method:'POST'})}catch(e){toast(e.message)}};
$('logBtn').onclick=async()=>{
  const willOpen=!$('logCollapse').classList.contains('open');
  if(!willOpen){$('logCollapse').classList.remove('open');$('logBtn').setAttribute('aria-expanded','false');$('logBtn').textContent='查看工作記錄';return}
  if(!jobId)return toast('尚無執行中的製作記錄');
  try{$('logText').textContent=(await api('/jobs/'+jobId+'/log')).text||'記錄準備中';$('logCollapse').classList.add('open');$('logBtn').setAttribute('aria-expanded','true');$('logBtn').textContent='收合工作記錄'}catch(e){toast(e.message)}
};
$('newSongBtn').onclick=()=>setStep(1);

function setSettingsTab(tab,{animate=true}={}){
  document.querySelectorAll('#settingsTabs [data-stab]').forEach(b=>{
    const on=b.dataset.stab===tab;
    b.classList.toggle('sel',on);
    b.setAttribute('aria-selected',String(on));
  });
  document.querySelectorAll('.settings-pane').forEach(p=>{
    const on=p.dataset.spane===tab;
    p.hidden=!on;
    p.classList.toggle('active',on);
    if(on&&animate){p.classList.remove('pane-fade');void p.offsetWidth;p.classList.add('pane-fade')}
  });
  moveThumb($('settingsTabs'),{instant:!animate});
}
document.querySelectorAll('#settingsTabs [data-stab]').forEach(b=>b.onclick=()=>setSettingsTab(b.dataset.stab));
function openSettings(){
  $('settings').showModal();
  setSettingsTab(document.querySelector('#settingsTabs [data-stab].sel')?.dataset.stab||'models',{animate:false});
  requestAnimationFrame(()=>moveThumb($('settingsTabs'),{instant:true}));
  refreshModelsHub();
}
$('settingsBtn').onclick=openSettings;
$('compactSettings').onclick=openSettings;
$('closeSettings').onclick=()=>$('settings').close();
$('settings').onclick=e=>{if(e.target===$('settings')){const r=$('settings').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('settings').close()}};
$('reduceMotion').checked=localStorage.getItem('aria-reduce-motion')==='true';
function motion(){document.body.classList.toggle('reduce-motion',$('reduceMotion').checked);localStorage.setItem('aria-reduce-motion',$('reduceMotion').checked)}
motion();$('reduceMotion').onchange=motion;

/* ---------- Model Hub & Custom Folder ---------- */
let modelDlTimer=null;
function updateEnginePill(anyReady,rbReady,hardware){
  $('engineStatus').textContent=anyReady&&rbReady?(hardware?.label||'CPU'):(!anyReady?'找不到模型':'引擎未就緒');
  const pill=$('enginePill');
  if(pill){pill.classList.remove('is-ready','is-warn','is-error');pill.classList.add(!anyReady||!rbReady?'is-warn':(hardware?.mode==='cuda'?'is-ready':'is-warn'))}
}
function renderRecommendedModels(data){
  const list=$('recommendedModels');
  if(!list)return;
  list.replaceChildren();
  const dl=data.download||{state:'idle'};
  const isDownloading=dl.state==='downloading';
  for(const rec of (data.recommended||[])){
    const row=document.createElement('div');row.className='hub-row';
    const info=document.createElement('div');info.className='hub-row-info';
    const title=document.createElement('div');title.className='hub-row-title';
    const strong=document.createElement('strong');strong.textContent=rec.label;
    const slot=document.createElement('span');slot.className='hub-slot';slot.textContent=`${rec.slot_label} · ${rec.size_mb} MB`;
    title.append(strong,slot);
    const desc=document.createElement('p');desc.className='hub-row-desc';desc.textContent=rec.description;
    const meta=document.createElement('p');meta.className='hub-row-meta';meta.textContent=rec.license_note;
    info.append(title,desc,meta);
    if(isDownloading&&dl.model_id===rec.id){
      const wrap=document.createElement('div');wrap.className='hub-progress-wrap';
      const trackEl=document.createElement('div');trackEl.className='hub-progress-track';
      const fill=document.createElement('div');fill.className='hub-progress-fill';fill.style.width=`${dl.progress||0}%`;
      trackEl.append(fill);
      const txt=document.createElement('span');txt.className='hub-progress-text';
      const spd=dl.speed_mbps?` · ${dl.speed_mbps.toFixed(1)} MB/s`:'';
      txt.textContent=`下載中 ${dl.progress!=null?dl.progress.toFixed(1)+'%':''}${spd}（${((dl.downloaded||0)/1048576).toFixed(1)} / ${((dl.total||0)/1048576).toFixed(1)} MB）`;
      wrap.append(trackEl,txt);info.append(wrap);
    }else if(dl.model_id===rec.id&&dl.state==='failed'&&dl.error){
      const err=document.createElement('p');err.className='hub-msg err';err.textContent=dl.error;info.append(err);
    }
    const act=document.createElement('div');act.className='hub-row-action';
    if(rec.ready){
      const tag=document.createElement('span');tag.className='hub-ready-tag';tag.textContent='● 已就緒';
      act.append(tag);
    }else if(isDownloading&&dl.model_id===rec.id){
      const btn=document.createElement('button');btn.type='button';btn.className='btn-pill-light hub-sm-btn';btn.textContent='取消';
      btn.onclick=async()=>{try{await api('/models/download/cancel',{method:'POST'});refreshModelsHub()}catch(e){toast(e.message)}};
      act.append(btn);
    }else{
      const btn=document.createElement('button');btn.type='button';btn.className='btn-pill hub-sm-btn';btn.textContent='下載 ↓';
      btn.disabled=isDownloading;
      btn.onclick=async()=>{
        try{await api('/models/download',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:rec.id})});refreshModelsHub()}
        catch(e){toast(e.message)}
      };
      act.append(btn);
    }
    row.append(info,act);
    list.append(row);
  }
  const scRow=document.createElement('div');scRow.className='hub-row';
  const scInfo=document.createElement('div');scInfo.className='hub-row-info';
  const scTitle=document.createElement('div');scTitle.className='hub-row-title';
  const scStrong=document.createElement('strong');scStrong.textContent='SCNet XL IHF';
  const scSlot=document.createElement('span');scSlot.className='hub-slot';scSlot.textContent='鼓分離 / 反向相消法';
  scTitle.append(scStrong,scSlot);
  const scDesc=document.createElement('p');scDesc.className='hub-row-desc';scDesc.textContent='搭配實驗開關抓出鼓軌，進行無損反向相消保鼓轉調。';
  scInfo.append(scTitle,scDesc);
  const scAct=document.createElement('div');scAct.className='hub-row-action';
  const scTag=document.createElement('span');scTag.className='hub-ready-tag';scTag.textContent=data.instrument_model?.ready?'● 已就緒':'⚠ 未安裝';
  scAct.append(scTag);scRow.append(scInfo,scAct);list.append(scRow);
}
async function refreshModelsHub(){
  clearTimeout(modelDlTimer);
  try{
    const data=await api('/models');
    rebuildModelSelect(data.models||[]);
    instrumentReady=!!data.instrument_model?.ready;
    $('stemReady').textContent=instrumentReady?'● SCNet XL IHF 已就緒':'⚠ 找不到樂器模型，請先至 GitHub 下載放入 models/scnet_xl_ihf/';
    if($('diskFreeInfo')&&data.disk_free_mb!=null)$('diskFreeInfo').textContent=`${(data.disk_free_mb/1024).toFixed(1)} GB 可用`;
    if($('customModelsInput')&&document.activeElement!==$('customModelsInput'))$('customModelsInput').value=data.custom_models_dir||'';
    renderRecommendedModels(data);
    if(data.download?.state==='downloading'){
      modelDlTimer=setTimeout(refreshModelsHub,650);
    }else if(data.download?.state==='complete'&&refreshModelsHub._lastState==='downloading'){
      toast(`${data.download.label||'模型'} 下載完成，已加入選單`);
    }
    refreshModelsHub._lastState=data.download?.state||'idle';
  }catch(e){toast(e.message)}
}
if($('openModelsDir'))$('openModelsDir').onclick=async()=>{try{await api('/models/open-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:'models'})})}catch(e){toast(e.message)}};
async function saveCustomDir(rawPath){
  const msg=$('customDirMsg');
  try{
    const r=await api('/models/custom-dir',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:rawPath})});
    $('customModelsInput').value=r.custom_models_dir||'';
    rebuildModelSelect(r.models||[]);
    if(msg){msg.hidden=false;msg.className='hub-msg';msg.textContent=r.custom_models_dir?`已載入自訂資料夾，共偵測到 ${(r.models||[]).filter(m=>m.source==='custom').length} 個自訂模型。`:'已清除自訂資料夾。'}
    refreshModelsHub();
  }catch(e){
    if(msg){msg.hidden=false;msg.className='hub-msg err';msg.textContent=e.message}
  }
}
if($('applyCustomDir'))$('applyCustomDir').onclick=()=>saveCustomDir($('customModelsInput').value.trim());
if($('clearCustomDir'))$('clearCustomDir').onclick=()=>saveCustomDir('');

async function history(){
  try{
    const rows=await api('/jobs');
    $('stepperWrap').hidden=true;
    $('viewStack').hidden=true;
    $('historySection').hidden=false;
    $('historyList').replaceChildren();
    $('historyNav').classList.add('active');$('workspaceNav').classList.remove('active');
    if(!rows.length){
      const p=document.createElement('p');p.textContent='還沒有製作記錄。完成第一首伴奏，就會出現在這裡。';p.className='source-note';$('historyList').append(p);
    }
    for(const row of rows){
      const b=document.createElement('button');b.className='history-card';
      const left=document.createElement('div'),title=document.createElement('strong'),meta=document.createElement('small'),right=document.createElement('span');
      title.textContent=row.title;
      meta.textContent=row.action==='original'?`${new Date(row.created*1000).toLocaleString('zh-TW')} · 原曲下載 · ${row.original_format||'來源音訊格式'}`:`${new Date(row.created*1000).toLocaleString('zh-TW')} · ${signed(row.semitones)} 半音 · ${row.format.toUpperCase()} · ${row.model||'UVR-MDX-NET-Inst_HQ_3.onnx'} · ${row.pitch_mode==='stems'?'反向相消保鼓 · SCNet XL IHF':'整首 R3'}`;
      right.textContent={complete:'試聽版本 ↗',failed:'查看失敗原因',cancelled:'已取消',running:'處理中'}[row.state]||row.stage;
      left.append(title,meta);b.append(left,right);
      b.onclick=async()=>{
        if(busy&&jobId!==row.id)return toast('請先完成或取消目前的製作');
        clearTimeout(pollTimer);jobId=row.id;wasRunningJob=false;
        if(row.action!=='original'){
          setPitch(row.semitones);$('stemMode').checked=row.pitch_mode==='stems';stemInfo();
          $('format').value=row.format;syncCSelect('format');
          if(row.model){$('model').value=row.model;modelInfo()}
        }
        resetPlayer();
        setStep(row.state==='complete'?4:3,{force:true});
        await poll();
      };
      $('historyList').append(b);
    }
  }catch(e){toast(e.message)}
}
$('historyNav').onclick=history;
$('compactHistory').onclick=history;
function workspace(){closeHistoryView();window.scrollTo({top:0,behavior:'smooth'})}
$('workspaceNav').onclick=workspace;
$('closeHistory').onclick=workspace;

document.addEventListener('keydown',e=>{
  if(e.code==='Space'&&!['INPUT','TEXTAREA','SELECT','BUTTON','A'].includes(document.activeElement.tagName)&&!$('settings').open&&!$('playBtn').disabled){
    e.preventDefault();$('playBtn').click();
  }
});

/* ---------- Boot Config & Restore Active/Last Job ---------- */
(async()=>{
  try{
    const c=await api('/config');
    token=c.token;if(c.repo_url)repoUrl=c.repo_url;
    modelCatalog=c.models||[];
    instrumentReady=!!c.instrument_model?.ready;
    $('stemReady').textContent=instrumentReady?'● SCNet XL IHF 已就緒':'⚠ 找不到樂器模型，請先至 GitHub 下載放入 models/scnet_xl_ihf/';
    const saved=localStorage.getItem('aria-model');
    rebuildModelSelect(modelCatalog,saved||'');
    syncCSelect('format');
    const anyReady=modelCatalog.some(m=>m.ready);
    updateEnginePill(anyReady,c.rubberband_ready,c.hardware);
    if($('diskFreeInfo')&&c.disk_free_mb!=null)$('diskFreeInfo').textContent=`${(c.disk_free_mb/1024).toFixed(1)} GB 可用`;
    if($('customModelsInput'))$('customModelsInput').value=c.custom_models_dir||'';
    renderRecommendedModels({recommended:c.recommended_models||[],download:c.model_download||{state:'idle'},instrument_model:c.instrument_model});
    if(c.model_download?.state==='downloading')refreshModelsHub();
    if(c.hardware?.mode!=='cuda'){
      const msg=c.hardware?.reason||'未偵測到受支援的 NVIDIA 獨立顯卡（AMD／Intel 顯卡目前不支援 GPU 加速），將自動改用 CPU 進行分離。';
      $('hardwareNotice').textContent=msg;$('hardwareNotice').hidden=false;$('engineStatus').title=msg;
    }else{$('hardwareNotice').hidden=true}
    $('outputPath').textContent=c.output_dir;

    const rows=await api('/jobs');
    const active=rows.find(x=>['running','starting'].includes(x.state));
    if(active){jobId=active.id;wasRunningJob=true;setStep(3,{instant:true});poll()}
    else if(rows[0]?.state==='complete'){jobId=rows[0].id;wasRunningJob=false;poll()}
  }catch(e){
    $('engineStatus').textContent='服務未連線';
    const pill=$('enginePill');if(pill){pill.classList.remove('is-ready','is-warn');pill.classList.add('is-error')}
    toast(e.message);
  }
  setPitch(0);drawWave();
  moveThumb($('srcTabs'),{instant:true});
  requestAnimationFrame(()=>moveThumb($('srcTabs'),{instant:true}));
  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>{document.querySelectorAll('.seg-group').forEach(g=>moveThumb(g,{instant:true}))});
})();

// All audition sources share one playback lane, including A/B and original.
document.addEventListener('play',event=>{
 if(event.target.tagName==='AUDIO'){playbackChoice++;document.querySelectorAll('audio').forEach(a=>{if(a!==event.target)a.pause()})}
},true);
function clearStems(){}
function renderStems(){}
