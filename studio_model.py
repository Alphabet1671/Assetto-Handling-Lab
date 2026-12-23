"""CM selections and a portable batch format shared by the Handling Lab UI and tests."""
import json
import math
import re
import tempfile
from dataclasses import asdict, fields
from pathlib import Path

from ground import validate_mu
from locations import GAME, ROOT
from logtools import FORMATS
from programs import (CHOICES, DEFAULTS, PARAMETERS, UNAVAILABLE, OPTIONAL, Program, csv_program,
                      STEERING_SELECTOR, event, radius_mode, steering, steering_profile)
from run import presets
from robot import Config
from simulation import GEOMETRY, Simulation

STREAMS = ('car','lua','physics','static','input','public','python','graphics')
OUTPUTS = (*FORMATS, *('csv.' + name for name in STREAMS))
TUNING = ('speed_pid','yaw_pid','settle_s','timeout_s','speed_tol_kmh','turn_tol',
          'max_kmh','max_g','throttle_limit','brake_limit')
FILES = ('3d_road_file','dcd_file','path_file','csv')
SPECIAL = {
    'fish_hook': dict(initial_steer=.6, final_steer=-1.2),
    'drift': dict(end_time=8.),
    'throttle_in_turn': dict(initial_speed=35/3.6, start_time=0.,step_duration=.25,final_throttle=.4,end_time=2.),
    'braking_split_mue': dict(brake_duration=.25, steering_method='MACHINE', split_mu=[.55,1.]),
    'iso_lane_change': dict(abort_time=25., path_file=''),
    '3d_road': {'3d_road_file':'0,0\n100,0\n200,2\n500,2\n'},
    'embankment': dict(rollangle=.2, steering_function=[[0,0],[1,0],[3,.2],[5,0]]),
    'vtd_adams': dict(steering_function=[[0,0],[5,0]], throttle_function=[[0,.2],[5,0]],
                      braking_function=[[0,0],[5,0]], gear_function=[[0,2],[5,2]])
}

def catalog():
    defaults = {f.name:f.default for f in fields(Program)}
    result = {}
    for name, keys in PARAMETERS.items():
        if name in UNAVAILABLE:
            continue
        robot = {k:defaults[k] for k in (*TUNING,'feedforward')}
        if name.startswith('cornering_steer_release'):
            robot.update(column_inertia=.08, column_damping=1.5)
        params = {k:DEFAULTS.get(k) for k in keys} | SPECIAL.get(name,{})
        if name in STEERING_SELECTOR and name!='embankment':
            params['cornering_radius_m']=None
        result[name] = dict(params=params, robot=robot)
    result['csv'] = dict(params=dict(initial_speed=0., interpolation='linear',
                                    csv=(ROOT/'example_inputs.csv').read_text()),
                         robot={k:defaults[k] for k in (*TUNING,'feedforward')})
    for key, cfg in presets().items():
        data = asdict(cfg)
        result['preset.'+key] = dict(
            params={k:v for k,v in data.items() if k not in (*TUNING,*GEOMETRY,'lock_deg','mode')},
            robot={k:data[k] for k in TUNING})
    return result

CATALOG = catalog()
OPTIONS = CHOICES | dict(gear=['AUTO',*range(1,13)],direction=[1,-1],interpolation=['linear','hold'])

def cars():
    result = {}
    for folder in (GAME/'content/cars').iterdir():
        if not (folder/'skins').is_dir() or not re.fullmatch(r'[\w-]+', folder.name):
            continue
        try:
            title = json.loads((folder/'ui/ui_car.json').read_text(encoding='utf-8-sig'), strict=False)['name']
        except (OSError,ValueError,KeyError,TypeError):
            title = folder.name.replace('_',' ')
        result[folder.name] = str(title)
    return dict(sorted(result.items(), key=lambda item:item[1].casefold()))

def outputs(formats, hz):
    if not isinstance(formats,list) or set(formats)-set(OUTPUTS) or len(formats)!=len(set(formats)):
        raise ValueError('Choose distinct export formats')
    if type(hz)!=int or not 1<=hz<=1000:
        raise ValueError('MoTeC rate must be an integer from 1 to 1000 Hz')

def normalize(job, installed):
    if not isinstance(job,dict):
        raise ValueError('Expected a test object')
    if 'preset' in job:
        name = 'preset.'+job['preset']
        args = {k:v for k,v in job.items() if k not in ('preset','car','mu',*GEOMETRY)}
        job = dict(id=name,car=job.get('car','lotus_elise_sc'),mu=job.get('mu',1),
                   params={k:v for k,v in args.items() if k not in TUNING},
                   robot={k:v for k,v in args.items() if k in TUNING})
    if set(job)-{'id','car','mu','minimal','dashboard','exports','hz','robot','params'}:
        raise ValueError('Unknown test option')
    name = job['id']
    if name not in CATALOG or job['car'] not in installed:
        raise ValueError('Unknown maneuver or unavailable car')
    item = dict(mu=1.,minimal=True,dashboard=False,exports=[],hz=100) | job
    for key in ('minimal','dashboard'):
        if type(item[key])!=bool:
            raise ValueError(key)
    outputs(item['exports'],item['hz'])
    if name=='braking_split_mue' and job.get('mu') is not None:
        raise ValueError('Use split grip alone for split braking')
    item['mu'] = None if name=='braking_split_mue' else validate_mu(item['mu'])
    for group, schema in CATALOG[name].items():
        if group=='params':
            schema=schema | {k:None for k in OPTIONAL.get(name,()) if k in item.get(group,{})}
        # Earlier saved jobs could include car geometry. Never reuse it for another car.
        merged = schema | {k:v for k,v in item.get(group,{}).items() if k not in GEOMETRY}
        if merged.keys()!=schema.keys():
            raise ValueError('Unknown '+group+' field')
        for k,v in merged.items():
            if v is None and schema[k] is not None:
                raise ValueError('Missing '+k)
            if k in FILES and not isinstance(v,str):
                raise ValueError('Expected table text for '+k)
        item[group] = merged
    return item

def compile_job(item):
    name = item['id']
    sim = Simulation(item['car'],item['mu'],item['minimal'],item['dashboard'])
    params = {k:v for k,v in item['params'].items() if v is not None}
    tuning = item['robot']
    if name.startswith('preset.'):
        return sim, Config(mode=presets()[name[7:]].mode,**params,**tuning)
    # File fields always contain data. Never follow paths supplied by imported batches.
    with tempfile.TemporaryDirectory() as tmp:
        for key in FILES:
            if params.get(key):
                dest = Path(tmp)/(key+'.csv')
                dest.write_text(params[key],encoding='utf-8')
                params[key] = str(dest)
        if name=='csv':
            return sim,csv_program(params.pop('csv'),robot=tuning,**params)
        return sim,event(name,robot=tuning,**params)

def prepare(jobs, installed):
    if not isinstance(jobs,list) or not 1<=len(jobs)<=200:
        raise ValueError('Choose 1 to 200 tests')
    result = []
    for i, job in enumerate(jobs,1):
        try:
            item = normalize(job,installed)
            sim,cfg = compile_job(item)
            result.append((item,sim,cfg))
        except (ValueError,KeyError,TypeError,OSError,ArithmeticError,IndexError,AttributeError) as exc:
            raise ValueError(f'Test {i} — {exc}') from exc
    return result

def preview(cfg):
    if cfg.mode not in ('step_steer','sine_steer','impulse_steer','ramp_steer','swept_steer','fish_hook','drift'):
        return []
    if radius_mode(cfg.params) and (cfg.wheelbase_m is None or cfg.steering_ratio is None):
        return []
    p,_=steering_profile(cfg)
    return [math.degrees(steering(cfg.mode,p,cfg.duration_s*i/240)) for i in range(241)]
