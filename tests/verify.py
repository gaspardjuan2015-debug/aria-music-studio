"""Integration checks against the running local server; no user audio required."""
import json, time, sys, subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
import requests
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
ROOT=Path(__file__).resolve().parents[1]
TEST=ROOT/'tests'
URL='http://127.0.0.1:18749'
s=requests.Session()
s.headers['X-Aria-Token']=s.get(URL+'/api/config').json()['token']
sr=44100
t=np.arange(sr*8)/sr
# Original, generated test composition: plucked chords, bass, percussion and a vowel-like lead.
left=np.zeros_like(t);right=np.zeros_like(t)
for beat in range(16):
    rel=t-beat*.5; env=np.where(rel>=0,np.exp(-np.maximum(rel,0)*6),0)
    for k,f in enumerate(([261.63,329.63,392],[220,261.63,329.63],[174.61,220,261.63],[196,246.94,293.66])[beat//4]):
        tone=sum(np.sin(2*np.pi*f*h*rel)/h**2 for h in range(1,5))*env*.08
        left+=tone*(1 if k%2 else .45);right+=tone*(.45 if k%2 else 1)
    kick=np.sin(2*np.pi*(55*rel+5*(1-np.exp(-np.maximum(rel,0)*30))))*env*.09
    left+=kick;right+=kick
phase=2*np.pi*(196*t+.7*np.sin(2*np.pi*4.7*t)/4.7)
vocal=sum(np.sin(phase*h)*np.exp(-((h*196-850)/650)**2)/h for h in range(1,18))
vocal*=.12*np.sin(np.pi*(t%2)/2)**2
mix=np.column_stack([left+vocal,right+vocal])
sf.write(TEST/'Aria_原創測試曲.wav',mix,sr,subtype='PCM_24')
with (TEST/'Aria_原創測試曲.wav').open('rb') as f:
    up=s.post(URL+'/api/upload',files={'file':('Aria_原創測試曲.wav',f,'audio/wav')})
up.raise_for_status(); sid=up.json()['source_id']
j=s.post(URL+'/api/jobs',json={'source_id':sid,'semitones':2,'format':'wav'});j.raise_for_status();jid=j.json()['id']
print('JOB',jid,flush=True)
deadline=time.time()+900
while time.time()<deadline:
    state=s.get(URL+'/api/jobs/'+jid).json()
    print(state.get('state'),state.get('stage'),flush=True)
    if state['state'] in ('complete','failed','cancelled'):break
    time.sleep(5)
assert state['state']=='complete',state
original,sr=sf.read(ROOT/'data'/jid/'original.wav')
inst,_=sf.read(ROOT/'data'/jid/'instrumental.wav')
shifted,_=sf.read(ROOT/'data'/jid/'preview.wav')
assert np.isfinite(inst).all() and np.isfinite(shifted).all()
assert abs(len(shifted)-len(original))<=1,(len(shifted),len(original))
assert np.sqrt(np.mean(inst**2))>.0001
assert np.sqrt(np.mean((original[:len(inst)]-inst)**2))>.0001,'Separation returned unchanged input'
export=sf.info(ROOT/'data'/jid/state['export'])
assert export.subtype=='PCM_24'
r=s.get(URL+f'/api/jobs/{jid}/audio/export?download=true');assert r.status_code==200 and len(r.content)>1000
r=s.get(URL+f'/api/jobs/{jid}/audio/preview',headers={'Range':'bytes=0-1000'});assert r.status_code==206
# Independent reference: a 440-Hz tone must shift by the requested ratio at unchanged length.
tone=np.sin(2*np.pi*440*np.arange(sr*3)/sr)*.2
sf.write(TEST/'tone.wav',tone,sr)
freqs={}
for st in (-2,2):
    p=TEST/f'tone_{st}.wav'
    subprocess.run([str(ROOT/'bin/rubberband.exe'),'--quiet','--pitch',str(st),'--fine',str(TEST/'tone.wav'),str(p)],check=True,capture_output=True)
    y,fs=sf.read(p)
    z=y[fs:fs*2]
    peak=float(np.fft.rfftfreq(len(z),1/fs)[np.argmax(abs(np.fft.rfft(z)))])
    assert abs(peak-440*2**(st/12))<2,(st,peak)
    assert abs(len(y)/fs-3)<.03
    freqs[str(st)]=peak
# Input validation and local request isolation.
assert requests.post(URL+'/api/jobs',json={'url':'https://example.com'}).status_code==403
assert s.post(URL+'/api/jobs',json={'url':'https://youtube.com.evil.example/video'}).status_code==400
assert s.post(URL+'/api/jobs',json={'source_id':sid,'semitones':13}).status_code==422
report={'job_id':jid,'separation':'real UVR Inst HQ 3 inference','duration_seconds':len(shifted)/sr,
    'unchanged_tempo':True,'rms_difference':float(np.sqrt(np.mean((original[:len(inst)]-inst)**2))),
    'export_subtype':export.subtype,'pitch_reference_hz':freqs,'range_playback':True,'elapsed':state['elapsed']}
(TEST/'verification.json').write_text(json.dumps(report,indent=2),'utf-8')
print(json.dumps(report,indent=2),flush=True)
