"""Reversible per-session CSP settings, extra permissions and local telemetry apps."""
import json
from pathlib import Path
from configparser import ConfigParser
from datetime import datetime
from interface import GAME, CFG
from ground import SURFACE, surface_text, FOLDER, TRACK
from ground import OBJECTIVE_SURFACE, OBJECTIVE_TRACK
from bridges import MANIFEST, lua_exporter, python_exporter

ROOT=Path(__file__).resolve().parent
JOURNAL=ROOT/'robot-staging.json'
LUA=GAME/'apps/lua/HandlingRobotData'
PY=GAME/'apps/python/HandlingRobotData'
AI=CFG/'extension/new_behaviour.ini'
GUI=CFG/'extension/gui.ini'
ALLOWED=(AI,GUI,SURFACE,CFG/'python.ini',LUA/'manifest.ini',LUA/'HandlingRobotData.lua',PY/'HandlingRobotData.py',CFG/'video.ini')

GROUND_MODEL=FOLDER/(TRACK+'.kn5')
GENERAL=CFG/'extension/general.ini'
# Journal indices must remain stable, including during recovery from a normal launcher.
ALLOWED=ALLOWED+(GROUND_MODEL,CFG/'audio.ini',GENERAL,OBJECTIVE_SURFACE)

def split_ground(model,left,right):
    # Separate the existing tiles at world X=0 without modifying vertices or offsets.
    for x in range(0,1000,200):
        for z in range(0,2000,200):
            name=f'1ROAD_{x:04}_{z:04}'.encode()
            if model.count(name)!=1: raise ValueError('Unexpected flat ground tile layout')
            model=model.replace(name,name.replace(b'ROAD',b'LEFT'))
    ini=surface_text(right)+'\n'+surface_text(left).replace('SURFACE_0','SURFACE_1').replace('KEY=ROAD','KEY=LEFT')
    return model,ini.encode('ascii')

def read(path):
    return path.read_bytes() if path.exists() else None

def overrides(path, values):
    from session import encode
    cfg=ConfigParser(interpolation=None,strict=False,inline_comment_prefixes=(';',))
    cfg.optionxform=str
    cfg.read(path,encoding='utf-8-sig')
    for section, changes in values.items():
        if not cfg.has_section(section):
            cfg.add_section(section)
        cfg[section].update(changes)
    return encode(cfg)

def materialize(changes):
    from session import replace
    entries=[]
    for path,data in changes.items():
        if path not in ALLOWED: raise ValueError(path)
        before=read(path)
        if path.parent in (PY,LUA) and before is not None and data!=before:
            raise FileExistsError(path)
        entries.append([ALLOWED.index(path),None if before is None else before.hex(),data.hex()])
    with JOURNAL.open('x') as f:
        json.dump(entries,f)
    for path,data in changes.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        replace(path,data)

def recover():
    from session import replace
    if not JOURNAL.exists(): return
    conflicts=[]
    entries=json.loads(JOURNAL.read_text())
    objective=any(ALLOWED[index]==OBJECTIVE_SURFACE for index,_,_ in entries)
    for index,old,new in reversed(entries):
        path=ALLOWED[index]
        before=None if old is None else bytes.fromhex(old)
        current=read(path)
        if current==before: continue
        expected=bytes.fromhex(new)
        if current!=expected:
            # CM normalizes FPS precision and may reapply texture filtering.
            if path==CFG/'video.ini' and current and before and video_normalization(expected,current,before,objective):
                side=ROOT/'session-history'
                side.mkdir(exist_ok=True)
                (side/datetime.now().strftime('video_%Y%m%d_%H%M%S_%f.ini')).write_bytes(current)
            else:
                conflicts.append(str(path))
                continue
        if before is None: path.unlink()
        else: replace(path,before)
    for folder in (PY,LUA):
        if folder.exists() and not any(folder.iterdir()): folder.rmdir()
    if conflicts:
        raise RuntimeError('Settings changed during the run. Originals retained in robot-staging.json for '+', '.join(conflicts))
    JOURNAL.unlink()

def video_normalization(expected,current,before,objective=False):
    def video(data):
        cfg=ConfigParser(interpolation=None,strict=False,inline_comment_prefixes=(';',))
        cfg.read_string(data.decode('utf-8-sig'))
        return {section:dict(cfg[section]) for section in cfg.sections()}
    a,b,c=map(video,(expected,current,before))
    try:
        # CM can add its window position on the first small-window session.
        placement=b['VIDEO'].get('_ext_placement','')
        if (objective and '_ext_placement' not in a['VIDEO'] and '_ext_placement' not in c['VIDEO']
                and '_w960_h540_' in placement and a['VIDEO'].get('width')=='960'
                and a['VIDEO'].get('height')=='540'):
            b['VIDEO'].pop('_ext_placement')
        if abs(float(a['VIDEO'].pop('fps_cap_ms'))-float(b['VIDEO'].pop('fps_cap_ms')))>1e-5:
            return False
        if b['VIDEO'].pop('anisotropic') not in (a['VIDEO'].pop('anisotropic'),c['VIDEO']['anisotropic']):
            return False
    except (KeyError,ValueError): return False
    return a==b

def stage(minimal=True,dashboard=False,split_mu=None,temporary_mu=None,*,objective=False):
    if not (GAME/'dwrite.dll').is_file():
        raise RuntimeError('Install Custom Shaders Patch through Content Manager')
    layout,lua=lua_exporter()
    py_layout,py=python_exporter()
    surface_path=OBJECTIVE_SURFACE if objective else SURFACE
    if objective:
        if split_mu or temporary_mu is not None:
            raise ValueError('Objective testing requires the reference surface')
        lua=lua.replace(repr(TRACK),repr(OBJECTIVE_TRACK))
        py=py.replace(repr(TRACK),repr(OBJECTIVE_TRACK))
        if repr(OBJECTIVE_TRACK) not in lua or repr(OBJECTIVE_TRACK) not in py:
            raise RuntimeError('Unexpected telemetry app track guard')
    surface=surface_path.read_bytes()
    if surface.count(b'WAV_PITCH=0')!=1:
        raise RuntimeError('Check the installed flat ground WAV_PITCH')
    if split_mu:
        model,surface=split_ground(GROUND_MODEL.read_bytes(),*split_mu)
    elif temporary_mu is not None:
        from ground import read_mu
        read_mu()
        surface=surface_text(temporary_mu).encode('ascii')
    surface=surface.replace(b'WAV_PITCH=0',b'WAV_PITCH=extended-0')
    surface+=b'\r\n[_EXTRA_PERMISSIONS]\r\nALLOW_CUSTOM_AI_MANIPULATION=1\r\n'
    toggle=str(int(minimal))
    # CSP 0.3.1 shows purple fallback materials without textures. Keep tone
    # mapping active as well so the sunlit asphalt retains detail.
    changes={
        AI:overrides(AI,{'BASIC':{'ENABLED':'1'},'CUSTOM_AI':dict(ENABLED='1',DISABLE_PYTHON_APPS='0',
                                                        DISABLE_TEXTURES='0',DISABLE_AUDIO='0')}),
        GENERAL:overrides(GENERAL,{'OPTIMIZATIONS':dict(MULTITHREADED_LOADING='0')}),
        GUI:overrides(GUI,{'BASIC':dict(ENABLED='1',FORCE_START='0',HIDE_UI='0' if dashboard else toggle)}),
        surface_path:surface,
        CFG/'python.ini':overrides(CFG/'python.ini',{'HANDLINGROBOTDATA':{'ACTIVE':'1'}}),
        LUA/'manifest.ini':MANIFEST.encode(),LUA/'HandlingRobotData.lua':lua.encode(),
        PY/'HandlingRobotData.py':py.encode()}
    if minimal:
        # Keep CSP's normal audio initialization path and mute only the master level.
        changes[CFG/'audio.ini']=overrides(CFG/'audio.ini',{'LEVELS':dict(MASTER='0')})
        changes[CFG/'video.ini']=overrides(CFG/'video.ini',{
            'VIDEO':dict(FULLSCREEN='0',WIDTH='960',HEIGHT='540',SHADOW_MAP_SIZE='512',AASAMPLES='1',
                         FPS_CAP_MS='8.33333333333333',VSYNC='0'),
            'POST_PROCESS':dict(ENABLED='1'),'EFFECTS':dict(SMOKE='0')})
    if split_mu: changes[GROUND_MODEL]=model
    materialize(changes)
    return {'lua':layout,'python':py_layout}
