import json
from pathlib import Path
import soundfile as sf
ROOT=Path(__file__).resolve().parents[1]
p=ROOT/'data/caeb0f61bb02454493ad9d6d7db2708d'
s=json.loads((p/'status.json').read_text('utf-8'))
original=sf.info(p/'original.wav');preview=sf.info(p/'preview.wav');export=sf.info(p/s['export'])
assert s['state']=='complete'
assert original.frames==preview.frames==export.frames
assert export.subtype=='PCM_24'
report={'source':'https://www.youtube.com/watch?v=YE7VzlLtp-4','title':s['title'],
    'duration_seconds':original.duration,'frames':original.frames,'download_bytes':(p/'download.webm').stat().st_size,
    'elapsed_seconds':s['elapsed'],'semitones':-2,'output_subtype':export.subtype,'complete':True}
(ROOT/'tests/url-verification.json').write_text(json.dumps(report,indent=2),'utf-8')
print(json.dumps(report,indent=2))
