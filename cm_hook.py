"""Install one reversible pre-drive command in a closed Content Manager profile."""
import os
from pathlib import Path
import subprocess
import tempfile
import zlib

from locations import ROOT

KEY = b'Settings.DriveSettings.PreCommand\t'
PROFILE = Path(os.getenv('LOCALAPPDATA', '.'))/'AcTools Content Manager'/'Values.data'


def unpack(blob):
    if blob.startswith(b'\x0b'):  # CM LZF
        data = bytearray()
        i = 1
        while i < len(blob):
            code = blob[i]
            i += 1
            if code < 32:
                size = code+1
                if i+size > len(blob):
                    raise ValueError('Short CM preferences block')
                data.extend(blob[i:i+size])
                i += size
            else:
                length = code >> 5
                if length == 7:
                    length += blob[i]
                    i += 1
                distance = ((code & 31) << 8) + blob[i] + 1
                i += 1
                if distance > len(data):
                    raise ValueError('Invalid CM preferences')
                for _ in range(length+2):
                    data.append(data[-distance])
        return bytes(data)
    if blob.startswith(b'\0'):
        return zlib.decompress(blob[1:], -15)
    return blob


def command():
    path = str(ROOT/'cm_start.cmd')
    if any(c in path for c in '%!^&"|\r\n'):
        raise ValueError('Choose an installation folder without shell metacharacters')
    return ('call "'+path+'"').replace('\\','\\\\').encode('utf-8')


def change(blob, enable):
    data = unpack(blob)
    if not data.startswith(b'version: 2\n'):
        raise ValueError('Unsupported CM preferences format')
    lines = data.split(b'\n')
    hits = [i for i,line in enumerate(lines) if line.startswith(KEY)]
    if len(hits)>1:
        raise ValueError('Duplicate CM pre-drive preference')
    old = lines[hits[0]][len(KEY):] if hits else b''
    if old == (command() if enable else b''):
        return blob
    if enable:
        if old:
            raise ValueError('CM already has a pre-drive command. Left it intact. See CM_MODE.md.')
        if hits:
            lines[hits[0]] = KEY+command()
        else:
            lines.append(KEY+command())
    elif old == command():
        lines.pop(hits[0])
    else:
        return blob
    encoded = b'\n'.join(lines)
    packer = zlib.compressobj(wbits=-15)
    result = b'\0'+packer.compress(encoded)+packer.flush()
    if unpack(result) != encoded:
        raise ValueError('CM preferences verification failed')
    return result


def configure(enable, path=PROFILE):
    if not path.is_file() and not enable:
        return
    def ensure_closed():
        running = subprocess.check_output(['tasklist','/FI','IMAGENAME eq Content Manager.exe','/FO','CSV','/NH'],
                                          creationflags=subprocess.CREATE_NO_WINDOW)
        if b'"content manager.exe"' in running.lower():
            raise RuntimeError('Close Content Manager before changing the pre-drive command.')
    ensure_closed()
    original = path.read_bytes()
    updated = change(original, enable)
    if updated == original:
        return
    backup = path.with_name('Values.before-handling-lab.data')
    if not backup.exists():
        with backup.open('xb') as f:
            f.write(original)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(updated)
    try:
        ensure_closed()
        if original != path.read_bytes():
            raise RuntimeError('CM preferences changed during setup')
        os.replace(f.name,path)
    finally:
        Path(f.name).unlink(missing_ok=True)
    print('Handling Lab pre-drive command', 'enabled' if enable else 'removed')
