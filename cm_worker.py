"""Short-lived CM pre-drive handshake. No listener, login task or persistent service."""
from pathlib import Path
import sys
import os
import time
import subprocess
import json
import traceback

ROOT=Path(__file__).resolve().parent
RUNS=ROOT/'runs'
STATUS=RUNS/'cm-status.json'


def eligible(race):
    return (race.get('RACE','__CM_CUSTOM_MODE',fallback='')=='handling-lab'
            and race.get('RACE','TRACK',fallback='')=='flat_test_ground'
            and not race.get('RACE','CONFIG_TRACK',fallback='')
            and race.getint('RACE','CARS',fallback=0)==1
            and race.getint('SESSION_0','TYPE',fallback=0)==1
            and race.getint('REMOTE','ACTIVE',fallback=0)==0
            and race.getint('REPLAY','ACTIVE',fallback=0)==0)


def status(**state):
    tmp=STATUS.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(updated=time.time(),**state),indent=2),encoding='utf-8')
    tmp.replace(STATUS)


def before():
    RUNS.mkdir(exist_ok=True)
    with (RUNS/'cm-backend.log').open('a',encoding='utf-8') as log:
        worker=subprocess.Popen([sys.executable,'-E','-S','-B',str(Path(__file__).resolve()),'--worker'],
            cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW)
        # CM waits at most three seconds. Only acknowledge after staging succeeds.
        with worker.stdout as pipe:
            return 0 if pipe.readline().strip()==b'READY' else 1


def worker():
    signal=sys.stdout
    sys.stdout=sys.stderr
    started=time.monotonic()
    def release():
        if not signal.closed:
            print('READY',file=signal,flush=True)
            signal.close()
    print('\n',time.ctime(),'CM pre-drive',flush=True)
    import session
    import staging
    from locations import CFG,CM,GAME
    from setup_harness import matches,SUBDIRS,SOURCES
    race=session.settings(CFG/'race.ini')
    if not eligible(race) or session.BACKUP.exists():
        print('Skipped non-lab, non-practice or already managed session',flush=True)
        release()
        return
    if staging.JOURNAL.exists():
        raise RuntimeError('Check robot.cmd restore before starting a new test')
    import cm_config
    import studio
    opts=cm_config.options()
    car=race['RACE']['MODEL']
    rows=cm_config.jobs(opts,car)
    if not rows:
        status(phase='Manual practice',active=False)
        release()
        return
    if not matches(GAME/SUBDIRS['mode'],'mode',SOURCES['mode']):
        raise RuntimeError('Update the Handling Lab mode to match the backend')
    jobs=studio.model.prepare(rows,{k:True for k in (row['car'] for row in rows)
                                   if isinstance(k,str) and k.isascii() and k.replace('_','').replace('-','').isalnum()
                                   and (GAME/'content/cars'/k/'skins').is_dir()})
    for item,sim,cfg in jobs:
        studio.check_analysis(item['exports'])
    print('Plan',[(row['id'],row['car'],row['exports']) for row,_,_ in jobs],flush=True)
    def handoff(profile):
        if profile!=session.BACKUP/'race.applied':
            raise RuntimeError('Unexpected CM practice file')
        if not signal.closed:
            if time.monotonic()-started>2.35 or session.simulator_pid():
                raise RuntimeError('CM pre-drive staging timed out')
            # Keep the selected car and skin. Use the same controlled conditions as CLI runs.
            prepared=session.settings(profile)
            prepared['CAR_0']['SKIN']=race.get('CAR_0','SKIN',fallback=prepared['CAR_0']['SKIN'])
            session.replace(CFG/'race.ini',session.encode(prepared))
            print('First practice ready in %.3f s'%(time.monotonic()-started),flush=True)
            release()
        else:
            subprocess.Popen(session.cm_command(CM,profile),cwd=CM.parent)
    session.native_practice=handoff
    session.cm_robot=True
    import mmap
    session.cm_result=mmap.mmap(-1,16,'ACRobot.CM.Result.v2')
    runner=studio.Runner()
    runner.start(jobs)
    previous=None
    while True:
        with runner.lock:
            state=runner.state.copy()
        if state!=previous:
            status(**state)
            previous=state
        if not state['active']:
            break
        time.sleep(.25)
    session.cm_result.close()
    print('Final',state,flush=True)
    if 'error' in state:
        raise RuntimeError(state['error'])


if __name__=='__main__':
    if sys.argv[1:]==['--before-drive']:
        sys.exit(before())
    if sys.argv[1:]!=['--worker']:
        sys.exit('Start this mode with Go in Content Manager.')
    try:
        worker()
    except Exception as exc:
        traceback.print_exc()
        status(phase='Failed',active=False,error=str(exc))
        sys.exit(1)
