from pathlib import Path
import zipfile,json,hashlib,subprocess,os,time,urllib.request
root=Path(__file__).resolve().parents[1];target=root.parent/'SCNet 中文 最終驗證';target.mkdir(exist_ok=True)
package=target/'Aria Studio GPU Portable';assert not package.exists(),'Preserve existing QA folder'
archive=root/'release/AriaStudio-1.2-Windows-x64-GPU-Portable.zip'
with zipfile.ZipFile(archive) as z:
 assert all((target/n).resolve().is_relative_to(target.resolve()) for n in z.namelist())
 assert not any('/htdemucs_ft/' in n for n in z.namelist())
 z.extractall(target)
print('Extracted final SCNet ZIP',flush=True)
m=json.loads((package/'portable-manifest.json').read_text('utf-8'))
for name,digest in m['files'].items():
 with (package/name).open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==digest,name
assert not any((package/'data').glob('*')) and not any((package/'runtime-cache').glob('*'))
env=os.environ.copy()
for k in list(env):
 if k.upper().startswith('PYTHON') or k.upper() in ['VIRTUAL_ENV','CONDA_PREFIX']:env.pop(k,None)
env.update(PATH=os.environ['SystemRoot']+'/System32',HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',NO_PROXY='127.0.0.1,localhost',USERNAME='aria-test')
subprocess.run([str(package/'Aria Studio.exe'),'--no-browser'],env=env,cwd=package,check=True)
for _ in range(400):
 try:
  record=json.loads((package/'runtime-cache/instance.json').read_text('utf-8'));url='http://127.0.0.1:'+str(record['port'])
  c=json.load(urllib.request.urlopen(url+'/api/config',timeout=1))
  if c['root']==str(package):break
 except Exception:pass
 time.sleep(.2)
else:raise RuntimeError('Startup timeout')
assert c['version']=='1.2.0' and c['instrument_model']['id']=='scnet_xl_ihf' and c['instrument_model']['ready'] and c['hardware']['mode']=='cuda',c
report={'root':str(package),'url':url,'files_verified':len(m['files']),'clean_before_start':True,'offline_start':True,'second_machine_tested':False}
(root/'tests/stems-extraction.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(report,ensure_ascii=True),flush=True)
subprocess.run([str(package/'runtime/python.exe'),'-I',str(root/'tests/verify_stems.py'),url,str(root/'tests/stems-portable-verification.json')],env=env,cwd=package,check=True)
print('FINAL PACKAGE PASS',flush=True)
