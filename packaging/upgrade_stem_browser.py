"""Update an idle portable installation without changing runtime, models or data."""
from pathlib import Path
import hashlib,json,shutil,subprocess,time
import requests
ROOT=Path(__file__).resolve().parents[1]
current=(ROOT/'release/Aria Studio Portable').resolve();stage=(ROOT/'release/Aria Studio GPU Portable').resolve()
backup=current/'backup-1.2.1-stem-browser-20260922'
assert current.parent==stage.parent==ROOT/'release' and not backup.exists()
process_output=subprocess.check_output(['powershell','-NoProfile','-Command',"[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' } | Select-Object CommandLine | ConvertTo-Json -Compress"],text=True,encoding='utf-8-sig')
processes=json.loads(process_output) if process_output.strip() else []
if isinstance(processes,dict):processes=[processes]
for process in processes:
 cmd=process.get('CommandLine') or ''
 if str(current).lower() in cmd.replace('/','\\').lower():
  raise RuntimeError('Installation still has a server/worker process; finish active jobs and stop it before updating')
old=json.loads((current/'portable-manifest.json').read_text('utf-8'));new=json.loads((stage/'portable-manifest.json').read_text('utf-8'))
assert new['version']=='1.3.0-gpu'
for name,digest in new['files'].items():
 if name.startswith(('runtime/','models/','bin/','vendor_scnet/')):assert old['files'][name]==digest,name
names=[name for name,digest in new['files'].items() if old['files'].get(name)!=digest]+['portable-manifest.json']
def inventory():return {p.relative_to(current/'data').as_posix():[p.stat().st_size,p.stat().st_mtime_ns] for p in (current/'data').rglob('*') if p.is_file()}
before=inventory();backup.mkdir()
for name in names:
 target=current/name;assert target.resolve().is_relative_to(current)
 if target.exists():
  dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,dest)
try:
 for name in names:
  dest=current/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(stage/name,dest)
 assert inventory()==before
except Exception:
 for name in names:
  if (backup/name).exists():shutil.copy2(backup/name,current/name)
 raise
(backup/'ROLLBACK.txt').write_text('Stop Aria Studio. Restore the backed-up relative files over the installation. Runtime/models/data were not changed.','utf-8')
subprocess.run([str(current/'Aria Studio.exe'),'--no-browser'],check=True)
s=requests.Session();s.trust_env=False
for _ in range(240):
 try:
  instance=json.loads((current/'runtime-cache/instance.json').read_text('utf-8'));url='http://127.0.0.1:'+str(instance['port']);cfg=s.get(url+'/api/config',timeout=1).json()
  if cfg['root']==str(current) and cfg['version']=='1.3.0':break
 except Exception:pass
 time.sleep(.25)
else:raise RuntimeError('Startup not confirmed; backup retained')
report={'version':cfg['version'],'url':url,'pid':cfg['pid'],'root':str(current),'backup':str(backup),'data_preserved':inventory()==before,'runtime_models_unchanged':True,'changed_files':names}
(ROOT/'tests/stem-browser/upgrade.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(report,ensure_ascii=True),flush=True)
