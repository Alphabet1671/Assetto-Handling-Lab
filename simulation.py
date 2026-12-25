"""Offline CSP robot lifecycle. A fresh Content Manager practice per test for repeatable initial conditions."""
from dataclasses import dataclass,replace
from contextlib import contextmanager
from datetime import datetime
import ctypes, math, struct, time
from controls import Controls
from ground import TRACK,HALF_SIZE
from ground import OBJECTIVE_TRACK, OBJECTIVE_HALF_SIZE
from interface import CFG,GAME
from recorder import Recorder
from robot import Demand, Robot, State
from session import ROOT, BACKUP, launch,settings,StartupCrash
from telemetry import Telemetry

GEOMETRY = {'wheelbase_m':'suspensions.ini [BASIC] WHEELBASE',
            'steering_ratio':'car.ini [CONTROLS] STEER_RATIO'}

def vehicle_config(config,lua,car):
    """Resolve fresh values for car 0 after validating the practice, without mutating a batch template."""
    values = {}
    for key,source in GEOMETRY.items():
        value=lua.get('vehicle.'+key)
        if key=='steering_ratio' and isinstance(value,(int,float)):
            # AC car data can encode steering direction in the sign. Our robot
            # applies direction separately and expects a positive gain.
            value=abs(value)
        if not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:
            raise ValueError(f'{car}: unavailable or invalid {source}. Check the car physics data and CSP.')
        values[key]=value
    return replace(config,**values),GEOMETRY.copy()

@contextmanager
def sampling_priority():
    # One step above normal only during the feedback loop. Never real-time priority.
    k=ctypes.windll.kernel32
    thread=ctypes.c_void_p(-2)
    old=k.GetThreadPriority(thread)
    changed=old==0 and k.SetThreadPriority(thread,1)
    try:
        yield
    finally:
        if changed: k.SetThreadPriority(thread,old)

@dataclass
class Simulation:
    car:str='lotus_elise_sc'
    mu:float|None=None
    minimal:bool=True
    dashboard:bool=False
    objective_sink:object=None

    def run(self,config,controller=Robot,observer=None):
        track=OBJECTIVE_TRACK if self.objective_sink is not None else TRACK
        def started(process,extras):
            with Telemetry(extras) as live:
                live.wait(process)
                static=live['static']
                race=settings(CFG/'race.ini')
                assists=settings(CFG/'assists.ini')['ASSISTS']
                if ((static['track'],static['carModel'],static['numCars'])!=(track,self.car,1)
                        or live['graphics']['session']!=0 or race['REMOTE'].getint('ACTIVE')!=0
                        or race['RACE']['TRACK']!=track):
                    raise RuntimeError('Expected a single offline car on the flat ground')
                if assists.getint('STABILITY_CONTROL') or assists.getint('AUTO_BRAKE'):
                    raise RuntimeError('Disable auto brake and stability control in Content Manager')
                with Controls() as ctl:
                    wait_ready(live,process,getattr(config,'split_mu',None))
                    ctl.half_lock=live['lua']['car.steerLock']
                    cfg,sources=vehicle_config(replace(config,lock_deg=ctl.half_lock*2),live['lua'],self.car)
                    print(f'{self.car} | wheelbase {cfg.wheelbase_m:g} m | steering {cfg.steering_ratio:g}:1',flush=True)
                    return record_test(live,process,ctl,cfg,controller,observer,sources,self.objective_sink)
        for attempt in range(2):
            try:
                return launch(config.lock_deg,self.car,track,'',started,self.mu,direct=True,minimal=self.minimal,
                              dashboard=self.dashboard,split_mu=getattr(config,'split_mu',None))
            except StartupCrash:
                if attempt: raise
                print('Retrying once through Content Manager after a confirmed startup failure.',flush=True)

def wait_ready(live,process,split_mu=None):
    deadline=time.monotonic()+25
    ready_since=None
    while time.monotonic()<deadline:
        live.check(process)
        live.attach()
        missing=live.sources.keys()-live.data.keys()
        if not missing:
            lua=live['lua']
            car=live['car']
            if lua['sim.isOnlineRace'] or not lua['sampleComplete']:
                raise RuntimeError('Online session or invalid Lua sample')
            if (lua['sim.isInMainMenu']==0 and lua['sim.isPaused']==0 and car['brake']>.9
                    and 0<lua['car.steerLock']<=720 and car['speedKmh']<.1 and car['wheelsValidSurface']==15
                    and abs(live['graphics']['surfaceGrip']-1)<.001 and lua['physics.isAvailable']==1):
                ready_since=ready_since or time.monotonic()
                if time.monotonic()-ready_since>.65:
                    if math.hypot(car['position.x'],car['position.z'])>3:
                        raise RuntimeError('Unexpected start position')
                    expected=float((BACKUP/'mu.txt').read_text())
                    factors=list(split_mu)*2 if split_mu else [expected]*4
                    if not all(math.isclose(lua[w+'.surfaceGrip'],factor,abs_tol=1e-5)
                               for w,factor in zip(('FL','FR','RL','RR'),factors)):
                        raise RuntimeError('Wheel surface grip differs from the selected factor')
                    return
            else: ready_since=None
        time.sleep(.02)
    raise RuntimeError('No drivable CSP practice. Missing sources: '+str(sorted(missing)))

def record_test(live,process,ctl,cfg,controller,observer,geometry_sources=None,objective_sink=None):
    from run import save
    label='decel_turn' if cfg.mode=='brake_turn' and cfg.decel_mps2 else cfg.mode
    path=ROOT/'runs'/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_'+label)
    if objective_sink is not None:
        path=objective_sink.path
    path.parent.mkdir(exist_ok=True)
    rows=[]
    recorder=Recorder(live) if objective_sink is None else objective_sink.recorder(live,cfg)
    live.recorder=recorder
    recorder.append('static',recorder.start,live.data['static'])
    reason='interrupted'
    bot=None
    print('CSP ready | measured lock +/-',ctl.half_lock,'deg |',label,flush=True)
    try:
        bot=controller(cfg)
        with sampling_priority():
            control_loop(live,process,ctl,cfg,bot,rows,observer,
                         OBJECTIVE_HALF_SIZE if objective_sink is not None else HALF_SIZE)
        reason='complete'
    except Exception as e:
        reason=str(e)
        raise
    finally:
        ctl.send(Demand(brake=1))
        live.recorder=None
        streams=recorder.save(path.with_suffix('.acbin'))
        info=settings(GAME/'extension/config/data_manifest.ini')['VERSION']
        meta=dict(backend='CSP Custom AI v0',geometry_sources=geometry_sources,csp_version=info['SHADERS_PATCH'],
                  csp_build=info['SHADERS_PATCH_BUILD'],streams=streams,archive=path.with_suffix('.acbin').name,
                  measured_grip=live['graphics']['surfaceGrip'],wheel_surface_factors=[
                      live['lua'][w+'.surfaceGrip'] for w in ('FL','FR','RL','RR')],
                  auto_shift='see input.autoshift',auto_clutch='see input.autoclutchStart and input.autoclutchChange',
                  data_quality='inspect stream missed counts and max_gap_ms before using results')
        if getattr(cfg,'split_mu',None):
            meta.update(surface_mu=dict(left=cfg.split_mu[0],right=cfg.split_mu[1]))
        if getattr(bot,'end_condition',None):
            meta['event_end']=bot.end_condition
        test_indices=[i for i,row in enumerate(rows) if row[2]=='test']
        if test_indices:
            stride=8+recorder.layouts['input'].size
            meta['test_window_ns']=[struct.unpack_from('<q',recorder.frames['input'],stride*i)[0]
                                    for i in (test_indices[0],test_indices[-1])]
        if objective_sink is None:
            summary=save(path,cfg,rows,reason,live['static']['carModel'],TRACK,meta)
        else:
            from run import summarize
            summary=summarize(cfg,rows,reason,live['static']['carModel'],OBJECTIVE_TRACK,meta)
            objective_sink.rows=rows
    if objective_sink is not None:
        return path.with_suffix('.acbin'),summary
    return path.with_suffix('.json'),summary

def control_loop(live,process,ctl,cfg,bot,rows,observer,half_size=HALF_SIZE):
    start=last=None
    last_rx=time.perf_counter()
    now_d=Demand(brake=1)
    mismatch=0.
    stopping=None
    cutoff=last_rx+cfg.timeout_s+cfg.duration_s+35
    while True:
        now=time.perf_counter()
        if now-last_rx>.25 or now>cutoff: raise RuntimeError('CSP stalled or exceeded timeout')
        if ctypes.windll.user32.GetAsyncKeyState(0x78)&0x8000: raise RuntimeError('F9 abort')
        live.sample()
        packet=struct.unpack_from('<i',live.data['car'])[0]
        if packet==last:
            time.sleep(.00025)
            continue
        live.check(process)
        if last is None: start=packet
        delta=1 if last is None else packet-last
        if not 1<=delta<=33: raise RuntimeError('CSP packet reset or gap over 100 ms')
        last, last_rx=packet,now
        dt=delta*.003
        t=(packet-start)*.003
        if struct.unpack_from('<ii',live.data['graphics'],4)!=(2,0):
            raise RuntimeError('Practice paused or ended')
        if any(time.perf_counter_ns()-live.times[src]>500_000_000 for src in ('physics','lua','python','graphics','public')):
            raise RuntimeError('Stale telemetry source')
        if struct.unpack_from('<f',live.data['lua'],len(live.data['lua'])-4)[0]!=1:
            raise RuntimeError('Incomplete Lua data')
        car=live['car']
        v=car['speedKmh']
        gas,brake,steer,gear=car['gas'],car['brake'],car['steer'],car['gear']
        pos=tuple(car['position.'+a] for a in 'xyz')
        state=State(v/3.6,car['localAngularVelocity.y'],car['accG.x'],car['accG.z'])
        if not all(map(math.isfinite,(*pos,v,gas,brake,steer,state.yaw,state.ax,state.ay))):
            raise RuntimeError('Non-finite control signal')
        if gear==0 or car['wheelsValidSurface']!=15 or max(abs(pos[0]),abs(pos[2]))>=half_size-80:
            raise RuntimeError('Reverse, invalid wheel surface or track boundary')
        error=max(abs(gas-now_d.gas),abs(brake-now_d.brake),abs(steer+now_d.steer/ctl.half_lock))
        mismatch=mismatch+dt if error>.14 else 0.
        if mismatch>.5: raise RuntimeError('Input feedback mismatch')
        if stopping is not None:
            if v<.6: break
            if t-stopping>12: raise RuntimeError('Stopping timeout')
            d=Demand(brake=min(.6,.1+2*(t-stopping)),phase='stop')
        else:
            d=bot.update_live(state,dt,live) if hasattr(bot,'update_live') else bot.update(state,dt)
            if bot.reason:
                if bot.reason!='complete': raise RuntimeError(bot.reason)
                stopping=t
                d=Demand(brake=.1,phase='stop')
        ctl.send(d,**(d.controls or {}))
        now_d=d
        live.recorder.append('input',time.perf_counter_ns(),ctl.last)
        heading=struct.unpack_from('<f',live.data['physics'],208)[0]
        rows.append((packet,round(t,6),d.phase,round(d.t,6),None if d.target is None else d.target*3.6,
                     v,state.yaw,state.ay,state.ax,d.steer,d.gas,d.brake,steer,gas,brake,gear-1,car['rpm'],*pos,heading,0))
        if observer is not None: observer(live,d)
