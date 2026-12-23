"""Portable handling-test API. DCP arguments use SI including radians. CSV uses explicit units."""
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path
import csv, json, math
from robot import PID, Demand, clip
from ground import validate_mu

PARAMETERS={k:tuple(v.split()) for k,v in json.loads(Path(__file__).with_name('event_parameters.json').read_text()).items()}
UNAVAILABLE={'driver':'driver knowledge and learning require the Adams driver',
             'smart_driver':'SmartDriver is outside the robot interface'}
DEFAULTS=dict(setup_method='DYNAMIC',static_setup='DYNAMIC',initial_speed=11.,gear='AUTO',
    end_time=5.,abort_time=8.,step_size=.003,start_time=1.,steering_input='ROTATION',
    steering_input1='ROTATION',steering_input2='ROTATION',steer_input='ROTATION',
    steering_method='OPEN',trans_method='MACHINE',speed_method='MACHINE',speed_mode='RELATIVE',
    steer_method='MACHINE',steer_mode='RELATIVE',long_method='MACHINE',steering_mode='RELATIVE',
    initial_steer=0.,final_steer=.35,ramp=.25,cycle_length=2.,duration=.25,amplitude=.35,
    maximum_steer=.35,initial_frequency=.25,frequency_rate=.4,maximum_frequency=2.,
    transition_time1=.4,transition_time2=1.,transition_time3=1.6,step_duration=.3,
    acceleration=1.,deceleration=-2.,final_throttle=.35,final_brake=.25,minimum_speed=2.5,
    brake_decel=-1.961,brake_duration=7.,turn_radius=30.,turn_direction='LEFT',
    entry_distance=10.,allow_error=.4,settle_time=.75,accel_rate=.45,final_speed=16.,
    throttle_start_time=.5,throttle_delay=.5,throttle_duration=.15,clutch_control_type='CONSTANT',
    clutch_delay=.5,clutch_duration=.2,steering_control_type='RAMP',steer_value=.65,
    initial_throttle=.2,throttle_ramp=.1,distance=160.,distance_error=.1,allowed_error1=.28,
    allowed_error2=.45,brake_start=1.,brake_final=.3,end_condition='VELOCITY',end_operator='<<',
    end_value=2.5,allowed_error3=.05,filter_time=0.,lateral_path_offset=0.,
    speed_control_method='MAINTAIN',acceleration_target=0.,dcd_file='')
CHOICES={k:('OPEN','MACHINE') for k in ('steer_method','steering_method','long_method','speed_method','trans_method')}
# Split-grip entry must follow the straight surface boundary. Only the test phase
# can use an open-loop steering command.
STEERING_INPUTS=('steering_input','steer_input','steering_input2')
CHOICES.update({k:('ROTATION','CORNERING_RADIUS') for k in STEERING_INPUTS})
CHOICES['steering_input1']=('ROTATION',)
STEERING_SELECTOR={name:key for name,keys in PARAMETERS.items() for key in STEERING_INPUTS if key in keys}
ANGLE_TARGETS=dict(step_steer='final_steer',sine_steer='amplitude',ramp_steer='ramp',
                   impulse_steer='maximum_steer',swept_steer='maximum_steer',drift='steer_value',
                   embankment='steering_function')

# Optional inputs leave the original event dictionaries and saved batches valid.
OPTIONAL={name:{'trigger_delay','trigger_distance','stop_distance','stop_below','stop_above'}
          for name in PARAMETERS if name not in UNAVAILABLE and name!='braking_split_mue'}
OPTIONAL['step_steer'].add('step_shape')
OPTIONAL['ramp_steer'].add('ramp_limit')
OPTIONAL['throttle_in_turn'].update(('entry_distance','lat_acc_end','allow_error','settle_time','acceleration'))
for _event in ('braking_in_turn','braking_in_turn_dyn'):
    OPTIONAL[_event].update(('start_time','final_brake','step_duration'))
for _event in ('power_off_cornering','power_off_cornering_dyn','power_off_cornering_clu',
               'power_off_cornering_clu_dyn','power_off_straight','power_off_straight_clu'):
    OPTIONAL[_event].update(('pedal_shape','minimum_speed'))
OPTIONAL['power_off_cornering_eng'].update(('start_time','entry_profile'))
for _event in ('cornering_steer_release','cornering_steer_release_dyn'):
    OPTIONAL[_event].add('end_time')
CHOICES.update(step_shape=('SMOOTH','LINEAR'),pedal_shape=('SMOOTH','LINEAR'),
               entry_profile=('DIRECT','PROGRESSIVE'))


def radius_mode(p):
    return any(str(p.get(k,'')).upper()=='CORNERING_RADIUS' for k in STEERING_INPUTS)


CHOICES.update({k:('RELATIVE','ABSOLUTE') for k in ('steering_mode','speed_mode','steer_mode')})
CHOICES.update(setup_method=('DYNAMIC','STRAIGHT','SKID_PAD'),static_setup=('DYNAMIC','STRAIGHT'),turn_direction=('LEFT','RIGHT'),
    steering_control_type=('RAMP','CONSTANT'),clutch_control_type=('STEP','CONSTANT'),
    end_condition=('VELOCITY','TIME','DISTANCE','LON_ACCEL'),end_operator=('<<','>>','=='),
    speed_control_method=('MAINTAIN','LON_ACCEL','FILE'))
AXES={'steer_deg','gas','brake','clutch','handbrake','gear','drs','kers','speed_kmh','yaw_rad_s','curvature_1_m'}

def finite(v,key):
    if type(v) not in (float,int) or not math.isfinite(v): raise ValueError('Expected finite number for '+key)
    return v

def sample(points,t,hold=False):
    i=bisect_right(points,t,key=lambda pair:pair[0])
    if not i: return points[0][1]
    x,a=points[i-1]
    if hold or i==len(points): return a
    y,b=points[i]
    return a+(b-a)*(t-x)/(y-x)

def curve(rows,key):
    out=[]
    for x,y in rows:
        if not (math.isfinite(x) and math.isfinite(y)) or (out and x<=out[-1][0]):
            raise ValueError('Invalid or unordered '+key)
        out.append((x,y))
    if len(out)<2: raise ValueError('At least two rows required for '+key)
    return out

def table(path):
    lines=Path(path).read_text(encoding='utf-8-sig').splitlines()
    if any(l.strip().upper()=='(DATA)' for l in lines):
        lines=lines[next(i for i,l in enumerate(lines) if l.strip().upper()=='(DATA)')+1:]
    rows=[]
    for l in lines:
        if not l.strip() or l.lstrip().startswith(('$','{','#')): continue
        x,y=l.replace(',',' ').split()
        rows.append((float(x),float(y)))
    return curve(rows,str(path))

@dataclass(frozen=True)
class Program:
    mode:str
    params:dict
    duration_s:float
    lock_deg:float=900.
    timeout_s:float=35.
    max_kmh:float=100.
    max_g:float=1.25
    settle_s:float=.75
    speed_tol_kmh:float=1.
    turn_tol:float=.06
    speed_pid:tuple=(.18,.085,.018)
    yaw_pid:tuple=(120.,125.,4.)
    wheelbase_m:float|None=None
    steering_ratio:float|None=None
    throttle_limit:float=.65
    brake_limit:float=.65
    feedforward:float=.085
    column_inertia:float|None=None
    column_damping:float|None=None
    split_mu:tuple|None=None
    curves:dict=field(default_factory=dict)
    interpolation:str='linear'

    def __post_init__(self):
        for k in ('duration_s','lock_deg','timeout_s','max_kmh','max_g','settle_s','speed_tol_kmh',
                  'turn_tol','wheelbase_m','steering_ratio','throttle_limit','brake_limit'):
            if k in ('wheelbase_m','steering_ratio') and getattr(self,k) is None: continue
            if finite(getattr(self,k),k)<=0: raise ValueError(k)
        if self.interpolation not in ('linear','hold'): raise ValueError('interpolation')
        if self.lock_deg>1440 or max(self.throttle_limit,self.brake_limit)>1 or self.settle_s>=self.timeout_s:
            raise ValueError('Invalid limits or timeout')
        if finite(self.feedforward,'feedforward')<0: raise ValueError('feedforward')
        for gains in (self.speed_pid,self.yaw_pid):
            if len(gains)!=3 or any(finite(g,'PID')<0 for g in gains): raise ValueError('PID gains')
        p=self.params
        if self.mode.startswith('cornering_steer_release'):
            if self.column_inertia is None or self.column_damping is None:
                raise ValueError('Release requires explicit virtual column_inertia and column_damping. AC has no free steering actuator.')
            if finite(self.column_inertia,'column_inertia')<=0 or finite(self.column_damping,'column_damping')<0:
                raise ValueError('Invalid steering column')
        if not 0<=p['initial_speed']*3.6<self.max_kmh: raise ValueError('initial_speed')
        if self.split_mu is not None:
            if self.mode!='braking_split_mue' or len(self.split_mu)!=2: raise ValueError('split_mu')
            for v in self.split_mu: validate_mu(v)
        if 'turn_radius' in p and (p['initial_speed']<=0 or p['initial_speed']**2/p['turn_radius']>=9.81*self.max_g):
            raise ValueError('Unsafe turn entry')
        for k,points in self.curves.items():
            for _,v in points:
                if k=='steer_deg' and abs(v)>self.lock_deg/2: raise ValueError('steer_deg exceeds lock')
                if k in ('gas','brake','clutch','handbrake','drs','kers') and not 0<=v<=1: raise ValueError(k)
                if k in ('drs','kers') and v not in (0,1): raise ValueError(k)
                if k=='gear' and (not 1<=v<=12 or v!=int(v)): raise ValueError(k)
                if k=='speed_kmh' and not 0<=v<self.max_kmh: raise ValueError(k)

    def run(self,simulation=None,observer=None,*,exports=(),hz=100):
        from simulation import Simulation
        from logtools import FORMATS,export
        if isinstance(exports,str): exports=(exports,)
        exports=tuple(exports)
        if set(exports)-set(FORMATS) or len(set(exports))!=len(exports): raise ValueError('Choose distinct mat, mf4 or ld exports')
        if type(hz)!=int or not 1<=hz<=1000: raise ValueError('Invalid LD rate')
        if self.split_mu and simulation and simulation.mu is not None: raise ValueError('Use split_mu alone')
        path,result=(simulation or Simulation()).run(self,controller=Driver,observer=observer)
        for fmt in exports: export(path.with_suffix('.acbin'),fmt,hz)
        return path,result

def event(name,*,robot=None,path_file=None,split_mu=None,cornering_radius_m=None,**options):
    """Build and validate an event without starting AC. See PARAMETERS for exact DCP keys."""
    if name not in PARAMETERS: raise ValueError('Unknown event '+name)
    if name in UNAVAILABLE: raise NotImplementedError(UNAVAILABLE[name])
    keys=PARAMETERS[name]
    unknown=options.keys()-set(keys)-OPTIONAL.get(name,set())
    if unknown: raise ValueError('Unexpected parameters: '+str(unknown))
    p={k:DEFAULTS[k] for k in keys if k in DEFAULTS}
    p.update(options)
    curves={}
    radius=radius_mode(p)
    if radius and name!='embankment':
        if finite(cornering_radius_m,'cornering_radius_m')==0:
            raise ValueError('Cornering radius must be nonzero in metres (+ left, - right)')
        p['cornering_radius_m']=cornering_radius_m
        if name=='ramp_steer' and p['end_time']<=p['start_time']:
            raise ValueError('Radius ramp needs end_time after start_time')
        # The signed target is absolute. No saved angular offset or amplitude applies.
        p.pop('initial_steer',None)
        p.pop(ANGLE_TARGETS.get(name),None)
    elif cornering_radius_m is not None:
        raise ValueError('cornering_radius_m requires a scalar CORNERING_RADIUS input')
    if name=='fish_hook':
        if 'initial_steer' not in options: p['initial_steer']=.6
        if 'final_steer' not in options: p['final_steer']=-1.2
        if not 0<p['transition_time1']<=p['transition_time2']<p['transition_time3']: raise ValueError('Fish hook times')
    if name=='drift' and 'end_time' not in options: p['end_time']=8.
    if name=='embankment':
        if 'steering_function' not in p or finite(p.get('rollangle'),'rollangle')<=0:
            raise ValueError('Supply steering_function time/radian pairs and rollangle for the flat-ground input replay')
        points=curve(p.pop('steering_function'),'steering_function')
        if radius:
            curves['radius_m']=points
        else:
            curves['steer_deg']=[(t,math.degrees(v)) for t,v in points]
    if name=='iso_lane_change':
        if 'abort_time' not in options: p['abort_time']=25.
        curves['path']=table(path_file) if path_file else [(0.,0.),(60.,0.),(90.,3.5),(115.,3.5),(140.,0.),(500.,0.)]
    elif path_file is not None: raise ValueError('path_file only applies to iso_lane_change')
    if name=='3d_road':
        if not p.get('3d_road_file'): raise ValueError('Provide an XY path in 3d_road_file')
        curves['path']=table(p['3d_road_file'])
        p['3d_road_file']=Path(p['3d_road_file']).name
        if p['dcd_file']:
            curves['speed_kmh']=[(x,v*3.6) for x,v in table(p['dcd_file'])]
            p['dcd_file']=Path(p['dcd_file']).name
        if (p['speed_control_method'].upper()=='FILE')!=bool(p['dcd_file']): raise ValueError('FILE needs dcd_file')
    if name=='vtd_adams':
        for key,axis in [('steering_function','steer_deg'),('throttle_function','gas'),('braking_function','brake'),('gear_function','gear')]:
            if key not in p: raise ValueError('Supply time/value pairs for '+key)
            points=curve(p.pop(key),key)
            curves[axis]=[(x,math.degrees(y)) for x,y in points] if axis=='steer_deg' else points
        check_pedals(curves,'linear')
    if name=='braking_split_mue':
        if split_mu is None: raise ValueError('Specify split_mu=(left,right)')
        if 'brake_duration' not in options: p['brake_duration']=.25
        if 'steering_method' not in options: p['steering_method']='MACHINE'
    if 'turn_radius' in p:
        r=finite(p['turn_radius'],'turn_radius')
        if r<=0: raise ValueError('turn_radius')
        key='lat_acc' if 'lat_acc' in keys else 'lat_accel'
        if key in options and 'initial_speed' not in options: p['initial_speed']=math.sqrt(abs(p[key])*r)
        expected=p['initial_speed']**2/r
        p.setdefault(key,expected)
        if not math.isclose(abs(p[key]),expected,rel_tol=.02): raise ValueError('Inconsistent speed, radius and lateral acceleration')
        if key+'_end' in keys: p.setdefault(key+'_end',p[key])
    for k,v in p.items():
        if k in CHOICES:
            p[k]=str(v).upper()
            if p[k] not in CHOICES[k]: raise ValueError(f'{k} supports {CHOICES[k]}')
        elif k=='gear':
            if v!='AUTO' and (type(v)!=int or not 1<=v<=12): raise ValueError('gear')
        elif k not in ('3d_road_file','dcd_file'):
            finite(v,k)
            if (k.endswith(('duration','_time','_delay','_distance','_frequency')) or k in
                ('minimum_speed','allow_error','allowed_error1','allowed_error2','allowed_error3','distance_error',
                 'brake_start','frequency_rate','distance','final_speed','step_size','cycle_length')) and v<0:
                raise ValueError(k)
            if k in ('cycle_length','duration','settle_time','distance','step_size') and v==0: raise ValueError(k)
            if k in ('initial_throttle','final_throttle','final_brake','brake_final') and not 0<=v<=1: raise ValueError(k)
    if p['step_size']<.003: raise ValueError('AC cannot command faster than 3 ms')
    for key in ('stop_distance','stop_below','stop_above','ramp_limit'):
        if key in p and p[key]<=0: raise ValueError(key+' must be positive')
    if len({'stop_distance','stop_below','stop_above'}&p.keys())>1:
        raise ValueError('Select one additional stop condition')
    if 'ramp_limit' in p and radius: raise ValueError('Radius already defines the ramp endpoint')
    if name.startswith('braking_in_turn') and 'final_brake' in p:
        if 'step_duration' not in p: raise ValueError('Specify the brake pedal rise time')
        p.setdefault('start_time',.1 if name.endswith('_dyn') else 1.)
        p.pop('brake_decel',None)
    if p.get('trigger_distance') and not p['initial_speed']:
        raise ValueError('Distance trigger requires a positive entry speed')
    if name=='throttle_in_turn' and 'allow_error' in p:
        p.setdefault('lat_acc_end',p['lat_acc'])
    if name=='throttle_in_turn' and 'acceleration' in p and p['acceleration']<=0:
        raise ValueError('Select a positive target acceleration')
    if name=='throttle_in_turn' and 'acceleration' in p:
        p.pop('final_throttle',None)
        p.pop('step_duration',None)
    if radius and p.get('steering_method',p.get('steer_method','OPEN'))!='OPEN':
        raise ValueError('Cornering radius requires OPEN steering')
    if p.get('setup_method') in ('STRAIGHT','SKID_PAD') and (p['setup_method']=='SKID_PAD')!=('turn_radius' in p):
        raise ValueError('Setup incompatible with maneuver')
    if p.get('initial_frequency',0)>p.get('maximum_frequency',0): raise ValueError('frequency limits')
    if p.get('trans_method')=='OPEN' and p['gear']=='AUTO': raise ValueError('Open transmission requires gear')
    if name.startswith('crc_open') and p['gear']=='AUTO': p['gear']='HOLD'
    if name in ('accel_open','brake_open') and p['gear']=='AUTO': p['gear']='HOLD'
    duration=p.get('end_time',p.get('abort_time',p.get('brake_duration',5.)))
    if (name.startswith('braking_in_turn') or name=='throttle_in_turn') and p.get('start_time',0)>=duration:
        raise ValueError('Pedal start must precede the end of the test')
    return Program(name,p,duration,curves=curves,split_mu=split_mu,**(robot or {}))

def csv_program(path,*,initial_speed=0.,interpolation='linear',robot=None):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        rows=csv.reader(f)
        headers=next(rows,[])
        if len(headers)<2 or headers[0]!='time_s' or len(set(headers))!=len(headers) or set(headers[1:])-AXES:
            raise ValueError('Expected time_s and unique supported axes')
        columns={k:[] for k in headers[1:]}
        for i,row in enumerate(rows,2):
            if len(row)!=len(headers): raise ValueError('CSV width at row '+str(i))
            t,*vals=map(float,row)
            for k,v in zip(columns,vals): columns[k].append((t,v))
    for k,points in columns.items():
        curve(points,k)
        if points[0][0]!=0: raise ValueError('Start CSV at time_s=0')
    if 'speed_kmh' in columns and {'gas','brake'}&columns.keys(): raise ValueError('Conflicting pedals and PID')
    if len({'yaw_rad_s','curvature_1_m','steer_deg'}&columns.keys())>1: raise ValueError('Conflicting steering commands')
    check_pedals(columns,interpolation)
    return Program('csv',dict(initial_speed=finite(initial_speed,'initial_speed'),step_size=.003,gear='AUTO'),
                   points[-1][0],curves=columns,interpolation=interpolation,**(robot or {}))

def check_pedals(columns,interpolation):
    if {'gas','brake'}<=columns.keys():
        ts=sorted({x for axis in ('gas','brake') for x,_ in columns[axis]})
        if interpolation=='linear': ts+=[(x+y)/2 for x,y in zip(ts,ts[1:])]
        if any(sample(columns['gas'],t,interpolation=='hold')*sample(columns['brake'],t,interpolation=='hold') for t in ts):
            raise ValueError('Overlapping gas and brake. Insert an all-zero transition row.')

def run_event(name,*,simulation=None,observer=None,exports=(),hz=100,**kwargs):
    return event(name,**kwargs).run(simulation,observer,exports=exports,hz=hz)

def run_csv(path,*,simulation=None,observer=None,exports=(),hz=100,**kwargs):
    return csv_program(path,**kwargs).run(simulation,observer,exports=exports,hz=hz)


def blend(t,start,duration,shape='SMOOTH'):
    if t<start: return 0.
    u=min(1.,(t-start)/duration) if duration else 1.
    return u if shape=='LINEAR' else u*u*(3-2*u)


def steering_profile(c):
    """Resolve no-slip handwheel targets once, using the loaded car's geometry and lock."""
    if not radius_mode(c.params):
        return c.params,c.curves
    if c.wheelbase_m is None or c.steering_ratio is None:
        raise ValueError('Cornering radius requires loaded vehicle geometry')
    def angle(radius):
        radians=c.steering_ratio*math.atan(c.wheelbase_m/radius)
        if abs(math.degrees(radians))>c.lock_deg/2:
            raise ValueError(f'Cornering radius {radius:g} m exceeds measured handwheel lock')
        return radians
    p=c.params.copy()
    if c.mode=='embankment':
        # A zero table entry denotes straight ahead. Interpolate angles, never radii.
        points=[(t,math.degrees(angle(r)) if r else 0.) for t,r in c.curves['radius_m']]
        return p,{'steer_deg':points}
    target=angle(p['cornering_radius_m'])
    if c.mode=='ramp_steer':
        target/=c.duration_s-p['start_time']
    p[ANGLE_TARGETS.get(c.mode,'initial_steer')]=target
    return p,c.curves


def steering(name,p,t):
    """Open-loop angular inputs in radians."""
    u=max(0.,t-p.get('start_time',0.))
    a=p.get('initial_steer',0.)
    if name=='step_steer': return a+(p['final_steer']-a)*blend(t,p['start_time'],p['duration'],p.get('step_shape'))
    if name=='ramp_steer':
        limit=p.get('ramp_limit',math.inf)
        return a+clip(u*p['ramp'],-limit,limit)
    if name=='sine_steer': return a+p['amplitude']*math.sin(math.tau*u/p['cycle_length'])
    if name=='impulse_steer': return p['maximum_steer']*math.sin(math.pi*min(u/p['duration'],1.))
    if name=='swept_steer':
        rate=p['frequency_rate']
        f=p['initial_frequency']
        ramp=min(u,(p['maximum_frequency']-f)/rate) if rate else u
        cycles=f*ramp+.5*rate*ramp**2+p['maximum_frequency']*(u-ramp)
        return a+p['maximum_steer']*math.sin(math.tau*cycles)
    if name=='fish_hook':
        return a*blend(t,0,p['transition_time1'])+p['final_steer']*blend(t,p['transition_time2'],p['transition_time3']-p['transition_time2'])
    if name=='drift': return p['steer_value']*blend(t,1.,4.)
    return a

class Driver:
    def __init__(self,c):
        self.c,self.name=c,c.mode
        self.p,self.curves=steering_profile(c)
        self.speed=PID(c.speed_pid,-c.brake_limit,c.throttle_limit)
        self.turn=PID(c.yaw_pid,-c.lock_deg/2,c.lock_deg/2)
        self.sign=1 if self.p.get('turn_direction','LEFT')=='LEFT' else -1
        self.elapsed=self.stable=self.angle=self.t=self.entry_pedal=self.pedal=0.
        self.distance=self.approach=self.filtered=self.next_sample=self.shift_wait=self.gear_error=0.
        self.running=False
        self.origin=None
        self.reason=''
        self.end_condition=None
        self.last=None
        self.entry_angle=0.
        self.hold=None
        self.goal=self.p['initial_speed']
        self.shift_key=None
        self.shift_time=0.
        self.column_rate=0.

    def stop(self,reason):
        self.reason=reason
        return Demand(phase=reason,t=self.t)

    def finish(self,condition):
        self.end_condition=condition
        return self.stop('complete')

    def follow_speed(self,s,dt,speed,accel=0.):
        if not 0<=speed*3.6<self.c.max_kmh: raise ValueError('Target speed exceeds bounds')
        effort=self.speed.step(speed,s.speed,dt,self.c.feedforward*accel)
        self.pedal+=clip(effort-self.pedal,-3*dt,3*dt)
        return self.pedal

    def follow_yaw(self,s,dt,yaw,curvature=0.):
        if curvature and (self.c.wheelbase_m is None or self.c.steering_ratio is None):
            raise ValueError('Curvature control requires loaded vehicle geometry or explicit overrides')
        feed=math.degrees(math.atan(self.c.wheelbase_m*curvature))*self.c.steering_ratio if curvature else 0.
        target=self.turn.step(yaw,s.yaw,dt,feed) if s.speed>1 else feed
        self.angle+=clip(target-self.angle,-240*dt,240*dt)
        return self.angle

    def follow_path(self,s,dt,car,split=False):
        x,z,dx,dz=(car[k] for k in ('position.x','position.z','look.x','look.z'))
        if split: ox,oz,hx,hz=0.,0.,0.,-1.
        else: ox,oz,hx,hz=self.origin
        along=(x-ox)*hx+(z-oz)*hz
        lateral=(x-ox)*hz-(z-oz)*hx
        look=max(4.,s.speed*.55)
        ref=0.
        if not split and 'path' in self.c.curves:
            ref=sample(self.c.curves['path'],along+look)+self.p.get('lateral_path_offset',0.)
        heading=math.atan2(dx*hz-dz*hx,dx*hx+dz*hz)
        error=math.atan2(ref-lateral,look)-heading
        curvature=2*math.sin(error)/look
        return self.follow_yaw(s,dt,s.speed*curvature,curvature)

    def release(self,live,dt):
        # Explicitly model a freely rotating shaft. Only an angle can be sent to AC.
        # CSP reports negative return torque for a left turn in our positive-left convention.
        torque=live['lua']['car.steerTorque']
        if not math.isfinite(torque): raise RuntimeError('No steering feedback')
        inertia=self.c.column_inertia
        self.column_rate=(inertia*self.column_rate+dt*torque)/(inertia+dt*self.c.column_damping)
        self.angle+=math.degrees(self.column_rate*dt)
        return self.angle

    def select_gear(self,gear,car,extra,dt):
        self.shift_wait-=dt
        self.shift_time-=dt
        if gear=='AUTO': return True
        current=car['gear']-1
        extra['autoshift']=0
        if self.shift_time>0 and self.shift_key: extra[self.shift_key]=1
        if current==gear:
            self.gear_error=0.
            return True
        self.gear_error+=dt
        if self.gear_error>3.: raise RuntimeError('Requested gear unavailable')
        if self.shift_wait<=0 and current>=0:
            self.shift_key='shift' if current<gear else 'gearDown'
            extra[self.shift_key]=1
            self.shift_time=.06
            self.shift_wait=.45
        return False

    def update_live(self,s,dt,live):
        c,p,name=self.c,self.p,self.name
        if self.reason: return self.stop(self.reason)
        if not all(math.isfinite(x) for x in (s.speed,s.yaw,s.ay,s.ax,dt)) or not 0<dt<=.1:
            return self.stop('invalid telemetry or timestep')
        if not 0<=s.speed*3.6<c.max_kmh or abs(s.ay)>c.max_g or abs(s.yaw)>2.5:
            return self.stop('vehicle limit')
        car=live['car']
        self.elapsed+=dt
        turning='turn_radius' in p
        split=name=='braking_split_mue'
        gear=p['gear']
        if self.running:
            self.t+=dt
            self.distance+=s.speed*dt
            if self.t+1e-9>=c.duration_s and (name!='csv' or self.last.t>=c.duration_s):
                return self.finish('abort_time' if 'abort_time' in p else 'duration')
            if 'stop_distance' in p and self.distance>=p['stop_distance']: return self.finish('stop_distance')
            if 'stop_below' in p and s.speed<=p['stop_below']: return self.finish('stop_below')
            if 'stop_above' in p and s.speed>=p['stop_above']: return self.finish('stop_above')
            if ('minimum_speed' in p and s.speed<=p['minimum_speed'] and self.t>p.get('start_time',0)):
                return self.finish('minimum_speed')
            if name.startswith('crc_') and s.speed>=p['final_speed']: return self.finish('final_speed')
            if name=='embankment' and abs(live['physics']['roll'])>=p['rollangle']: return self.finish('rollangle')
            if name=='iso_lane_change' and self.distance>=p['distance']-p['distance_error']: return self.finish('distance')
            if split:
                value={'VELOCITY':s.speed,'TIME':self.t,'DISTANCE':self.distance,'LON_ACCEL':s.ax*9.81}[p['end_condition']]
                err=value-p['end_value']
                tol=p['allowed_error3']
                ok={'<<':err<=tol,'>>':err>=-tol,'==':abs(err)<=tol}[p['end_operator']]
                self.filtered=self.filtered+dt if ok else 0.
                if ok and self.filtered>=p['filter_time']: return self.finish(p['end_condition'])
        else:
            if self.elapsed>=c.timeout_s: return self.stop('entry timeout')
            self.approach+=s.speed*dt
            angle=0.
            ready=abs(s.speed-self.goal)<=p.get('allowed_error1',c.speed_tol_kmh/3.6)
            if turning:
                distance=0. if p.get('entry_profile')=='DIRECT' else p.get('entry_distance',0.)
                fraction=min(1.,self.approach/max(distance,1e-6))
                curvature=self.sign*fraction/p['turn_radius']
                angle=self.follow_yaw(s,dt,s.speed*curvature,curvature)
                ready &= fraction==1 and abs(s.yaw-s.speed*curvature)<=c.turn_tol*abs(s.speed*curvature)
                if 'allow_error' in p and p.get('entry_profile')!='DIRECT':
                    ref=p.get('lat_acc_end',p.get('lat_accel_end',p.get('lat_acc')))
                    ready &= abs(self.sign*s.ay*9.81-abs(ref))<=p['allow_error']
            elif split:
                angle=self.follow_path(s,dt,car,True)
                ready &= abs(s.ax*9.81)<=p['allowed_error2'] and abs(car['position.x'])<.35 and abs(car['look.x'])<.02
            else: ready &= abs(s.yaw)<.035
            extra={}
            if type(gear)==int and (s.speed>=self.goal*.7 or self.goal==0):
                ready &= self.select_gear(gear,car,extra,dt)
            self.stable=self.stable+dt if ready else 0.
            settle=p.get('settle_time',1. if split else c.settle_s) if self.goal>0 else 0.
            if p.get('entry_profile')=='DIRECT': settle=c.settle_s
            if self.stable<settle+p.get('trigger_delay',0.) or self.approach<p.get('trigger_distance',0.):
                pedal=self.follow_speed(s,dt,self.goal)
                return Demand(angle,max(pedal,0.),max(-pedal,0.),self.goal,'entry',0.,extra)
            self.running=True
            self.entry_pedal=self.pedal
            self.entry_angle=angle
            self.origin=tuple(car[k] for k in ('position.x','position.z','look.x','look.z'))
            self.hold=max(1,car['gear']-1)
            if split:
                grips=[live['lua'][w+'.surfaceGrip'] for w in ('FL','FR','RL','RR')]
                if any(abs(a-b)>.0001 for a,b in zip(grips,list(c.split_mu)*2)):
                    return self.stop('split grip lost on entry')
        t=min(c.duration_s,self.t)
        if t+1e-9>=self.next_sample or t>=c.duration_s:
            self.next_sample=(math.floor((t+1e-9)/p['step_size'])+1)*p['step_size']
            self.values={k:sample(v,t,c.interpolation=='hold' or k in ('gear','drs','kers'))
                         for k,v in self.curves.items() if k!='path'}
            self.open_angle=math.degrees(steering(name,p,t))
            self.sample_time=t
        a=self.values
        ts=self.sample_time
        angle=self.open_angle
        method=p.get('steering_method',p.get('steer_method','OPEN'))
        if turning:
            angle=self.entry_angle
            if name.startswith('cornering_steer_release'):
                angle=self.release(live,dt)
            elif name.startswith('crc_') or method=='MACHINE':
                curvature=self.sign/p['turn_radius']
                angle=self.follow_yaw(s,dt,s.speed*curvature,curvature)
            elif name.startswith('lift_off_turn_in') and p['steering_control_type']=='RAMP':
                angle+=math.degrees(p['ramp']*max(0.,ts-p['start_time']))
        elif method=='MACHINE' or 'path' in c.curves:
            angle=self.follow_path(s,dt,car,split)
        elif name in ('csv','vtd_adams','embankment'):
            angle=a.get('steer_deg',0.)
            if 'yaw_rad_s' in a or 'curvature_1_m' in a:
                k=a.get('curvature_1_m',0.)
                angle=self.follow_yaw(s,dt,a.get('yaw_rad_s',k*s.speed),k)
        elif 'cornering_radius_m' not in p and p.get('steering_mode',p.get('steer_mode'))=='RELATIVE':
            angle+=self.entry_angle
        extra={k:int(a[k]) for k in ('drs','kers') if k in a}
        if 'handbrake' in a: extra['handbrake']=a['handbrake']
        if gear=='HOLD': gear=self.hold
        if name.startswith('crc_closed') or name=='accel_open_shift' or p.get('trans_method')=='MACHINE': gear='AUTO'
        if 'gear' in a: gear=int(a['gear'])
        self.select_gear(gear,car,extra,dt)
        if 'clutch' in a or '_clu' in name or p.get('clutch_control_type')=='STEP' or name=='fish_hook':
            clutch=a['clutch'] if 'clutch' in a else (0. if name=='fish_hook' else 1-blend(ts,p['clutch_delay'],p['clutch_duration']))
            extra.update(clutch=clutch,autoclutchStart=0,autoclutchChange=0)
        if name=='embankment':
            extra.update(clutch=1-blend(ts,p['start_time'],.5),autoclutchStart=0,autoclutchChange=0)
        target=self.goal
        accel=0.
        direct=None
        if name in ('csv','vtd_adams'):
            if 'speed_kmh' in a: target=a['speed_kmh']/3.6
            else: direct=a.get('gas',0.)-a.get('brake',0.)
        elif name.startswith('crc_'):
            accel=p['accel_rate']
            target=min(p['final_speed'],self.goal+accel*ts)
        elif name=='throttle_in_turn' and 'acceleration' in p:
            if ts>=p['start_time']:
                accel=p['acceleration']
                target=self.goal+accel*(ts-p['start_time'])
        elif name=='throttle_in_turn' or (name.startswith('braking_in_turn') and 'final_brake' in p):
            end=p['final_throttle'] if name=='throttle_in_turn' else -p['final_brake']
            direct=self.entry_pedal+(end-self.entry_pedal)*blend(ts,p['start_time'],p['step_duration'],'LINEAR')
        elif name in ('accel_closed','brake_closed','braking_in_turn','braking_in_turn_dyn','power_off_cornering_eng'):
            start=p.get('start_time',1. if name=='braking_in_turn' else .1)
            if ts>=start:
                accel=p['acceleration'] if name=='accel_closed' else -abs(p.get('brake_decel',p.get('deceleration')))
                target=max(0.,self.goal+accel*(ts-start))
        elif name.startswith('accel_open'):
            direct=p['final_throttle']*blend(ts,p['start_time'],p['step_duration'])
        elif name=='brake_open':
            direct=max(0.,self.entry_pedal)*(1-blend(ts,0.,p['start_time']))-p['final_brake']*blend(ts,p['start_time'],p['step_duration'])
        elif name.startswith(('power_off','lift_off')) or split:
            direct=max(0.,self.entry_pedal)*(1-blend(ts,p.get('throttle_start_time',p.get('throttle_delay')),p['throttle_duration'],p.get('pedal_shape')))
            if split and ts>=p['brake_start']: direct=-p['brake_final']*blend(ts,p['brake_start'],p['brake_duration'])
        elif name=='drift': direct=clip(p['initial_throttle']+p['throttle_ramp']*max(0.,ts-5),0.,1.)
        elif name in ('fish_hook','embankment'): direct=0.
        elif name=='3d_road':
            if 'speed_kmh' in a: target=a['speed_kmh']/3.6
            elif p['speed_control_method']=='LON_ACCEL' and ts>=p['start_time']:
                accel=p['acceleration_target']
                target=max(0.,self.goal+accel*(ts-p['start_time']))
        elif p.get('speed_method',p.get('long_method'))=='OPEN':
            direct=self.entry_pedal if p.get('speed_mode','RELATIVE')=='RELATIVE' else 0.
        if direct is None: pedal=self.follow_speed(s,dt,target,accel)
        else: pedal,target=direct,None
        if abs(angle)>c.lock_deg/2: return self.stop('command exceeds measured handwheel lock')
        self.last=Demand(angle,max(pedal,0.),max(-pedal,0.),target,'test',t,extra)
        return self.last
