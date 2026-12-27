#!/usr/bin/env python3
"""Build the pinned native package corpus for one ABI into store.py's publish result layout."""
import hashlib,json,os,pathlib,re,subprocess,sys,tomllib,zipfile,shutil
from native_dependencies import dependency_order, patch_android_native_sdk
BUILD,SOURCE,INPUTS,RESULT,PROFILE,ABI,SHARD,SHARDS=sys.argv[1:]
source,inputs,result=map(pathlib.Path,(SOURCE,INPUTS,RESULT));result.mkdir(parents=True,exist_ok=True)
patch_android_native_sdk(source/'tools/android_native_sdk.py')
if not 0 <= int(SHARD) < int(SHARDS) or not inputs.is_dir() or not list(inputs.glob('*.smod')):raise SystemExit('invalid shard or missing mod inputs')
for index,package in enumerate(sorted(inputs.glob('*.smod'))):
 if index % int(SHARDS) != int(SHARD):continue
 digest=hashlib.sha256(package.read_bytes()).hexdigest();job=f'{digest[:32]}.{ABI}';mod_id,version=package.stem,'0.0.0'
 try:
  with zipfile.ZipFile(package) as archive:
   name='sunrise-mod.toml' if 'sunrise-mod.toml' in archive.namelist() else 'horizon-mod.toml';manifest=tomllib.loads(archive.read(name).decode('utf-8'))
  mod_id,version=manifest['id'],manifest['version']
  if not re.fullmatch(r'[a-z0-9][a-z0-9_]{0,63}',mod_id):raise ValueError(f'invalid mod id {mod_id!r}')
  out=result/'work'/mod_id;shutil.rmtree(out,ignore_errors=True);dependencies=dependency_order(package,sorted(inputs.glob('*.smod')));command=[sys.executable,str(source/'tools/android_native_sdk.py'),'mods',str(out),*map(str,dependencies),'--profile',PROFILE,'--abi',ABI]
  env={**os.environ,'RUSTFLAGS':'-C prefer-dynamic','SUNRISE_GAME_BUILD_ID':BUILD,'SUNRISE_ANDROID_BUILD_COMMIT':BUILD}
  if (source/'.unstaged').is_dir():env.update(SUNRISE_UNSTAGED_SOURCE=str(source/'.unstaged'),SUNRISE_ANDROID_PATCH=str(source/'target/host-tools/release/sunrise-android-patch'),SUNRISE_ANDROID_PATCH_HOME=str(source/'.android-patch-home'))
  built=subprocess.run(command,cwd=source,env=env,capture_output=True,text=True,timeout=5400)
  if built.returncode:raise RuntimeError((built.stdout+'\n'+built.stderr).strip()[-4000:] or f'android_native_sdk.py exited {built.returncode}')
  record=json.loads((out/'native-mods.json').read_text(encoding='utf-8'));row=next(item for item in record['libraries'] if item.get('mod')==mod_id);library=out/row['file']
  if not library.is_file() or hashlib.sha256(library.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('library missing or native-mods.json SHA-256 mismatch')
  (result/f'{job}.so').write_bytes(library.read_bytes());status={'build':BUILD,'source':digest,'abi':ABI,'id':mod_id,'version':version,'state':'done','library':row['file'],'identity':row['identity'],'sha256':row['sha256'],'size':library.stat().st_size};print(f'{mod_id}: built ({job})',flush=True)
 except Exception as error:
  message=str(error);status={'build':BUILD,'source':digest,'abi':ABI,'id':mod_id,'version':version,'state':'failed','error':message[:600],'settled':bool(re.search(r'error\[E\d{4}\]|could not compile `smod-',message))};print(f'{mod_id}: failed: {message[-600:]}',flush=True)
 (result/f'{job}.status.json').write_text(json.dumps(status),encoding='utf-8')
