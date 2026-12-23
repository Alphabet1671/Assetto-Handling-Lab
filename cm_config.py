"""CM Quick Drive settings schema and conversion to the same jobs as the Python API."""
from configparser import ConfigParser
from pathlib import Path
import json
import math
import studio_model as model
import cm_maneuvers as menu
from programs import ANGLE_TARGETS, STEERING_INPUTS, STEERING_SELECTOR
from locations import ROOT, CFG, GAME

PUBLISHED = CFG/'extension/state/lua/new_modes/handling-lab__settings.ini'
SCHEMA = ROOT/'cm-mode/settings.ini'
IDS = menu.IDS
# Preserve the order of existing field tags, independently of the dropdown order.
NAMES = ['sine_steer','ramp_steer','step_steer','braking_in_turn','csv']
NAMES += [k for k in model.CATALOG if k in menu.VARIANTS and k not in NAMES]
LABELS = dict(initial_speed='Initial speed, km/h', end_time='End time, s', start_time='Start time, s',
              final_speed='Final speed, km/h', minimum_speed='Minimum speed, km/h',
              speed_kmh='Speed, km/h', max_kmh='Maximum speed, km/h', stop_kmh='Stop speed, km/h',
              speed_tol_kmh='Speed tolerance, km/h', allowed_error1='Entry speed tolerance, km/h',
              amplitude='Amplitude - steering wheel angle, deg', cycle_length='Cycle length, s', ramp='Ramp, deg/s',
              maximum_steer='Amplitude - steering wheel angle, deg', steer_value='Steering wheel angle, deg',
              initial_steer='Initial steer, deg', final_steer='Final steer, deg',
              amplitude_deg='Amplitude - steering wheel angle, deg', rate_deg_s='Steering rate, deg/s',
              steering_function='Time and steering wheel angle, s and deg', rollangle='Body roll limit, rad',
              speed_pid='Speed PID, P / I / D', yaw_pid='Yaw PID, P / I / D', csv='Input CSV',
              turn_radius='Turn radius, m', split_mu='Left and right mu', step_size='Step size, s',
              brake_decel='Target deceleration, m/s²', final_throttle='Throttle, 0 to 1',
              final_brake='Brake pedal, 0 to 1', step_duration='Pedal rise time, s',
              entry_distance='Entry distance, m', allow_error='Lateral acceleration tolerance, m/s²',
              settle_time='Stable time, s',settle_s='Stable time, s',turn_tol='Yaw tolerance, fraction',
              lat_acc_end='Entry target, m/s²',lat_accel_end='Entry target, m/s²',
              lat_acc='Lateral acceleration, m/s²',lat_accel='Lateral acceleration, m/s²',
              acceleration='Acceleration, m/s²',deceleration='Deceleration, m/s²',
              accel_rate='Speed ramp, m/s²',frequency_rate='Frequency rate, Hz/s',
              initial_frequency='Initial frequency, Hz',maximum_frequency='Maximum frequency, Hz',
              duration='Transition time, s',abort_time='Time limit, s',throttle_duration='Release time, s')
PROGRESSIVE={'entry_distance','lat_acc_end','lat_accel_end','allow_error','settle_time'}


def fields():
    groups = {}
    for name in NAMES:
        for section,values in model.CATALOG[name].items():
            if name=='throttle_in_turn' and section=='params':
                values=values | dict(entry_distance=10.,lat_acc_end=None,allow_error=.4,settle_time=.75)
            for key,default in values.items():
                if key=='steering_input1':  # Split-grip entry is always straight.
                    continue
                if key in ('setup_method','static_setup'):  # Entry geometry follows the chosen test.
                    continue
                identity = (section,key,json.dumps(default))
                groups.setdefault(identity,[]).append(name)
    count = {}
    for (section,key,raw),names in groups.items():
        count[key] = count.get(key,0)+1
        tag = key.upper()+('_'+str(count[key]) if count[key]>1 else '')
        yield tag,section,key,json.loads(raw),names


TIMING = ('setup_method','initial_speed','speed_kmh','gear','static_setup','direction',
          'start_time','end_time','duration_s','step_size','abort_time')

# The robot, JSON batches and input file formats retain their API units.
# Distinct CM keys prevent older presets from interpreting radians as degrees
# or m/s as km/h. AMPLITUDE_DEG is already used by the Quick presets.
ANGLES = {'initial_steer','final_steer','maximum_steer','amplitude','steer_value','ramp','steering_function'}
SPEEDS = {'initial_speed','final_speed','minimum_speed','allowed_error1'}
EXIT_SPEED = {'end_value':'End speed, km/h','allowed_error3':'End speed tolerance, km/h'}


def display_tag(tag,key,velocity=False):
    if key in ANGLES:
        return tag+('_DEG_S' if key=='ramp' else '_DEGREES')
    if key in SPEEDS or (key in EXIT_SPEED and velocity):
        return tag+'_KMH'
    return tag


def display_default(key,value):
    if key=='steering_function':
        return [[t,round(math.degrees(a),6)] for t,a in value]
    if key in ANGLES:
        return round(math.degrees(value),6)
    if key in SPEEDS or key in EXIT_SPEED:
        return round(value*3.6,9)
    return value


def robot_value(key,value,default):
    # Preserve the exact API default when CM displays a rounded angle.
    if value==display_default(key,default):
        return default
    if key=='steering_function':
        if any(len(row)!=2 for row in value):
            raise ValueError('Enter time and steering angle in degrees as pairs')
        return [[t,math.radians(a)] for t,a in value]
    return math.radians(value) if key in ANGLES else value/3.6


def panel(section,key):
    if section=='robot':
        return 'ROBOT' if key in ('speed_pid','yaw_pid','settle_s','timeout_s','speed_tol_kmh',
                                    'turn_tol','feedforward') else 'LIMITS'
    if key in TIMING or key in STEERING_INPUTS or key=='cornering_radius_m':
        return 'PARAMS'
    if key in PROGRESSIVE or key in ('allowed_error1','allowed_error2','allowed_error3','end_condition','end_operator',
               'end_value','filter_time','minimum_speed'):
        return 'ENDING'
    if key.endswith(('_method','_mode','_input','_input1','_input2','_control_type')) or key in (
            'clutch_delay','clutch_duration','throttle_delay','throttle_duration','throttle_start_time'):
        return 'CONTROL'
    return 'PARAMS'


# CM assigns separate keys to methods with different defaults. Derive these
# from the same tags used for the menu and for reading saved choices.
OPEN_METHOD = {n:tag for tag,_,k,_,names in fields() if k in ('steering_method','steer_method')
               for n in names if n in STEERING_SELECTOR}


def open_condition(names):
    groups={}
    for name in names:
        groups.setdefault(OPEN_METHOD.get(name),[]).append(name)
    return '('+' or '.join('('+menu.visible(group)+' and '+method+':OPEN)' if method
                           else menu.visible(group) for method,group in groups.items())+')'


def angle_field(name,key):
    return name in STEERING_SELECTOR and (key=='initial_steer' or key==ANGLE_TARGETS.get(name))


def schema():
    lines = ['[SETTINGS]']
    def add(key,default,title,kind='',when=''):
        comment = title + ('; '+kind if kind else '') + ('; visible with '+when if when else '')
        lines.append(f'{key}={default} ; {comment}')
    add('PLAN','SINGLE','Run','SINGLE for Single maneuver, FILE for Batch JSON, MANUAL for Manual practice')
    # A new selector keeps obsolete saved PAGE=SETUP/EXPORT values from hiding the form.
    add('VIEW','PARAMS','Show','PARAMS for Maneuver and exports, RUN for Session, CONTROL for Control methods, ENDING for Entry and exit, ROBOT for Robot tuning, LIMITS for Limits and vehicle')
    add('EVENT',IDS[NAMES[0]],'Maneuver',', '.join(IDS[k]+' for '+title for k,title in menu.TITLES.items()),'PLAN:SINGLE')
    add('BATCH','','Batch file','global file (JSON files|*.json)','PLAN:FILE')
    add('MU','1','Road friction factor','number','VIEW:RUN and PLAN:SINGLE and not EVENT:BRAKING_SPLIT_MUE_ID')
    add('REPEAT','1','Repetitions','number','VIEW:RUN and not PLAN:MANUAL')
    add('SMALL','1','Small window','1 or 0','VIEW:RUN and not PLAN:MANUAL')
    add('HUD','1','Show dashboard','1 or 0','VIEW:RUN and not PLAN:MANUAL')
    menu.controls(add)
    # Order after assigning tags so existing presets keep their original parameter keys.
    order = {key:i for i,key in enumerate(TIMING)}
    def position(field):
        _,_,key,_,names=field
        # Keep the selector beside the active value. CM collapses the inactive
        # field, so the two units can share a slot without sharing saved numbers.
        if key=='steering_input':
            return (1,0)
        if any(ANGLE_TARGETS.get(n)==key for n in names):
            return (1,1)
        return (order.get(key,len(order)),2)
    for tag,section,key,value,names in sorted(fields(),key=position):
        when = 'VIEW:'+panel(section,key)+' and PLAN:SINGLE'
        if key=='steering_input':
            when+=' and '+open_condition(STEERING_SELECTOR)
            add(tag,value,'Steering input','ROTATION for Rotation, CORNERING_RADIUS for Cornering radius',when)
            radius=when+' and STEERING_INPUT:CORNERING_RADIUS'
            add('CORNERING_RADIUS_M','100','Amplitude - cornering radius, m (+ left, - right)','number',
                radius+' and not EVENT:EMBANKMENT_ID')
            add('RADIUS_TABLE','0,0 | 1,0 | 3,100 | 5,0','Time and radius, s and m (0 straight)','',
                radius+' and EVENT:EMBANKMENT_ID')
            continue
        if key in (*STEERING_INPUTS,'cornering_radius_m'):
            continue
        if len(names)<len(NAMES):
            when += ' and '+menu.visible(names)
        if key in PROGRESSIVE:
            when+=' and ENTRY_PROFILE:PROGRESSIVE'
        if key=='settle_s':
            when+=' and not ('+menu.events(menu.TURNS)+' and ENTRY_PROFILE:PROGRESSIVE)'
        if key=='brake_decel':
            when+=' and (not EVENT:BRAKING_IN_TURN_ID or TURN_BRAKE:TARGET)'
        if key=='cycle_length': when+=' and SINE_PERIOD:PERIOD'
        if key=='frequency_rate': when+=' and SWEEP_PROFILE:RATE'
        if key in ('step_duration','final_throttle') and 'throttle_in_turn' in names:
            when+=' and TURN_THROTTLE:PEDAL'
        affected=[n for n in names if angle_field(n,key)]
        if affected:
            other=[n for n in names if n not in affected]
            when+=' and (STEERING_INPUT:ROTATION'+(' or '+menu.visible(other) if other else '')+')'
        if key in ('steer_mode','steering_mode'):
            when+=' and STEERING_INPUT:ROTATION'
        if key in EXIT_SPEED:
            add(display_tag(tag,key,True),display_default(key,value),EXIT_SPEED[key],'number',
                when+' and END_CONDITION:VELOCITY')
            # Time, distance and longitudinal acceleration retain their own units.
            when+=' and not END_CONDITION:VELOCITY'
        else:
            tag=display_tag(tag,key)
            value=display_default(key,value)
        kind = ''
        if key in model.FILES:
            value,kind = '', 'global file (CSV files|*.csv)'
        elif key in model.OPTIONS and len(model.OPTIONS[key])>1 and key!='end_operator':
            kind = ', '.join(str(v)+' for '+str(v).replace('_',' ') for v in model.OPTIONS[key])
        elif isinstance(value,list):
            value=' | '.join(','.join(map(str,p)) for p in value) if isinstance(value[0],list) else ','.join(map(str,value))
        elif value is None:
            value=''
        elif isinstance(value,(int,float)):
            kind='number'
        title=LABELS.get(key,key.replace('_',' ').capitalize())
        if key=='brake_duration':
            title='Brake rise time, s' if 'braking_split_mue' in names else 'Test duration, s'
        if key=='steering_method':
            kind='OPEN for Hold or prescribe angle, MACHINE for Track path'
        if key=='speed_method':
            kind='MACHINE for Hold speed, OPEN for Open loop'
        if key=='speed_mode':
            kind='RELATIVE for Hold entry pedal, ABSOLUTE for Coast'
            when+=' and SPEED_METHOD:OPEN'
        add(tag,value,title,kind,when)
    for tag,title in [('LD','MoTeC i2'),('MAT','MATLAB'),('MF4','MDF 4'),('CSVS','All CSV streams')]:
        add(tag,'0',title,'1 or 0','VIEW:PARAMS and not PLAN:MANUAL')
    add('RATE','100','MoTeC rate, Hz','number','VIEW:PARAMS and not PLAN:MANUAL')
    return '\n'.join(lines)+'\n'


def options(path=PUBLISHED):
    cfg = ConfigParser(interpolation=None,inline_comment_prefixes=(';',))
    cfg.read_string(SCHEMA.read_text(encoding='utf-8-sig'))
    if path.is_file():
        cfg.read_string(path.read_text(encoding='utf-8-sig'))
    return cfg['SETTINGS']


def read_local(value, suffix):
    file=Path(value)
    if (not file.is_absolute() or str(file).startswith('\\\\') or file.suffix.lower()!=suffix
            or not file.is_file() or file.stat().st_size>16*1024*1024):
        raise ValueError('Select a local '+suffix+' file up to 16 MiB')
    return file.read_text(encoding='utf-8-sig')


def jobs(opts, car):
    plan=opts['PLAN']
    if plan=='MANUAL':
        return []
    if plan=='FILE':
        rows=json.loads(read_local(opts['BATCH'],'.json'))
    elif plan=='SINGLE':
        name=menu.resolve(opts)
        job=dict(id=name,mu=None if name=='braking_split_mue' else float(opts['MU']),params={},robot={})
        selector=STEERING_SELECTOR.get(name)
        use_open=selector and (name not in OPEN_METHOD or opts[OPEN_METHOD[name]]=='OPEN')
        steering=opts['STEERING_INPUT'] if use_open else 'ROTATION'
        radius=steering=='CORNERING_RADIUS'
        progressive=opts['ENTRY_PROFILE']=='PROGRESSIVE' and menu.VARIANTS[name][0] in menu.TURNS
        for tag,section,key,default,names in fields():
            if name not in names:
                continue
            if key in PROGRESSIVE and not progressive: continue
            if key=='settle_s' and progressive: continue
            if key=='cycle_length' and opts['SINE_PERIOD']=='HZ': continue
            if key=='frequency_rate' and opts['SWEEP_PROFILE']=='END': continue
            if key=='brake_decel' and name.startswith('braking_in_turn') and opts['TURN_BRAKE']=='PEDAL': continue
            if key in ('step_duration','final_throttle') and name=='throttle_in_turn' and opts['TURN_THROTTLE']=='TARGET': continue
            if key=='speed_mode' and opts['SPEED_METHOD']!='OPEN': continue
            if key=='cornering_radius_m' and not radius:
                continue
            if key==selector:
                job[section][key]=steering
                continue
            ui_tag=display_tag(tag,key,opts['END_CONDITION']=='VELOCITY')
            if radius and angle_field(name,key):
                if key!='steering_function':
                    continue
                ui_tag='RADIUS_TABLE'
            raw=opts[ui_tag].strip()
            if key in model.FILES:
                if not raw and key=='csv':
                    raise ValueError('Select a CSV file under Maneuver and exports')
                value=read_local(raw,'.csv') if raw else default
            elif isinstance(default,list):
                values=[[float(x) for x in part.split(',')] for part in raw.split('|')]
                value=values if isinstance(default[0],list) else values[0]
                if (not isinstance(default[0],list) and (len(values)!=1 or len(value)!=len(default))
                        or any(not math.isfinite(x) for row in values for x in row)):
                    raise ValueError('Invalid values for '+key)
            elif isinstance(default,str):
                value=int(raw) if key=='gear' and raw.isnumeric() else raw
            else:
                value=None if default is None and not raw else float(raw)
                if value is not None and not math.isfinite(value):
                    raise ValueError('Nonfinite '+key)
            if ui_tag!=tag and ui_tag!='RADIUS_TABLE':
                value=robot_value(key,value,default)
            job[section][key]=value
        menu.configure(name,job['params'],opts)
        rows=[job]
    else:
        raise ValueError('Select Single maneuver, Batch JSON or Manual practice in the Run menu')
    count=int(opts['REPEAT'])
    if not isinstance(rows,list) or not 1<=count<=200 or not 1<=len(rows)*count<=200:
        raise ValueError('Choose 1 to 200 tests including repetitions')
    formats=[f for f in ('ld','mat','mf4') if opts.getboolean(f)]
    if opts.getboolean('CSVS'):
        formats.extend('csv.'+s for s in model.STREAMS)
    result=[]
    for row in rows*count:
        if not isinstance(row,dict):
            raise ValueError('Expected batch objects')
        row=dict(row)
        if 'preset' in row:
            label=row.pop('preset')
            preset_car=row.pop('car',car)
            mu=row.pop('mu',1)
            row=dict(id='preset.'+label,car=preset_car,mu=mu,
                     robot={k:v for k,v in row.items() if k in model.TUNING},
                     params={k:v for k,v in row.items() if k not in model.TUNING})
        result.append(dict(car=car,minimal=opts.getboolean('SMALL'),dashboard=opts.getboolean('HUD'),
                           exports=formats,hz=int(opts['RATE'])) | row)
    if result[0]['car']!=car:
        raise ValueError('Select the first batch car in Quick Drive')
    return result


if __name__=='__main__':
    SCHEMA.write_text(schema(),encoding='utf-8')
