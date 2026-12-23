"""Machine-local discovery. No user paths are embedded in a release."""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil

ROOT=Path(__file__).resolve().parent
LOCAL=ROOT/'machine.local.json'

def known_folder(folder_id, fallback):
    if os.name=='nt':
        buf=ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None,folder_id,None,0,buf)==0:
            return Path(buf.value)
    return Path.home()/fallback

def steam_games():
    roots=[]
    if os.name=='nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam') as k:
                roots.append(Path(winreg.QueryValueEx(k,'SteamPath')[0]))
        except OSError: pass
    roots.append(Path(os.environ.get('ProgramFiles(x86)',r'C:\Program Files (x86)'))/'Steam')
    libraries=list(roots)
    for root in roots:
        vdf=root/'steamapps/libraryfolders.vdf'
        if vdf.is_file():
            for name in re.findall(r'"path"\s+"([^"]+)"',vdf.read_text(encoding='utf-8-sig',errors='replace')):
                libraries.append(Path(name.replace('\\\\','\\')))
    return [x/'steamapps/common/assettocorsa' for x in libraries]

def resolve(local=LOCAL):
    cfg=json.loads(local.read_text(encoding='utf-8-sig')) if local.is_file() else {}
    games=steam_games()
    doc=known_folder(5,'Documents')/'Assetto Corsa'
    cm=[known_folder(16,'Desktop')/'Content Manager.exe',Path.home()/'Downloads/Content Manager.exe']
    if found:=shutil.which('Content Manager.exe'): cm.append(Path(found))
    def pick(env,key,default):
        return Path(os.environ.get(env) or cfg.get(key) or default).expanduser().resolve()
    return (pick('AC_GAME_DIR','game',next((g for g in games if (g/'acs.exe').is_file()),games[0])),
            pick('AC_DOCUMENTS','documents',doc),
            pick('AC_CONTENT_MANAGER','cm',next((x for x in cm if x.is_file()),cm[0])))

GAME,DOCUMENTS,CM=resolve()
CFG=DOCUMENTS/'cfg'
