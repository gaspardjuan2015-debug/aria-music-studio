"""Refresh small application changes without recompressing unchanged multi-GB CUDA DLLs.
Rebuilds the central directory, retaining each unchanged entry's compressed bytes.
The resulting ZIP has one visible entry per path; extraction hashes are tested separately.
"""
import copy,hashlib,json,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'release';STAGE=OUT/'Aria Studio GPU Portable'
ARCHIVE=OUT/'AriaStudio-1.3.1-Windows-x64-GPU-Portable.zip'
if any((STAGE/'data').glob('*')) or any((STAGE/'runtime-cache').glob('*')): raise RuntimeError('Staging must contain no user data or runtime caches')
manifest_path=STAGE/'portable-manifest.json'
BASE=ARCHIVE if ARCHIVE.exists() else OUT/'AriaStudio-1.3.0-Windows-x64-GPU-Portable.zip'
with zipfile.ZipFile(BASE) as z: manifest=json.loads(z.read(STAGE.name+'/portable-manifest.json'))
manifest['version']='1.3.1-gpu'
changes={}
removed={name for name in manifest['files'] if name.startswith('models/htdemucs_ft/')}
for name in removed:manifest['files'].pop(name)
removed={STAGE.name+'/'+name for name in removed}
sources={name:ROOT/name for name in ('app.py','worker.py','hardware.py','instrument_pitch.py','scnet_engine.py','README.md','CHANGELOG.md')}
sources['MODEL-SELECTION.md']=ROOT/'docs/MODEL-SELECTION.md'
sources['VERIFICATION.md']=ROOT/'docs/VERIFICATION.md'
sources['使用說明.txt']=ROOT/'packaging/portable-readme.txt'
sources['launcher.py']=ROOT/'packaging/launcher.py'
for folder,target in (('web','web'),('models','models'),('vendor_scnet','vendor_scnet'),('packaging','source/packaging')):
    for p in (ROOT/folder).rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:
            sources[target+'/'+p.relative_to(ROOT/folder).as_posix()]=p
for name,path in sources.items():
    data=path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if manifest['files'].get(name)!=digest:
        dest=STAGE/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        manifest['files'][name]=digest;changes[name]=data
data=json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
manifest_path.write_bytes(data);changes['portable-manifest.json']=data
changes={STAGE.name+'/'+k:v for k,v in changes.items()}
temp=ARCHIVE.with_suffix('.refresh.tmp')
with zipfile.ZipFile(BASE,'r') as src,zipfile.ZipFile(temp,'w',allowZip64=True) as dst:
    entries=sorted(src.infolist(),key=lambda x:x.header_offset)
    for i,entry in enumerate(entries):
        if entry.filename in changes or entry.filename in removed:continue
        end=entries[i+1].header_offset if i+1<len(entries) else src.start_dir
        remaining=end-entry.header_offset
        src.fp.seek(entry.header_offset)
        info=copy.copy(entry);info.header_offset=dst.fp.tell()
        while remaining:
            chunk=src.fp.read(min(8*1024*1024,remaining))
            if not chunk:raise RuntimeError('Unexpected end of source ZIP')
            dst.fp.write(chunk);remaining-=len(chunk)
        dst.filelist.append(info);dst.NameToInfo[info.filename]=info
    dst.start_dir=dst.fp.tell();dst._didModify=True
    for name,data in changes.items():dst.writestr(name,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
with zipfile.ZipFile(temp) as check:
    assert len(check.namelist())==len(set(check.namelist()))
    for name,data in changes.items():assert check.read(name)==data
temp.replace(ARCHIVE)
with ARCHIVE.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
result={'zip':str(ARCHIVE),'bytes':ARCHIVE.stat().st_size,'sha256':digest,
        'unpacked_bytes':sum(p.stat().st_size for p in STAGE.rglob('*') if p.is_file())}
(OUT/'gpu-build-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(result,ensure_ascii=True,indent=2))
