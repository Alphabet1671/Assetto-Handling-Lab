"""Launch a private practice session with reversible controls and assists."""
from configparser import ConfigParser
from pathlib import Path
from contextlib import contextmanager
import io
from datetime import datetime
import subprocess
import time
import ctypes as C
from urllib.parse import urlencode
import os
from interface import controllers, CFG, GAME
from ground import TRACK, read_mu, set_mu
from ground import OBJECTIVE_TRACK, OBJECTIVE_SURFACE

ROOT = Path(__file__).resolve().parent
BACKUP = ROOT / "session-backup"
native_practice = None
native_error = None
cm_robot = False
cm_result = None


def settings(path):
    cfg = ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";",))
    cfg.optionxform = str
    cfg.read_string(path.read_text(encoding="utf-8-sig"))
    return cfg


def encode(cfg):
    out = io.StringIO()
    cfg.write(out, space_around_delimiters=False)
    return out.getvalue().replace("\n", "\r\n").encode()


def profile(lock, car, devices, track=TRACK, layout=""):
    direct = devices is None
    if direct:
        devices = []
    idx = [i for i, (name, guid) in enumerate(devices) if guid.startswith("bead1234-")]
    if not direct and len(idx) != 1:
        raise OSError("Expected exactly one vJoy device in DirectInput")
    joy = -1 if direct else idx[0]
    if not all(s and s.replace("_","").replace("-","").isalnum() for s in (car, track)) or (
            layout and not layout.replace("_","").replace("-","").isalnum()):
        raise ValueError("Use AC content folder names")
    if not (GAME/"content"/"cars"/car).is_dir() or not (GAME/"content"/"tracks"/track/layout).is_dir():
        raise ValueError("Car or track layout missing")
    if not direct:
        controls = settings(CFG/"controls.ini")
        controls["HEADER"]["INPUT_METHOD"] = "WHEEL"
        controls["CONTROLLERS"] = {}
        for i, (name, guid) in enumerate(devices):
            controls["CONTROLLERS"].update({f"CON{i}": name, f"PGUID{i}": guid})
        for section in controls.sections():
            if "JOY" in controls[section]:
                controls[section]["JOY"] = "-1"
        for axis, section in enumerate(("STEER", "THROTTLE", "BRAKES")):
            controls[section].update(JOY=str(joy), AXLE=str(axis))
            if axis:
                controls[section].update(MIN="-1", MAX="1")
        controls["STEER"].update(LOCK=str(int(lock)), SCALE="1", STEER_GAMMA="1",
                                 STEER_FILTER="0", SPEED_SENSITIVITY="0", FF_GAIN="0")
        controls["BRAKES"]["GAMMA"] = "1"
        controls["GEARUP"].update(JOY=str(joy), BUTTON="0")
        controls["SHIFTER"]["ACTIVE"] = "0"
        controls["ADVANCED"]["COMBINE_WITH_KEYBOARD_CONTROL"] = "0"
    race = settings(GAME/"cfg"/"race.ini")
    race["RACE"].update(TRACK=track, CONFIG_TRACK=layout, MODEL=car, CARS="1")
    if track in (TRACK, OBJECTIVE_TRACK):
        race["DYNAMIC_TRACK"] = dict(SESSION_START="100",SESSION_TRANSFER="100",RANDOMNESS="0",LAP_GAIN="1")
        race["WIND"] = dict(SPEED_KMH_MIN="0",SPEED_KMH_MAX="0",DIRECTION_DEG="0")
        race["GHOST_CAR"].update(RECORDING="0",PLAYING="0")
    race["REMOTE"] = {"ACTIVE":"0"}
    race["REPLAY"]["ACTIVE"] = "0"
    race["CAR_0"].update(MODEL="-", DRIVER_NAME="Robot", SKIN=sorted(
        p.name for p in (GAME/"content"/"cars"/car/"skins").iterdir() if p.is_dir())[0])
    race["SESSION_0"] = dict(NAME="Practice", TYPE="1", DURATION_MINUTES="60",
                             SPAWN_SET="PIT", LAPS="0", STARTING_POSITION="1")
    original=(CFG/"controls.ini").read_bytes() if direct else encode(controls)
    return {"controls.ini": original, "assists.ini": (CFG/"assists.ini").read_bytes(), "race.ini": encode(race)}


def replace(path, data):
    tmp = path.with_suffix(".acrobot.tmp")
    retry = path.suffix.lower()=='.ini' and not cm_robot
    original = path.read_bytes() if retry and path.exists() else None
    with tmp.open("xb") as f:
        f.write(data)
    # CM can briefly hold the settings file open on exit. Never replace a concurrent edit.
    for attempt in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if not retry or attempt==9: raise
            time.sleep(.2)
            if (path.read_bytes() if path.exists() else None)!=original or tmp.read_bytes()!=data:
                raise


def restore():
    from staging import recover
    recover()
    if not BACKUP.exists():
        return
    for name in ("assists.ini", "controls.ini", "race.ini"):
        saved = BACKUP / name
        if not saved.is_file():
            continue
        active = CFG / saved.name
        if active.read_bytes() != saved.read_bytes():
            if active.read_bytes() != saved.with_suffix(".applied").read_bytes():
                if saved.name not in ("race.ini", "assists.ini"):
                    raise RuntimeError(f"{active} edited during test. Original retained at {saved}")
                # Content Manager may regenerate session settings while the simulator runs.
                # Save that version separately before restoring the user's pre-run file.
                side = ROOT / "session-history"
                side.mkdir(exist_ok=True)
                changed = side / datetime.now().strftime(saved.stem+"_%Y%m%d_%H%M%S_%f.ini")
                changed.write_bytes(active.read_bytes())
                print(f"Launcher changes preserved in {changed}", flush=True)
            replace(active, saved.read_bytes())
    for saved in BACKUP.iterdir():
        if saved.name in {s+"."+ext for s in ("controls","assists","race") for ext in ("ini","applied")}:
            saved.unlink()
    (BACKUP/"cm.pid").unlink(missing_ok=True)
    (BACKUP/"mu.txt").unlink(missing_ok=True)
    BACKUP.rmdir()


@contextmanager
def temporary(files):
    BACKUP.mkdir(exist_ok=False)
    try:
        for name, data in files.items():
            (BACKUP/Path(name).with_suffix(".applied")).write_bytes(data)
            (BACKUP/name).write_bytes((CFG/name).read_bytes())
        for name, data in files.items():
            if (name == "controls.ini" or (cm_robot and name=="assists.ini")) and (CFG/name).read_bytes() != data:
                replace(CFG/name, data)
        yield
    finally:
        restore()


def cm_command(exe, race_file):
    return [str(exe), "acmanager://race/config?" + urlencode(
        {"configFile": str(race_file.resolve())})]


def show_mode():
    """Ask CM to show a Quick Drive preset, leaving Go and car choice to the user."""
    from locations import CM
    from setup_harness import SUBDIRS, SOURCES, matches
    if not CM.is_file() or CM.name.lower()!='content manager.exe':
        raise RuntimeError('Set AC_CONTENT_MANAGER to the full path of Content Manager.exe')
    if simulator_pid() or BACKUP.exists():
        raise RuntimeError('Close the current session and restore settings before opening manual mode.')
    if not matches(GAME/SUBDIRS['mode'],'mode',SOURCES['mode']):
        raise RuntimeError('Install the optional mode with setup.cmd install --mode')
    preset=ROOT/'cm-mode'/'Handling Lab.cmpreset'
    uri='acmanager://race/quick?'+urlencode(dict(loadPreset='true',presetFile=str(preset)))
    subprocess.Popen([str(CM),uri],cwd=CM.parent)


def simulator_pid():
    listing = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq acs.exe", "/FO", "CSV", "/NH"],
                                      creationflags=subprocess.CREATE_NO_WINDOW)
    for row in listing.decode(errors="replace").splitlines():
        if row.lower().startswith('"acs.exe",'):
            return int(row.split('"')[3])
    return None


class StartupCrash(RuntimeError):
    """CSP wrote a fresh crash report before the robot took control."""

def startup_dump(folder,since):
    import zipfile
    log=folder/'custom_shaders_patch.log'
    try:
        if log.stat().st_mtime<since: return None
        lines=log.read_text(encoding='utf-8',errors='replace').splitlines()
        if not any('Crashed: unhandled exception' in line for line in lines): return None
        for path in folder.glob('dmp-*.zip'):
            if (path.stat().st_mtime>=since and time.time()-path.stat().st_mtime>3
                    and any('Report file is ready' in line and path.name in line for line in lines)
                    and zipfile.is_zipfile(path)):
                return path
    except OSError: pass
    return None

class Simulator:
    """CM can hand off to an existing window and exit. Track the simulator it started."""
    def __init__(self, pid):
        self.pid=pid
        self.started=time.time()
        self.next_check=time.monotonic()+5.
        self.kernel = C.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.restype = C.c_void_p
        self.handle = C.c_void_p(self.kernel.OpenProcess(0x100000, False, pid))
        if not self.handle:
            raise C.WinError(C.get_last_error())

    def poll(self):
        return None if self.kernel.WaitForSingleObject(self.handle, 0) == 258 else 0

    def check_startup(self):
        if time.monotonic()<self.next_check: return
        self.next_check=time.monotonic()+1
        dump=startup_dump(CFG.parent/'logs',self.started)
        if not dump or self.poll() is not None or (BACKUP/'cm.pid').read_text()!=str(self.pid): return
        # The original process handle is still live. Only close this specific offline
        # practice after CSP has finished writing its own unhandled-exception report.
        self.kernel.OpenProcess.restype=C.c_void_p
        h=C.c_void_p(self.kernel.OpenProcess(0x1001,False,self.pid))
        if not h: return
        try:
            name=C.create_unicode_buffer(32768)
            size=C.c_uint(len(name))
            if (self.kernel.QueryFullProcessImageNameW(h,0,name,C.byref(size))
                    and Path(name.value).resolve()==(GAME/'acs.exe').resolve()
                    and self.poll() is None and self.kernel.TerminateProcess(h,1)):
                self.kernel.WaitForSingleObject(self.handle,5000)
                raise StartupCrash('CSP startup crash, local report '+dump.name)
        finally:
            self.kernel.CloseHandle(h)

    def wait(self):
        try:
            while self.poll() is None:
                time.sleep(.25)
        finally:
            self.kernel.CloseHandle(self.handle)


def launch(lock, car, track, layout, on_launch=None, mu=None, *, direct=False, minimal=True, dashboard=False, split_mu=None):
    global native_error
    import staging
    from locations import CM
    exe = CM
    if not exe.is_file() or exe.name.lower() != "content manager.exe":
        raise RuntimeError("Set AC_CONTENT_MANAGER to the full path of Content Manager.exe")
    if simulator_pid():
        raise RuntimeError("Exit the current AC session first")
    if BACKUP.exists() or staging.JOURNAL.exists():
        raise RuntimeError("An earlier profile is still active. Run restore after exiting AC.")
    objective = track == OBJECTIVE_TRACK
    if objective and (not direct or cm_robot or split_mu or mu is not None or dashboard):
        raise ValueError('Objective practice requires the Python controller and fixed grip')
    if direct and (track not in (TRACK, OBJECTIVE_TRACK) or layout or not on_launch):
        raise ValueError("CSP control requires offline flat ground practice and a controller")
    files = profile(lock, car, None if direct else controllers(), track, layout)
    if cm_robot:
        files['assists.ini']=staging.overrides(CFG/'assists.ini',{'ASSISTS':dict(
            STABILITY_CONTROL='0',AUTO_BRAKE='0',AUTO_SHIFTER='1',AUTO_CLUTCH='1',AUTO_BLIP='1')})
    if dashboard or cm_robot:
        from setup_harness import MODE,SUBDIRS,SOURCES,matches
        if not direct or not matches(GAME/SUBDIRS['mode'],'mode',SOURCES['mode']):
            raise RuntimeError("Install the matching mode first with setup.cmd install --mode")
        files['race.ini']=files['race.ini'].replace(b'[RACE]\r\n',
            ('[RACE]\r\n__CM_CUSTOM_MODE='+MODE+'\r\n').encode(),1)
    if mu is not None and track != TRACK:
        raise ValueError("--mu only applies to the flat test ground")
    with temporary(files):
        if track == TRACK or objective:
            if mu is not None and not cm_robot:
                set_mu(mu)
            factor = read_mu(OBJECTIVE_SURFACE) if objective else (mu if cm_robot and mu is not None else read_mu())
            if objective and factor!=1:
                raise ValueError('Objective surface must have friction 1.0')
            (BACKUP/"mu.txt").write_text(str(factor))
            print(f"Flat Test Ground {12 if objective else 2} km | surface factor {factor:g} | track grip 100%", flush=True)
        if direct:
            extras=staging.stage(minimal,dashboard,split_mu,mu if cm_robot else None,objective=objective)
        print("Requesting offline practice through Content Manager...", flush=True)
        if cm_result is not None:
            import struct
            cm_result[:]=struct.pack('<iiff',1,int(dashboard),0,0)
        if native_practice is None:
            subprocess.Popen(cm_command(exe, BACKUP/"race.applied"), cwd=exe.parent)
        else:
            native_error = None
            native_practice(BACKUP/"race.applied")
        deadline = time.monotonic()+120
        while not (pid := simulator_pid()):
            if native_error:
                raise RuntimeError(native_error)
            if time.monotonic() > deadline:
                raise RuntimeError("Content Manager did not start AC within 120 s. Check its window.")
            time.sleep(.5)
        process = Simulator(pid)
        process.pid = pid
        (BACKUP/"cm.pid").write_text(str(pid))
        print("Practice launched through Content Manager.", flush=True)
        try:
            if direct:
                result=on_launch(process,extras)
                if cm_result is not None and process.poll() is None:
                    cfg=result[1]['config']
                    cm_result[8:]=struct.pack('<ff',cfg['wheelbase_m'],cfg['steering_ratio'])
                    cm_result[:4]=struct.pack('<i',2)
                    time.sleep(1.2)  # Let CSP publish a custom-mode result before AC exits.
                return result
            elif on_launch:
                on_launch(process)
        except (RuntimeError, OSError, ValueError) as exc:
            print(f"Robot stopped: {exc}", flush=True)
            raise
        finally:
            if direct and process.poll() is None and simulator_pid()==pid:
                # Request graceful termination only for our own CM-launched practice.
                subprocess.run(["taskkill","/PID",str(pid)],creationflags=subprocess.CREATE_NO_WINDOW,
                               capture_output=True,timeout=10)
            process.wait()
            time.sleep(1.5)  # Allow CM to finish its session cleanup.
