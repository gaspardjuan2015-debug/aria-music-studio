const $ = id => document.getElementById(id);
const t = (k, v) => (window.ARIA_I18N ? window.ARIA_I18N.t(k, v) : k);
const audio = $('audio');
let selectedFile = null;
let jobMode = 'accompaniment';
let pitch = 0;
let step = 1, stepTimers = [], viewExitTimer = null;
let busy = false, abortCtrl = null, activeJobId = null, elapsedTimer = null, startedAt = 0;
let peaks = [], resultUrl = null, stemUrls = [], bandMixer = null;
let lastHealth = null, lastResultMeta = null;

function getAccModels() {
  return [
    { id: 'karaoke', label: t('m_karaoke_label'), detail: 'Mel-Band RoFormer Karaoke', desc: t('m_karaoke_desc') },
    { id: 'bs1297', label: t('m_bs1297_label'), detail: 'BS-RoFormer-Viperx-1297', desc: t('m_bs1297_desc') },
    { id: 'htdemucs_6s', label: t('m_htdemucs_fast_label'), detail: 'Meta HTDemucs_6s (MIT)', desc: t('m_htdemucs_fast_desc') },
  ];
}
function getBandModels() {
  return [
    { id: 'bs_sw', label: t('m_bs_sw_label'), detail: 'BS-RoFormer-SW (6-stem)', desc: t('m_bs_sw_desc') },
    { id: 'htdemucs_6s', label: t('m_htdemucs_fast_label'), detail: 'Meta HTDemucs_6s (MIT)', desc: t('m_htdemucs_band_desc') },
  ];
}
function getBandLabel(num, fallback) {
  const keys = { '01': 'stem_vocals', '02': 'stem_drums', '03': 'stem_bass', '04': 'stem_guitar', '05': 'stem_piano', '06': 'stem_other' };
  return keys[num] ? t(keys[num]) : fallback;
}

function cloudBase() { return String(window.ARIA_CLOUD_URL || '').trim().replace(/\/+$/, ''); }
function fmt(s) { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
function signed(n) { return n > 0 ? '＋' + n : String(n).replace('-', '−'); }
function toast(msg) { $('toast').textContent = msg; $('toast').hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => $('toast').hidden = true, 5500); }

/* ---------- Damped Sliding Pill Thumb Engine ---------- */
function moveThumb(group, { instant = false } = {}) {
  if (!group) return;
  let thumb = group.querySelector('.seg-thumb');
  if (!thumb) { thumb = document.createElement('span'); thumb.className = 'seg-thumb'; thumb.setAttribute('aria-hidden', 'true'); group.prepend(thumb); }
  const sel = group.querySelector('button.sel,button.selected');
  if (!sel || sel.hidden || sel.offsetWidth === 0) { thumb.style.opacity = '0'; return; }
  if (instant) thumb.style.transition = 'none';
  thumb.style.width = `${sel.offsetWidth}px`;
  thumb.style.transform = `translate3d(${sel.offsetLeft}px,0,0) scale(1)`;
  thumb.style.opacity = '1';
  if (instant) { void thumb.offsetWidth; thumb.style.transition = ''; }
}
window.addEventListener('resize', () => document.querySelectorAll('.seg-group').forEach(g => moveThumb(g, { instant: true })));

/* ---------- Sequential Stepper + Fast-Exit Horizontal View Stack ---------- */
const fills = ['0%', '33.33%', '66.66%', '100%'];
const miniOrbHtml = n => `<div class="mini-halo" aria-hidden="true"></div><div class="mini-shell"><div class="mini-layer ml1" aria-hidden="true"></div><div class="mini-layer ml2" aria-hidden="true"></div><div class="mini-layer ml3" aria-hidden="true"></div><span class="mini-num">0${n}</span></div>`;
function clearStepTimers() { stepTimers.forEach(t => clearTimeout(t)); stepTimers = []; }

function setStep(next, { force = false, instant = false } = {}) {
  closeAllSelects();
  if (next === step && !force) return;
  clearStepTimers(); clearTimeout(viewExitTimer); viewExitTimer = null;
  const prev = step, forward = next > prev, dist = Math.abs(next - prev);
  step = next;
  const views = Array.from(document.querySelectorAll('.view'));
  const prevEl = views[prev - 1], nextEl = views[next - 1];

  const mountNext = () => {
    views.forEach(v => { if (v !== nextEl) v.className = 'view'; });
    if (nextEl) {
      nextEl.className = 'view active';
      if (!instant) { void nextEl.offsetWidth; nextEl.classList.add(forward ? 'enter-from-right' : 'enter-from-left'); }
    }
    if (step === 2) { updateChosenSong(); moveThumb($('presetTabs'), { instant: true }); moveThumb($('jobModeTabs'), { instant: true }); }
    if (step === 4) drawWave();
  };
  if (!instant && prevEl && prevEl !== nextEl) {
    views.forEach(v => { if (v !== prevEl) v.className = 'view'; });
    prevEl.className = `view leaving ${forward ? 'exit-left' : 'exit-right'}`;
    viewExitTimer = setTimeout(mountNext, 130);
  } else mountNext();

  const lineDur = instant || dist === 0 ? 0 : (dist === 1 ? 380 : Math.min(560, 290 + dist * 95));
  $('stepFill').style.transitionDuration = `${lineDur}ms`;
  $('stepFill').style.width = fills[next - 1];
  const stepEls = Array.from(document.querySelectorAll('.stepper .step'));
  const setNodeDone = (el, pop) => { el.classList.remove('active'); el.classList.add('done'); const node = el.querySelector('.node'); node.className = pop ? 'node done pop-done' : 'node done'; node.textContent = '✓'; };
  const setNodeIdle = (el, n) => { el.classList.remove('active', 'done'); const node = el.querySelector('.node'); node.className = 'node'; node.textContent = `0${n}`; };

  if (instant) {
    stepEls.forEach((el, idx) => {
      const n = idx + 1;
      if (n < next) setNodeDone(el, false);
      else if (n === next) { el.classList.remove('done'); el.classList.add('active'); const node = el.querySelector('.node'); node.className = 'node aurora'; node.innerHTML = miniOrbHtml(n); }
      else setNodeIdle(el, n);
    });
    return;
  }
  stepEls.forEach((el, idx) => {
    const n = idx + 1;
    if (forward) { if (n < prev) setNodeDone(el, false); else if (n === prev) setNodeDone(el, true); else setNodeIdle(el, n); }
    else { if (n < next) setNodeDone(el, false); else setNodeIdle(el, n); }
  });
  if (forward && dist > 1) {
    for (let mid = prev + 1; mid < next; mid++) {
      stepTimers.push(setTimeout(() => setNodeDone(stepEls[mid - 1], true), Math.round(lineDur * ((mid - prev) / dist) * 0.92)));
    }
  }
  stepTimers.push(setTimeout(() => {
    const target = stepEls[next - 1]; target.classList.remove('done'); target.classList.add('active');
    const node = target.querySelector('.node'); node.className = 'node aurora bloom'; node.innerHTML = miniOrbHtml(next);
  }, Math.max(0, lineDur - 24)));
}
document.querySelectorAll('[data-goto]').forEach(el => el.onclick = () => {
  const n = Number(el.dataset.goto);
  if (n === 2 && !busy) updateChosenSong();
  setStep(n);
});

/* ---------- Custom Architectural Animated Dropdowns ---------- */
const cselects = Array.from(document.querySelectorAll('.cselect'));
function closeAllSelects(except = null) {
  cselects.forEach(cs => { if (cs === except) return; cs.classList.remove('open'); cs.querySelector('.cselect-btn').setAttribute('aria-expanded', 'false'); });
}
function syncCSelect(selId) {
  const cs = document.querySelector(`.cselect[data-for="${selId}"]`);
  if (!cs) return;
  const sel = $(selId), opt = sel.options[Math.max(0, sel.selectedIndex)];
  if (opt) cs.querySelector('.cselect-label').textContent = opt.textContent;
  cs.querySelectorAll('.cselect-opt').forEach((b, i) => b.setAttribute('aria-selected', String(i === sel.selectedIndex)));
}
cselects.forEach(cs => {
  const sel = $(cs.dataset.for), btn = cs.querySelector('.cselect-btn'), menu = cs.querySelector('.cselect-menu');
  let kbIdx = Math.max(0, sel.selectedIndex);
  const renderOpts = () => {
    menu.innerHTML = '';
    Array.from(sel.options).forEach((opt, i) => {
      const li = document.createElement('li'); li.role = 'option';
      const b = document.createElement('button'); b.type = 'button';
      b.className = 'cselect-opt' + (i === kbIdx ? ' kb' : '');
      b.setAttribute('aria-selected', String(i === sel.selectedIndex));
      const t = document.createElement('span'); t.textContent = opt.textContent;
      const ck = document.createElement('span'); ck.className = 'opt-check'; ck.textContent = '✓';
      b.append(t, ck);
      b.onclick = e => { e.stopPropagation(); sel.selectedIndex = i; kbIdx = i; sel.dispatchEvent(new Event('change')); syncCSelect(sel.id); closeAllSelects(); };
      b.onmouseenter = () => { kbIdx = i; menu.querySelectorAll('.cselect-opt').forEach((el, j) => el.classList.toggle('kb', j === i)); };
      li.appendChild(b); menu.appendChild(li);
    });
  };
  renderOpts(); cs._renderOpts = renderOpts;
  btn.onclick = e => {
    e.stopPropagation(); if (sel.disabled) return;
    const willOpen = !cs.classList.contains('open'); closeAllSelects(cs);
    if (willOpen) { kbIdx = Math.max(0, sel.selectedIndex); renderOpts(); cs.classList.add('open'); btn.setAttribute('aria-expanded', 'true'); }
    else { cs.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); }
  };
});
document.addEventListener('click', () => closeAllSelects());

/* ---------- Mode / Model / Pitch Controls ---------- */
function rebuildModelOptions() {
  const list = jobMode === 'band6' ? getBandModels() : getAccModels();
  const sel = $('model'), prev = sel.value;
  sel.innerHTML = '';
  for (const m of list) {
    const o = document.createElement('option'); o.value = m.id; o.textContent = m.label; sel.appendChild(o);
  }
  sel.value = list.some(m => m.id === prev) ? prev : list[0].id;
  const cs = document.querySelector('.cselect[data-for="model"]');
  if (cs?._renderOpts) cs._renderOpts();
  updateModelInfo();
}
function updateModelInfo() {
  const list = jobMode === 'band6' ? getBandModels() : getAccModels();
  const m = list.find(x => x.id === $('model').value) || list[0];
  $('modelDetail').textContent = m.detail;
  $('modelDescription').textContent = m.desc;
  syncCSelect('model');
}
$('model').onchange = updateModelInfo;
$('format').onchange = () => syncCSelect('format');

function setJobMode(m, { animate = true } = {}) {
  jobMode = m === 'band6' ? 'band6' : 'accompaniment';
  const isBand = jobMode === 'band6';
  $('jobModeAcc').classList.toggle('sel', !isBand);
  $('jobModeAcc').setAttribute('aria-selected', String(!isBand));
  $('jobModeBand').classList.toggle('sel', isBand);
  $('jobModeBand').setAttribute('aria-selected', String(isBand));
  $('accStemBar').hidden = isBand;
  $('bandDrumsBar').hidden = !isBand;
  $('modelHeadLabel').textContent = isBand ? t('lbl_model_band') : t('lbl_model_acc');
  $('formatSub').textContent = isBand ? t('fmt_sub_band') : t('fmt_sub_acc');
  const sb = $('startBtn').querySelector('span');
  if (sb && !busy) sb.textContent = isBand ? t('btn_start_band') : t('btn_start_acc');
  rebuildModelOptions();
  moveThumb($('jobModeTabs'), { instant: !animate });
}
$('jobModeAcc').onclick = () => setJobMode('accompaniment');
$('jobModeBand').onclick = () => setJobMode('band6');

function setPitch(n) {
  pitch = Math.max(-12, Math.min(12, Number(n)));
  $('pitch').value = pitch;
  const pv = $('pitchValue'); pv.textContent = signed(pitch);
  pv.classList.remove('pop'); void pv.offsetWidth; pv.classList.add('pop');
  clearTimeout(setPitch.t); setPitch.t = setTimeout(() => pv.classList.remove('pop'), 160);
  document.querySelectorAll('[data-pitch]').forEach(x => { const on = Number(x.dataset.pitch) === pitch; x.classList.toggle('selected', on); x.classList.toggle('sel', on); });
  moveThumb($('presetTabs'));
  $('minus').disabled = busy || pitch === -12;
  $('plus').disabled = busy || pitch === 12;
}
$('pitch').oninput = e => setPitch(e.target.value);
$('minus').onclick = () => setPitch(pitch - 1);
$('plus').onclick = () => setPitch(pitch + 1);
$('resetPitch').onclick = () => setPitch(0);
document.querySelectorAll('[data-pitch]').forEach(x => x.onclick = () => setPitch(x.dataset.pitch));

/* ---------- Step 01 File Import ---------- */
function updateChosenSong() {
  if (selectedFile) {
    $('chosenSongName').textContent = selectedFile.name;
    $('chosenSongMeta').textContent = t('chosen_ready_meta', { size: (selectedFile.size / 1048576).toFixed(1) });
  } else {
    $('chosenSongName').textContent = t('chosen_none');
    $('chosenSongMeta').textContent = t('chosen_none_meta');
  }
}
function pickFile(file) {
  if (!file || busy) return;
  if (file.size > 25 * 1024 * 1024) return toast(t('err_max_mb'));
  selectedFile = file;
  $('dropzone').classList.add('loaded');
  $('dropPlus').textContent = '✓';
  $('fileTitle').textContent = file.name;
  $('fileDescription').textContent = t('drop_loaded', { size: (file.size / 1048576).toFixed(1) });
  $('sourceFoot').textContent = t('s1_foot_ready');
  updateChosenSong();
}
$('dropzone').onclick = () => $('fileInput').click();
$('fileInput').onchange = e => { pickFile(e.target.files[0]); e.target.value = ''; };
['dragenter', 'dragover'].forEach(ev => $('dropzone').addEventListener(ev, e => { e.preventDefault(); if (!busy) $('dropzone').classList.add('dragging'); }));
['dragleave', 'drop'].forEach(ev => $('dropzone').addEventListener(ev, e => { e.preventDefault(); $('dropzone').classList.remove('dragging'); }));
$('dropzone').addEventListener('drop', e => pickFile(e.dataTransfer.files[0]));
$('toStep2').onclick = () => { if (!selectedFile) return toast(t('err_pick_first')); updateChosenSong(); setStep(2); };

/* ---------- Pure JS ZIP_STORED Unpacker (0 dependencies!) ---------- */
function unpackStoredZip(arrayBuffer) {
  const view = new DataView(arrayBuffer);
  const bytes = new Uint8Array(arrayBuffer);
  const decoder = new TextDecoder('utf-8');
  const files = [];
  let offset = 0;
  while (offset + 30 <= bytes.length) {
    const sig = view.getUint32(offset, true);
    if (sig !== 0x04034b50) break;
    const method = view.getUint16(offset + 8, true);
    const compSize = view.getUint32(offset + 18, true);
    const uncompSize = view.getUint32(offset + 22, true);
    const nameLen = view.getUint16(offset + 26, true);
    const extraLen = view.getUint16(offset + 28, true);
    const nameStart = offset + 30;
    const dataStart = nameStart + nameLen + extraLen;
    const filename = decoder.decode(bytes.subarray(nameStart, nameStart + nameLen));
    if (method !== 0) throw new Error('ZIP 格式非 STORED');
    const size = uncompSize || compSize;
    const data = bytes.subarray(dataStart, dataStart + size);
    const ext = filename.toLowerCase().endsWith('.wav') ? 'audio/wav' : 'audio/mpeg';
    files.push({ filename, blob: new Blob([data], { type: ext }) });
    offset = dataStart + size;
  }
  return files;
}

/* ---------- Waveform Helper ---------- */
function drawWave(overrideTime = null, overrideDur = null) {
  const c = $('waveform'), dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  if (!w) return;
  c.width = w * dpr; c.height = h * dpr;
  const ctx = c.getContext('2d'); ctx.scale(dpr, dpr);
  const curT = overrideTime != null ? overrideTime : audio.currentTime;
  const dur = overrideDur != null ? overrideDur : (audio.duration || 0);
  const stepPx = 5, count = Math.floor(w / stepPx), position = dur ? curT / dur : 0;
  const maxPeak = peaks.length ? Math.max(...peaks, 0.001) : 1;
  for (let i = 0; i < count; i++) {
    const p = peaks.length ? peaks[Math.floor(i / count * peaks.length)] / maxPeak : 0.08 + 0.16 * Math.pow(Math.sin(i * 0.17), 2) * Math.pow(Math.cos(i * 0.049), 2);
    const barH = Math.max(4, Math.min(0.86, p) * h * 0.78);
    ctx.fillStyle = peaks.length ? (i / count <= position ? '#0A0A0A' : '#DDDDD7') : '#EBEBE6';
    ctx.beginPath(); ctx.roundRect(i * stepPx, (h - barH) / 2, 2.2, barH, 1.1); ctx.fill();
  }
  if (peaks.length) {
    const px = Math.max(3, Math.min(w - 3, position * w));
    ctx.fillStyle = '#0A0A0A'; ctx.fillRect(px - 0.5, 0, 1, h);
    ctx.beginPath(); ctx.arc(px, 3.5, 3, 0, Math.PI * 2); ctx.fill();
  }
}
new ResizeObserver(() => drawWave()).observe($('waveform'));

async function computePeaksFromBlob(blob) {
  try {
    const ab = await blob.arrayBuffer();
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    const buf = await ac.decodeAudioData(ab);
    const ch0 = buf.getChannelData(0);
    const bins = 180, block = Math.max(1, Math.floor(ch0.length / bins));
    const out = [];
    for (let i = 0; i < bins; i++) {
      let mx = 0, s = i * block, e = Math.min(ch0.length, s + block);
      for (let j = s; j < e; j += 8) { const v = Math.abs(ch0[j]); if (v > mx) mx = v; }
      out.push(mx);
    }
    ac.close().catch(() => {});
    return out;
  } catch {
    return Array.from({ length: 180 }, (_, i) => Math.abs(Math.sin(i * 0.21)) * 0.72 + 0.15);
  }
}

/* ---------- Cleanup & 6-Stem Synced Mixer ---------- */
function clearBandMixer() {
  if (bandMixer) {
    cancelAnimationFrame(bandMixer.raf);
    bandMixer.items.forEach(it => { it.audio.pause(); it.audio.removeAttribute('src'); it.audio.load(); });
    bandMixer = null;
  }
  stemUrls.forEach(u => URL.revokeObjectURL(u));
  stemUrls = [];
  $('bandMixerRows').replaceChildren();
  $('bandMixerPanel').hidden = true;
}

function setupBandMixer(title, zipBlob, zipName, durSec, sepSec) {
  clearBandMixer();
  audio.pause(); audio.removeAttribute('src'); audio.load();
  const files = unpackStoredZip(zipBlob._rawBuffer);
  const modelName = $('model').value === 'bs_sw' ? 'BS-RoFormer-SW' : 'HTDemucs_6s';
  const keyText = pitch ? ($('bandKeepDrums').checked ? t('key_keep_drums', { st: signed(pitch) }) : t('key_st', { st: signed(pitch) })) : t('key_orig');
  lastResultMeta = { type: 'band6', modelName, sepSec, fmt: $('format').value.toUpperCase() };
  $('listenHeading').textContent = title;
  $('abHint').textContent = t('band_hint', { model: modelName, key: keyText, sec: sepSec });
  $('waveEmpty').hidden = true;
  $('playBtn').disabled = false; $('seek').disabled = false;
  $('trackTitle').textContent = t('band_mix_track');
  $('trackMeta').textContent = t('band_mix_meta', { fmt: $('format').value.toUpperCase() });
  $('duration').textContent = fmt(durSec);
  $('currentTime').textContent = '0:00';
  $('downloadLabel').textContent = t('btn_export_zip');
  $('downloadBtn').href = resultUrl;
  $('downloadBtn').download = zipName;
  $('downloadBtn').classList.remove('disabled'); $('downloadBtn').setAttribute('aria-disabled', 'false');
  $('bandMixerPanel').hidden = false;
  $('bandMixerFoot').textContent = t('band_mix_foot', { model: modelName });

  const rows = $('bandMixerRows');
  const items = [];
  const applyGains = () => {
    const anySolo = items.some(it => it.solo);
    for (const it of items) {
      const audible = anySolo ? it.solo : !it.muted;
      it.audio.volume = audible ? it.vol : 0;
      it.row.classList.toggle('is-muted', !audible);
      it.row.classList.toggle('is-solo', it.solo);
      it.muteBtn.classList.toggle('active', it.muted);
      it.soloBtn.classList.toggle('active', it.solo);
    }
  };
  files.forEach(f => {
    const u = URL.createObjectURL(f.blob);
    stemUrls.push(u);
    const num = f.filename.slice(0, 2);
    const label = getBandLabel(num, f.filename.replace(/\.[^.]+$/, ''));
    const stRaw = f.filename.includes('原調') ? '' : (f.filename.match(/([+-]\d+st)/)?.[1] || '');
    const stLabel = stRaw ? t('key_st', { st: stRaw.replace('st', '').replace('-', '−').replace('+', '＋') }) : t('key_orig');
    const row = document.createElement('div'); row.className = 'band-row';
    const meta = document.createElement('div'); meta.className = 'band-row-meta';
    const strong = document.createElement('strong'); strong.dataset.stemNum = num; strong.textContent = label;
    const sub = document.createElement('span'); sub.dataset.stemKey = stRaw || 'orig'; sub.textContent = stLabel || t('stem_fallback');
    meta.append(strong, sub);

    const ms = document.createElement('div'); ms.className = 'band-ms-group';
    const muteBtn = document.createElement('button'); muteBtn.type = 'button'; muteBtn.className = 'band-ms-btn'; muteBtn.textContent = 'M'; muteBtn.setAttribute('aria-label', `靜音${label}`);
    const soloBtn = document.createElement('button'); soloBtn.type = 'button'; soloBtn.className = 'band-ms-btn'; soloBtn.textContent = 'S'; soloBtn.setAttribute('aria-label', `獨奏${label}`);
    ms.append(muteBtn, soloBtn);

    const volWrap = document.createElement('div'); volWrap.className = 'band-vol-wrap';
    const vol = document.createElement('input'); vol.type = 'range'; vol.min = 0; vol.max = 100; vol.step = 1; vol.value = 100;
    const volPct = document.createElement('span'); volPct.className = 'band-vol-pct'; volPct.textContent = '100%';
    volWrap.append(vol, volPct);

    const dl = document.createElement('a'); dl.className = 'stem-save'; dl.href = u; dl.download = f.filename; dl.textContent = '↓'; dl.setAttribute('aria-label', `下載${label}`);
    const a = document.createElement('audio'); a.preload = 'auto'; a.src = u;
    row.append(meta, ms, volWrap, dl, a);
    rows.appendChild(row);

    const item = { row, audio: a, muteBtn, soloBtn, vol: 1, muted: false, solo: false };
    muteBtn.onclick = () => { item.muted = !item.muted; if (item.muted) item.solo = false; applyGains(); };
    soloBtn.onclick = () => { item.solo = !item.solo; if (item.solo) item.muted = false; applyGains(); };
    vol.oninput = () => { item.vol = Number(vol.value) / 100; volPct.textContent = `${vol.value}%`; applyGains(); };
    items.push(item);
  });

  const master = items[0]?.audio;
  const state = { items, playing: false, duration: durSec || 0, raf: 0 };
  bandMixer = state;
  const syncSeek = t => {
    const dur = master && Number.isFinite(master.duration) && master.duration > 0 ? master.duration : state.duration;
    $('currentTime').textContent = fmt(t); $('duration').textContent = fmt(dur);
    $('seek').value = dur ? Math.min(100, t / dur * 100) : 0;
    drawWave(t, dur);
  };
  const tick = () => {
    if (!bandMixer || bandMixer !== state || !state.playing) return;
    const t = master ? master.currentTime : 0;
    items.forEach(it => { if (it.audio !== master && Math.abs(it.audio.currentTime - t) > 0.18) { try { it.audio.currentTime = t; } catch {} } });
    syncSeek(t);
    state.raf = requestAnimationFrame(tick);
  };
  state.play = () => {
    state.playing = true; $('playBtn').textContent = 'Ⅱ';
    const t = master ? master.currentTime : 0;
    Promise.all(items.map(it => { try { it.audio.currentTime = t; } catch {} return it.audio.play().catch(() => {}); })).then(tick);
  };
  state.pause = () => { state.playing = false; cancelAnimationFrame(state.raf); items.forEach(it => it.audio.pause()); $('playBtn').textContent = '▶'; };
  state.seekTo = t => { const cl = Math.max(0, Math.min(state.duration || t, t)); items.forEach(it => { try { it.audio.currentTime = cl; } catch {} }); syncSeek(cl); };
  if (master) master.onended = () => state.pause();
  $('bandResetMix').onclick = () => {
    items.forEach((it, idx) => { it.muted = false; it.solo = false; it.vol = 1; const r = rows.querySelectorAll('.band-row')[idx]; if (r) { r.querySelector('input[type=range]').value = 100; r.querySelector('.band-vol-pct').textContent = '100%'; } });
    applyGains();
  };
  applyGains();
  if (files[0]) computePeaksFromBlob(files[0].blob).then(p => { peaks = p; syncSeek(0); });
  else { peaks = Array.from({ length: 180 }, (_, i) => Math.abs(Math.sin(i * 0.21)) * 0.72 + 0.15); syncSeek(0); }
}

function parseFilename(cd, fallback) {
  if (!cd) return fallback;
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
  if (m) { try { return decodeURIComponent(m[1]); } catch {} }
  const m2 = cd.match(/filename="?([^";]+)"?/i);
  return m2 ? m2[1] : fallback;
}

/* ---------- Cloud Execution ---------- */
function setBusy(b) {
  busy = b;
  ['startBtn', 'toStep2', 'dropzone', 'pitch', 'format', 'model', 'stemMode', 'resetPitch', 'jobModeAcc', 'jobModeBand', 'bandKeepDrums'].forEach(id => { if ($(id)) $(id).disabled = b; });
  document.querySelectorAll('.cselect-btn,[data-pitch]').forEach(x => x.disabled = b);
  setPitch(pitch);
}

async function runCloudJob() {
  const base = cloudBase();
  if (!base) return toast(t('err_no_backend'));
  if (!selectedFile) return toast(t('err_pick_first'));

  setBusy(true);
  clearBandMixer();
  audio.pause();
  abortCtrl = new AbortController();
  startedAt = Date.now();
  clearInterval(elapsedTimer);
  elapsedTimer = setInterval(() => { $('elapsed').textContent = t('elapsed_fmt', { t: fmt((Date.now() - startedAt) / 1000) }); }, 500);

  $('jobEyebrow').textContent = 'IN THE MAKING';
  $('jobTitle').textContent = selectedFile.name;
  const modeTag = jobMode === 'band6' ? t('mode_tag_band') : ($('stemMode').checked ? t('mode_tag_cancel') : t('mode_tag_direct'));
  $('jobModel').textContent = `${$('model').selectedOptions[0]?.textContent || ''} · ${modeTag} · ${pitch ? t('key_st', { st: signed(pitch) }) : t('key_orig')}`;
  $('jobPct').textContent = '···';
  $('jobStatus').textContent = t('s3_uploading');
  $('jobError').hidden = true;
  $('cancelBtn').hidden = false;
  $('retryBtn').hidden = true;
  $('toStep4Btn').hidden = true;
  $('progressBar').classList.add('indeterminate');
  document.querySelectorAll('#steps span').forEach((x, i) => { x.classList.toggle('active', i === 1); x.classList.toggle('done', i === 0); });
  setStep(3);

  try {
    const fd = new FormData();
    fd.append('file', selectedFile);
    fd.append('mode', jobMode === 'band6' ? 'band6' : ($('stemMode').checked ? 'cancel' : 'direct'));
    fd.append('model', $('model').value);
    fd.append('semitones', String(pitch));
    fd.append('keep_drums', String($('bandKeepDrums').checked));
    fd.append('format', $('format').value);

    const headers = {};
    const code = $('passcodeInput').value.trim();
    if (code) headers['X-Aria-Passcode'] = code;

    const sleepAbortable = ms => new Promise((resolve, reject) => {
      const tm = setTimeout(resolve, ms);
      abortCtrl.signal.addEventListener('abort', () => { clearTimeout(tm); reject(new DOMException('Aborted', 'AbortError')); }, { once: true });
    });

    const sub = await fetch(`${base}/api/jobs`, { method: 'POST', body: fd, headers, signal: abortCtrl.signal });
    if (!sub.ok) {
      let msg = t('err_submit', { code: sub.status });
      try { const j = await sub.json(); if (j.detail) msg = j.detail; } catch {}
      throw Error(msg);
    }
    const { job_id } = await sub.json();
    activeJobId = job_id;
    $('jobStatus').textContent = t('s3_queued');
    document.querySelectorAll('#steps span').forEach((x, i) => { x.classList.toggle('done', i < 1); x.classList.toggle('active', i === 1); });

    let r = null, netErrors = 0;
    const deadline = Date.now() + 8 * 60 * 1000;
    while (true) {
      if (Date.now() > deadline) throw Error(t('err_timeout'));
      await sleepAbortable(2200);
      let pr;
      try {
        pr = await fetch(`${base}/api/jobs/${encodeURIComponent(job_id)}`, { method: 'GET', headers, signal: abortCtrl.signal });
        netErrors = 0;
      } catch (err) {
        if (err.name === 'AbortError') throw err;
        netErrors += 1;
        if (netErrors >= 4) throw Error(t('err_network'));
        $('jobStatus').textContent = t('s3_retrying', { n: netErrors });
        continue;
      }
      if (pr.status === 202) {
        const elSec = (Date.now() - startedAt) / 1000;
        if (elSec > 20) {
          $('jobStatus').textContent = t('s3_shifting');
          document.querySelectorAll('#steps span').forEach((x, i) => { x.classList.toggle('done', i < 2); x.classList.toggle('active', i === 2); });
        } else {
          $('jobStatus').textContent = t('s3_separating');
        }
        continue;
      }
      if (!pr.ok) {
        let msg = t('err_process', { code: pr.status });
        try { const j = await pr.json(); if (j.detail) msg = j.detail; } catch {}
        throw Error(msg);
      }
      r = pr;
      break;
    }

    $('jobStatus').textContent = t('s3_downloading');
    document.querySelectorAll('#steps span').forEach((x, i) => { x.classList.toggle('done', i < 3); x.classList.toggle('active', i === 3); });
    const rawBuf = await r.arrayBuffer();
    activeJobId = null;
    const contentType = r.headers.get('Content-Type') || 'application/octet-stream';
    const blob = new Blob([rawBuf], { type: contentType });
    blob._rawBuffer = rawBuf;
    if (resultUrl) URL.revokeObjectURL(resultUrl);
    resultUrl = URL.createObjectURL(blob);

    const fname = parseFilename(r.headers.get('Content-Disposition'), jobMode === 'band6' ? '樂團6軌.zip' : `aria.${$('format').value}`);
    const sepSec = r.headers.get('X-Aria-Sep-Seconds') || '—';
    const durSec = Number(r.headers.get('X-Aria-Duration') || 0);

    clearInterval(elapsedTimer);
    $('progressBar').classList.remove('indeterminate');
    $('progressBar').style.width = '100%';
    $('jobPct').textContent = '100%';
    $('jobEyebrow').textContent = 'READY TO PLAY';
    $('jobStatus').textContent = t('s3_done');
    document.querySelectorAll('#steps span').forEach(x => { x.classList.remove('active'); x.classList.add('done'); });
    $('cancelBtn').hidden = true;
    $('toStep4Btn').hidden = false;
    setBusy(false);

    if (jobMode === 'band6' || contentType.includes('zip')) {
      setupBandMixer(selectedFile.name, blob, fname, durSec, sepSec);
    } else {
      clearBandMixer();
      lastResultMeta = { type: 'acc', sepSec, fmt: $('format').value.toUpperCase(), sizeMb: (blob.size / 1048576).toFixed(1) };
      $('listenHeading').textContent = selectedFile.name;
      $('abHint').textContent = t('acc_hint', { sec: sepSec });
      $('waveEmpty').hidden = true;
      $('playBtn').disabled = false; $('seek').disabled = false;
      $('trackTitle').textContent = fname;
      $('trackMeta').textContent = `${$('format').value.toUpperCase()} · ${pitch ? t('key_st', { st: signed(pitch) }) : t('key_orig')} · ${(blob.size / 1048576).toFixed(1)} MB`;
      $('duration').textContent = fmt(durSec);
      $('currentTime').textContent = '0:00';
      $('downloadLabel').textContent = t('btn_export_acc');
      $('downloadBtn').href = resultUrl; $('downloadBtn').download = fname;
      $('downloadBtn').classList.remove('disabled'); $('downloadBtn').setAttribute('aria-disabled', 'false');
      audio.src = resultUrl;
      computePeaksFromBlob(blob).then(p => { peaks = p; drawWave(); });
    }
    setTimeout(() => { if (step === 3) setStep(4); }, 420);
  } catch (e) {
    clearInterval(elapsedTimer);
    $('progressBar').classList.remove('indeterminate');
    $('cancelBtn').hidden = true;
    activeJobId = null;
    setBusy(false);
    if (e.name === 'AbortError') {
      $('jobEyebrow').textContent = 'CANCELLED';
      $('jobPct').textContent = '—';
      $('jobStatus').textContent = t('s3_cancelled');
      $('retryBtn').hidden = false;
    } else {
      $('jobEyebrow').textContent = 'LET’S TRY AGAIN';
      $('jobPct').textContent = '!';
      $('jobStatus').textContent = t('s3_failed');
      $('jobError').hidden = false;
      $('jobError').textContent = e.message;
      $('retryBtn').hidden = false;
      toast(e.message);
    }
  }
}

$('startBtn').onclick = runCloudJob;
$('retryBtn').onclick = runCloudJob;
$('cancelBtn').onclick = () => {
  const jid = activeJobId;
  activeJobId = null;
  abortCtrl?.abort();
  if (jid) {
    const headers = {};
    const code = $('passcodeInput').value.trim();
    if (code) headers['X-Aria-Passcode'] = code;
    fetch(`${cloudBase()}/api/jobs/${encodeURIComponent(jid)}`, { method: 'DELETE', headers }).catch(() => {});
  }
};
$('backToStep2Btn').onclick = () => setStep(2);
$('toStep4Btn').onclick = () => setStep(4);
$('newSongBtn').onclick = () => setStep(1);
$('workspaceNav').onclick = () => setStep(1);

$('playBtn').onclick = () => { if (bandMixer) { bandMixer.playing ? bandMixer.pause() : bandMixer.play(); return; } if (audio.paused) audio.play().catch(() => {}); else audio.pause(); };
audio.onplay = () => { $('playBtn').textContent = 'Ⅱ'; };
audio.onpause = () => { $('playBtn').textContent = '▶'; };
audio.ontimeupdate = () => { $('currentTime').textContent = fmt(audio.currentTime); $('seek').value = audio.duration ? audio.currentTime / audio.duration * 100 : 0; drawWave(); };
audio.onloadedmetadata = () => { $('duration').textContent = fmt(audio.duration); drawWave(); };
$('seek').oninput = () => { if (bandMixer) { bandMixer.seekTo(Number($('seek').value) / 100 * (bandMixer.duration || 0)); return; } if (audio.duration) audio.currentTime = Number($('seek').value) / 100 * audio.duration; };

/* ---------- Settings Modal ---------- */
function setSettingsTab(tab, { animate = true } = {}) {
  document.querySelectorAll('#settingsTabs [data-stab]').forEach(b => { const on = b.dataset.stab === tab; b.classList.toggle('sel', on); b.setAttribute('aria-selected', String(on)); });
  document.querySelectorAll('.settings-pane').forEach(p => {
    const on = p.dataset.spane === tab; p.hidden = !on; p.classList.toggle('active', on);
    if (on && animate) { p.classList.remove('pane-fade'); void p.offsetWidth; p.classList.add('pane-fade'); }
  });
  moveThumb($('settingsTabs'), { instant: !animate });
}
document.querySelectorAll('#settingsTabs [data-stab]').forEach(b => b.onclick = () => setSettingsTab(b.dataset.stab));
const openSettings = () => { $('settings').showModal(); setSettingsTab(document.querySelector('#settingsTabs [data-stab].sel')?.dataset.stab || 'engine', { animate: false }); requestAnimationFrame(() => moveThumb($('settingsTabs'), { instant: true })); };
$('settingsBtn').onclick = openSettings;
$('compactSettings').onclick = openSettings;
$('closeSettings').onclick = () => $('settings').close();
$('settings').onclick = e => { if (e.target === $('settings')) { const r = $('settings').getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) $('settings').close(); } };
$('reduceMotion').checked = localStorage.getItem('aria-reduce-motion') === 'true';
function applyMotion() { document.body.classList.toggle('reduce-motion', $('reduceMotion').checked); localStorage.setItem('aria-reduce-motion', $('reduceMotion').checked); }
applyMotion(); $('reduceMotion').onchange = applyMotion;

/* ---------- Boot & Language Refresh ---------- */
function applyHealthText() {
  const pill = $('enginePill');
  if (!cloudBase()) { $('engineStatus').textContent = t('engine_missing'); pill.classList.add('is-warn'); return; }
  if (lastHealth) {
    $('engineStatus').textContent = t('engine_ready');
    pill.classList.remove('is-warn'); pill.classList.add('is-ready');
    const min = Math.round(lastHealth.max_seconds / 60);
    $('cloudLimitInfo').textContent = t('set_limit_val', { mb: lastHealth.max_mb, min, limit: lastHealth.daily_limit });
    if (!selectedFile) $('sourceFoot').textContent = t('s1_foot_limits', { mb: lastHealth.max_mb, min, limit: lastHealth.daily_limit });
  }
}

function refreshDynamicI18n() {
  setJobMode(jobMode, { animate: false });
  $('format').querySelectorAll('option').forEach(o => { if (o.dataset.i18n) o.textContent = t(o.dataset.i18n); });
  const fcs = document.querySelector('.cselect[data-for="format"]');
  if (fcs?._renderOpts) fcs._renderOpts();
  syncCSelect('format');
  updateChosenSong();
  if (selectedFile) {
    $('fileDescription').textContent = t('drop_loaded', { size: (selectedFile.size / 1048576).toFixed(1) });
    $('sourceFoot').textContent = t('s1_foot_ready');
  }
  applyHealthText();
  if (lastResultMeta?.type === 'band6') {
    const keyText = pitch ? ($('bandKeepDrums').checked ? t('key_keep_drums', { st: signed(pitch) }) : t('key_st', { st: signed(pitch) })) : t('key_orig');
    $('abHint').textContent = t('band_hint', { model: lastResultMeta.modelName, key: keyText, sec: lastResultMeta.sepSec });
    $('trackTitle').textContent = t('band_mix_track');
    $('trackMeta').textContent = t('band_mix_meta', { fmt: lastResultMeta.fmt });
    $('downloadLabel').textContent = t('btn_export_zip');
    $('bandMixerFoot').textContent = t('band_mix_foot', { model: lastResultMeta.modelName });
    $('bandMixerRows').querySelectorAll('.band-row').forEach(row => {
      const st = row.querySelector('strong[data-stem-num]');
      if (st) st.textContent = getBandLabel(st.dataset.stemNum, st.textContent);
      const sb = row.querySelector('span[data-stem-key]');
      if (sb) sb.textContent = sb.dataset.stemKey === 'orig' ? t('key_orig') : t('key_st', { st: sb.dataset.stemKey.replace('st', '').replace('-', '−').replace('+', '＋') });
    });
  } else if (lastResultMeta?.type === 'acc') {
    $('abHint').textContent = t('acc_hint', { sec: lastResultMeta.sepSec });
    $('trackMeta').textContent = `${lastResultMeta.fmt} · ${pitch ? t('key_st', { st: signed(pitch) }) : t('key_orig')} · ${lastResultMeta.sizeMb} MB`;
    $('downloadLabel').textContent = t('btn_export_acc');
  }
  requestAnimationFrame(() => document.querySelectorAll('.seg-group').forEach(g => moveThumb(g, { instant: true })));
}

async function checkHealth() {
  const base = cloudBase(), pill = $('enginePill');
  if (!base) { $('engineStatus').textContent = t('engine_missing'); pill.classList.add('is-warn'); return; }
  try {
    const r = await fetch(`${base}/api/health`);
    if (!r.ok) throw Error();
    lastHealth = await r.json();
    applyHealthText();
  } catch {
    $('engineStatus').textContent = t('engine_fail');
    pill.classList.add('is-warn');
  }
}

if (window.ARIA_I18N) {
  window.ARIA_I18N.init();
  window.ARIA_I18N.onChange(refreshDynamicI18n);
}
refreshDynamicI18n();
setPitch(0);
drawWave();
checkHealth();
