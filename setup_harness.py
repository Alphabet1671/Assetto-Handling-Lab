"""Offline, in-place Windows setup. Never starts AC or modifies existing content."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from configparser import ConfigParser
from locations import ROOT, LOCAL, GAME, DOCUMENTS, CM

VERSION='0.6.1'
LD_REVISION='57935b7d7b15cce2532a593afba66728dc0927fe'
LD_SHA256='df453e0b74309bc425f92e659f7d9bedc99a74496bbe961b2c279817961f56d5'
LD_WRITER=ROOT/'.mdf-env'/'ldparser'/LD_REVISION/'ldparser.py'


def install_ld_writer():
    """Install the optional upstream writer separately from the GPLv2 distribution."""
    import urllib.request
    if LD_WRITER.is_file() and digest(LD_WRITER)==LD_SHA256:
        return
    url=f'https://raw.githubusercontent.com/gotzl/ldparser/{LD_REVISION}/ldparser.py'
    with urllib.request.urlopen(url,timeout=30) as response:
        source=response.read(256*1024)
    if hashlib.sha256(source).hexdigest()!=LD_SHA256:
        raise RuntimeError('Unexpected ldparser download. No writer installed.')
    LD_WRITER.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=LD_WRITER.parent,delete=False) as f:
        temp=Path(f.name)
        f.write(source)
    try:
        os.replace(temp,LD_WRITER)
    finally:
        temp.unlink(missing_ok=True)
    print('Installed LD writer',LD_REVISION)


def check_ld_writer():
    if not LD_WRITER.is_file() or digest(LD_WRITER)!=LD_SHA256:
        raise RuntimeError('LD writer missing or changed. Run setup.cmd analysis.')


STATE=ROOT/'install-state.local.json'
TRACK='flat_test_ground'
MODE='handling-lab'
TRACK_FILES='flat_ground.version flat_test_ground.kn5 map.png models.ini data/cameras.ini data/crew.ini data/lighting.ini data/map.ini data/surfaces.ini ui/outline.png ui/preview.png ui/ui_track.json'.split()
MODE_FILES='manifest.ini description.txt mode.lua settings.ini'.split()
SUBDIRS={'track':Path('content/tracks')/TRACK,'mode':Path('extension/lua/new-modes')/MODE}
FILES={'track':TRACK_FILES,'mode':MODE_FILES}
ASSETS=ROOT/'assets'/TRACK
if not ASSETS.exists(): ASSETS=ROOT/'build'/TRACK
SOURCES={'track':ASSETS,'mode':ROOT/'cm-mode'}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_json(path,data):
    temp=path.with_name(path.name+'.tmp')
    with temp.open('x',encoding='utf-8') as fp:
        json.dump(data,fp,indent=2)
    os.replace(temp,path)

def ensure_closed():
    if (ROOT/'session-backup').exists() or (ROOT/'robot-staging.json').exists():
        raise RuntimeError('Close AC and run robot.cmd restore before changing the installation.')
    from session import simulator_pid
    if simulator_pid(): raise RuntimeError('Close the current AC practice first.')

def requirements(game,docs,cm):
    if os.name!='nt' or sys.version_info<(3,11) or sys.maxsize<=2**32:
        raise RuntimeError('64-bit Windows Python 3.11 or newer is required.')
    if not cm.is_file() or cm.name.lower()!='content manager.exe':
        raise RuntimeError('Content Manager.exe was not found. Supply --cm with its full path.')
    paths=[game/'acs.exe',game/'cfg/race.ini',game/'dwrite.dll',game/'extension/config/data_manifest.ini',
           game/'extension/internal/lua-sdk/ac_apps/lib.lua',game/'apps/python/system/acsys.py',
           *(docs/'cfg'/n for n in ['race.ini','assists.ini','controls.ini','video.ini'])]
    missing=[str(p) for p in paths if not p.is_file()]
    if missing: raise RuntimeError('Missing files. Check --game, --documents, CSP and first-run setup.\n'+'\n'.join(missing))
    cfg=ConfigParser(interpolation=None,strict=False)
    cfg.read(game/'extension/config/data_manifest.ini',encoding='utf-8-sig')
    build=cfg.get('VERSION','SHADERS_PATCH_BUILD',fallback='unknown')
    print('CSP build',build,'(tested build 4302)')
    if not (game/'content/cars/lotus_elise_sc/skins').is_dir():
        print('Warning: Lotus Elise SC is unavailable. Specify an installed car with --car.')
    # Exercise both SDK parsers in the selected environment before copying any files.
    env={**os.environ,'AC_GAME_DIR':str(game),'AC_DOCUMENTS':str(docs),'AC_CONTENT_MANAGER':str(cm)}
    subprocess.run([sys.executable,'-S','-B','run.py','channels'],cwd=ROOT,env=env,check=True)
    for d in [ROOT,game/'apps/lua',game/'apps/python',game/'content/tracks',docs/'cfg',docs/'cfg/extension']:
        while not d.exists(): d=d.parent
        with tempfile.NamedTemporaryFile(dir=d,prefix='.handling-write-test-'): pass

def state_for(game):
    if not STATE.exists(): return {'game':str(game),'owned':{}}
    data=json.loads(STATE.read_text(encoding='utf8'))
    if Path(data['game'])!=game: raise RuntimeError('This folder is bound to a different AC root. Uninstall there first.')
    return data

def hashes(folder,kind):
    if folder.is_symlink() or (hasattr(folder,'is_junction') and folder.is_junction()):
        raise RuntimeError('Refusing to manage a linked content folder.')
    return {rel:digest(folder/rel) for rel in FILES[kind]}

def matches(folder,kind,source):
    try:
        actual=hashes(folder,kind)
        expected=hashes(source,kind)
        if kind=='track':
            from ground import read_mu
            read_mu(folder/'data/surfaces.ini')
            # Friction is the only user-settable entry that can differ on reinstall.
            def base(file):
                return [x for x in file.read_bytes().splitlines() if not x.startswith(b'FRICTION=')]
            if base(folder/'data/surfaces.ini')!=base(source/'data/surfaces.ini'): return False
            actual.pop('data/surfaces.ini')
            expected.pop('data/surfaces.ini')
        return actual==expected
    except (OSError,ValueError,KeyError): return False

def install(game,docs,cm,mode):
    state=state_for(game)
    pending=[]
    for k in (['track','mode'] if mode else ['track']):
        src=SOURCES[k]
        dst=game/SUBDIRS[k]
        if not src.is_dir(): raise RuntimeError('Missing release assets. Extract the entire release ZIP. Developers can rebuild with build_ground.py.')
        expected=hashes(src,k)
        if dst.exists():
            if k=='mode' and not matches(dst,k,src) and k in state['owned']:
                previous=state['owned'][k]
                if (not dst.is_symlink() and set(previous)<=set(MODE_FILES)
                        and all((dst/n).is_file() and not (dst/n).is_symlink() and digest(dst/n)==v for n,v in previous.items())
                        and all(not (dst/n).exists() for n in set(MODE_FILES)-set(previous))):
                    from session import replace
                    for n in MODE_FILES:
                        replace(dst/n,(src/n).read_bytes())
                    state['owned'][k]=expected
                    write_json(STATE,state)
                    print('Updated owned mode',dst)
            if not matches(dst,k,src): raise RuntimeError('Different existing content, left untouched: '+str(dst))
            print('Reusing',dst)
        else: pending.append((k,src,dst,expected))
    for k,src,dst,expected in pending:
        dst.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dst.parent,prefix='.handling-') as tmp:
            staged=Path(tmp)/dst.name
            for rel in FILES[k]:
                (staged/rel).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(src/rel,staged/rel)
            if hashes(staged,k)!=expected: raise RuntimeError('Copy verification failed for '+k)
            staged.rename(dst)
        state['owned'][k]=expected
        write_json(STATE,state)
        print('Installed',dst)
    write_json(LOCAL,dict(game=str(game),documents=str(docs),cm=str(cm)))
    print('Ready. Keep this Windows folder and use robot.cmd for automated practice.')

def remove(game):
    state=state_for(game)
    for kind in list(state['owned']):
        path=game/SUBDIRS[kind]
        if path.exists():
            files={x.relative_to(path).as_posix() for x in path.rglob('*') if x.is_file()}
            if (files!=set(FILES[kind]) or any(x.is_symlink() or
                 (hasattr(x,'is_junction') and x.is_junction()) for x in path.rglob('*'))
                 or hashes(path,kind)!=state['owned'][kind]):
                print('Kept modified folder',path)
                continue
            for rel in FILES[kind]: (path/rel).unlink()
            for sub in ('data','ui'):
                p=path/sub
                if p.is_dir() and not any(p.iterdir()): p.rmdir()
            if not any(path.iterdir()): path.rmdir()
            print('Removed owned files from',path)
        del state['owned'][kind]
        write_json(STATE,state)
    if not state['owned']:
        STATE.unlink(missing_ok=True)
        LOCAL.unlink(missing_ok=True)
    print('Kept recordings, user presets, external software and pre-existing content.')
    return 1 if state['owned'] else 0

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['install','doctor','uninstall','mdf','analysis','objective'])
    p.add_argument('--game',type=Path,default=GAME)
    p.add_argument('--documents',type=Path,default=DOCUMENTS)
    p.add_argument('--cm',type=Path,default=CM)
    p.add_argument('--mode',action='store_true',help='Include the Handling Lab custom driving mode')
    p.add_argument('--auto',action='store_true',help='Install the stock CM pre-drive command with the mode')
    args=p.parse_args()
    game,docs,cm=(x.expanduser().resolve() for x in (args.game,args.documents,args.cm))
    if args.action in ('mdf','analysis','objective'):
        target=ROOT/'.mdf-env'
        if not (target/'Scripts/python.exe').is_file():
            subprocess.run([sys.executable,'-m','venv',str(target)],check=True)
        subprocess.run([str(target/'Scripts/python.exe'),'-m','pip','install','--only-binary=:all:',
                        'asammdf==8.8.35',*(['scipy','matplotlib'] if args.action=='analysis' else []),
                        *(['reportlab>=4.2,<6','pillow>=10','pandas>=2.2,<4','numpy>=2,<3']
                          if args.action=='objective' else [])],check=True)
        if args.action=='analysis':
            install_ld_writer()
        return 0
    ensure_closed()
    from cm_hook import configure
    if args.action=='uninstall':
        configure(False)
        return remove(game)
    if args.auto: args.mode=True
    print('Handling Lab',VERSION,'\nAC',game,'\nDocuments',docs,'\nContent Manager',cm)
    requirements(game,docs,cm)
    if args.action=='install': install(game,docs,cm,args.mode)
    for k in ('track','mode'):
        dst=game/SUBDIRS[k]
        ok=dst.is_dir() and matches(dst,k,SOURCES[k])
        print(k, 'OK' if ok else 'absent or different')
        if not ok and (k=='track' or args.mode): raise RuntimeError('Check installation of '+k)
    with tempfile.NamedTemporaryFile(dir=game/SUBDIRS['track']/'data',prefix='.handling-write-test-'): pass
    if args.action=='install' and args.auto: configure(True)
    print('Preflight complete. Live simulation has not been started.')
    return 0

if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e:
        sys.exit('Setup stopped: '+str(e))
