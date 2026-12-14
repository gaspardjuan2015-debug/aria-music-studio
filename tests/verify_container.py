import hashlib,json,time,subprocess
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1];URL='http://127.0.0.1:18749'
s=requests.Session();s.headers['X-Aria-Token']=s.get(URL+'/api/config').json()['token']
with (ROOT/'tests/audio-container-test.mp4').open('rb') as f:
    sid=s.post(URL+'/api/upload',files={'file':('audio-container-test.mp4',f)}).json()['source_id']
r=s.post(URL+'/api/jobs',json={'source_id':sid,'action':'original'});r.raise_for_status();jid=r.json()['id']
for _ in range(60):
    result=s.get(URL+'/api/jobs/'+jid).json()
    if result['state'] in ('complete','failed'):break
    time.sleep(1)
assert result['state']=='complete' and result['remuxed'],result
files=[ROOT/'tests/audio-container-test.mp4',ROOT/'data'/jid/result['export']]
hashes=[]
for index,source in enumerate(files):
    dest=ROOT/f'tests/container-stream-{index}.aac'
    subprocess.run([str(ROOT/'bin/ffmpeg.exe'),'-hide_banner','-loglevel','error','-y','-i',str(source),'-vn','-c:a','copy','-f','adts',str(dest)],check=True)
    hashes.append(hashlib.sha256(dest.read_bytes()).hexdigest())
assert hashes[0]==hashes[1]
report={'id':jid,'audio_bits_identical':True,'removed_video':True,'format':result['original_format']}
(ROOT/'tests/container-verification.json').write_text(json.dumps(report,indent=2),'utf-8')
print(json.dumps(report))
