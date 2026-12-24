"""Content Manager native tab worker. A private JSON pipe connects the launcher and robot."""
import csv
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from datetime import datetime

import logtools
import recorder
import session
import studio_model as model
from ground import read_mu
from locations import CM, GAME, ROOT
from programs import Program, Driver
from robot import Robot
from setup_harness import VERSION, SUBDIRS, SOURCES, matches

RUNS = ROOT/'runs'
MAX_BODY = 16*1024*1024
RUN_ID = re.compile(r'\d{8}_\d{6}_(?:\d+_)?[a-z0-9_]+')
SUFFIX = re.compile(r'\.(?:acbin|csv|json|mat|mf4|(?:\d+Hz\.)?ld(?:\.json)?|(?:'+'|'.join(model.STREAMS)+r')\.csv)')

def recording(key):
    if not isinstance(key,str) or not RUN_ID.fullmatch(key):
        raise ValueError('Invalid run ID')
    src = RUNS/(key+'.acbin')
    if not src.is_file() or src.resolve().parent!=RUNS.resolve():
        raise ValueError('Recording unavailable')
    return src

def artifacts(src):
    return [p.name for p in src.parent.glob(src.stem+'.*') if p.is_file() and
            SUFFIX.fullmatch(p.name[len(src.stem):]) and p.resolve().parent==RUNS.resolve()]

def history():
    rows = []
    for src in sorted(RUNS.glob('*.acbin'),reverse=True):
        try:
            recording(src.stem)
            meta = src.with_suffix('.json')
            if meta.resolve().parent!=RUNS.resolve():
                continue
            data = json.loads(meta.read_text()) if meta.exists() else {}
            entry = {k:data.get(k) for k in ('car','outcome','samples','streams','surface_mu',
                    'test_packets_missed','max_gap_ms','test_samples','entry_kmh')}
            entry.update(key=src.stem,mode=data.get('config',{}).get('mode',src.stem[16:]),
                         size=src.stat().st_size, files=sorted(artifacts(src)))
            rows.append(entry)
        except (OSError,ValueError,TypeError,AttributeError):
            continue
    return rows

def trace(key):
    path = recording(key).with_suffix('.csv')
    if path.resolve().parent!=RUNS.resolve() or not path.is_file():
        return []
    with path.open(encoding='utf-8-sig') as fp:
        data = [[float(row[k]) for k in ('time_s','speed_kmh','ay_g','command_deg')]
                for row in csv.DictReader(fp)]
    step = max(1,len(data)//600)
    return data[::step]+([data[-1]] if data and (len(data)-1)%step else [])

def convert(src, fmt, hz):
    """Stage new outputs on the same volume. Never overwrite an older export."""
    ext = '.'+fmt if not fmt.startswith('csv.') else '.'+fmt[4:]+'.csv'
    dest = src.with_suffix(ext)
    if fmt=='ld' and dest.exists():
        side = src.with_suffix('.ld.json')
        if side.is_file() and json.loads(side.read_text())['hz']==hz:
            return dest
        dest = src.with_suffix(f'.{hz}Hz.ld')
    if dest.exists():
        if fmt=='ld' and not Path(str(dest)+'.json').is_file():
            raise ValueError('Existing LD is missing its map')
        return dest
    with tempfile.TemporaryDirectory(dir=src.parent) as folder:
        copy = Path(folder)/src.name
        try:
            os.link(src,copy)
        except OSError:
            shutil.copyfile(src,copy)
        made = (recorder.export_csv(copy,fmt[4:]) if fmt.startswith('csv.')
                else logtools.export(copy,fmt,hz))
        if fmt=='ld':
            Path(str(made)+'.json').rename(Path(str(dest)+'.json'))
        made.rename(dest)
    return dest

class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.state = dict(active=False,phase='Idle',completed=0,total=0,finished=[])

    def update(self,**changes):
        with self.lock:
            self.state = self.state | changes

    def check(self):
        if self.cancel.is_set():
            raise RuntimeError('Stopped by operator')

    def start(self, jobs, formats=None, hz=100):
        with self.lock:
            if self.state['active']:
                raise ValueError('Another operation is in progress')
            self.cancel.clear()
            self.state = dict(active=True,phase='Preparing',total=len(jobs),completed=0,
                              finished=[],kind='run' if formats is None else 'export')
            threading.Thread(target=self.work,args=(jobs,formats,hz),daemon=False).start()
            return self.state

    def work(self,jobs,formats,hz):
        finished = []
        index_file = None
        def save_progress():
            if index_file is not None:
                data = dict(planned=len(jobs),completed=len(finished),runs=finished,
                            phase=self.state['phase'],error=self.state.get('error'))
                tmp = index_file.with_suffix('.tmp')
                tmp.write_text(json.dumps(data,indent=2),encoding='utf-8')
                tmp.replace(index_file)
        try:
            if formats is None and len(jobs)>1:
                RUNS.mkdir(exist_ok=True)
                index_file = RUNS/datetime.now().strftime('batch_%Y%m%d_%H%M%S_%f.json')
                save_progress()
            for index,job in enumerate(jobs,1):
                self.check()
                if formats is None:
                    item,sim,cfg = job
                    self.update(phase='Starting Content Manager',index=index,title=item['id'],
                                car=sim.car,speed=None,elapsed=None,duration=cfg.duration_s)
                    last = 0.
                    def observe(live,demand):
                        nonlocal last
                        self.check()
                        now = time.monotonic()
                        if now-last>.2:
                            last = now
                            self.update(phase=demand.phase,speed=live['car']['speedKmh'],elapsed=demand.t)
                    path, result = sim.run(cfg,controller=Driver if isinstance(cfg,Program) else Robot,observer=observe)
                    src = path.with_suffix('.acbin')
                    self.update(lastRun=src.stem)
                    chosen, hz = item['exports'],item['hz']
                else:
                    src, chosen = job,formats
                    self.update(index=index,title=src.stem)
                for fmt in chosen:
                    self.check()
                    self.update(phase='Exporting '+fmt.upper(),speed=None)
                    convert(src,fmt,hz)
                finished.append(src.stem)
                self.update(completed=index,finished=finished.copy())
                save_progress()
            self.update(phase='Complete',speed=None)
        except Exception as exc:
            self.update(phase='Stopped' if self.cancel.is_set() else 'Failed',
                        error=str(exc) or type(exc).__name__,speed=None)
        finally:
            try:
                save_progress()
            except OSError as exc:
                self.update(phase='Failed',error='Could not save batch index. '+str(exc))
            self.update(active=False)

    def stop(self):
        with self.lock:
            if self.state['active']:
                self.cancel.set()
                self.state = self.state | dict(stopping=True)
            return self.state

class Studio:
    def __init__(self):
        self.runner = Runner()
        self.cars = model.cars()

    def bootstrap(self):
        try:
            mu = read_mu()
        except (OSError,ValueError):
            mu = 1.
        return dict(version=VERSION,cars=self.cars,mu=mu,
                    catalog=model.CATALOG,options=model.OPTIONS,streams=model.STREAMS,
                    cm=CM.is_file(),mode=matches(GAME/SUBDIRS['mode'],'mode',SOURCES['mode']),
                    analysis=(ROOT/'.mdf-env/Scripts/python.exe').is_file())

    def action(self,path,body):
        runner = self.runner
        if path=='bootstrap':
            return self.bootstrap()
        if path=='state':
            return runner.state
        if path=='history':
            return history()
        if path=='trace':
            return trace(body['key'])
        if path=='stop':
            return runner.stop()
        if path=='folder':
            RUNS.mkdir(exist_ok=True)
            os.startfile(RUNS)
            return {}
        if runner.state['active']:
            raise ValueError('Wait for the current operation to finish')
        if path in ('check','run'):
            jobs = model.prepare(body['jobs'],self.cars)
            if path=='check':
                cfg = jobs[0][2]
                return dict(jobs=[j[0] for j in jobs],preview=model.preview(cfg),duration=cfg.duration_s)
            for item,sim,cfg in jobs:
                if sim.dashboard and not matches(GAME/SUBDIRS['mode'],'mode',SOURCES['mode']):
                    raise ValueError('Install the matching mode with setup.cmd install --mode')
                check_analysis(item['exports'])
            return runner.start(jobs)
        if path=='export':
            keys, formats, hz = body['keys'],body['formats'],body['hz']
            model.outputs(formats,hz)
            if not isinstance(keys,list) or not 1<=len(keys)<=200 or not formats:
                raise ValueError('Select recordings and formats')
            check_analysis(formats)
            return runner.start([recording(k) for k in keys],formats,hz)
        raise ValueError('Unknown action')

def check_analysis(formats):
    if set(formats).intersection(logtools.FORMATS) and not (ROOT/'.mdf-env/Scripts/python.exe').exists():
        raise ValueError('Run setup.cmd analysis to install the converters')
    if 'ld' in formats:
        from setup_harness import check_ld_writer
        check_ld_writer()


def serve(reader,writer):
    """One controller for the CM process, including when its page is unloaded."""
    lab = Studio()
    lock = threading.Lock()
    def send(message):
        raw = json.dumps(message,allow_nan=False,separators=(',',':'))
        with lock:
            writer.write(raw+'\n')
            writer.flush()

    def practice(profile):
        if profile!=session.BACKUP/'race.applied':
            raise ValueError('Unexpected practice profile')
        lab.runner.check()
        send(dict(practice=True))

    session.native_practice = practice
    try:
        for line in reader:
            seq = None
            try:
                if len(line)>MAX_BODY:
                    raise ValueError('Request exceeds 16 MiB')
                msg = json.loads(line)
                seq = msg['seq']
                if msg['op']=='launch_failed':
                    session.native_error = msg['body']['message']
                    continue
                result = lab.action(msg['op'],msg.get('body',{}))
                send(dict(seq=seq,value=result))
            except Exception as exc:
                send(dict(seq=seq,error=str(exc)))
    finally:
        lab.runner.stop()
        if lab.runner.state['active']:
            session.native_error = 'Content Manager closed'
        session.native_practice = None

if __name__=='__main__':
    if sys.argv[1:]!=['--pipe']:
        raise SystemExit('Open Handling Lab.cmd to use the native Content Manager tabs.')
    sys.stdin.reconfigure(encoding='utf-8-sig')
    pipe = sys.stdout
    pipe.reconfigure(encoding='utf-8')
    sys.stdout = sys.stderr
    serve(sys.stdin,pipe)
