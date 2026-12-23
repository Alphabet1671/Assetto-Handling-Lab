"""One CM menu entry per test. Resolve its controls to the existing API events."""
import math


TITLES = dict(
    sine_steer='Sine steer', ramp_steer='Ramp steer', step_steer='Step steer',
    swept_steer='Swept steer', impulse_steer='Impulse steer', fish_hook='Fish hook',
    braking_in_turn='Braking in turn', throttle_in_turn='Throttle in turn',
    power_off_cornering='Lift-off in turn', crc_open='Constant radius / skidpad',
    cornering_steer_release='Steering release in turn', accel_open='Straight acceleration',
    brake_open='Straight braking', power_off_straight='Straight lift-off',
    braking_split_mue='Split-grip braking', maintain_straight='Maintain straight',
    iso_lane_change='ISO lane change', drift='Drift', embankment='Embankment',
    **{'3d_road':'3D road','vtd_adams':'VTD Adams','csv':'CSV replay'})
IDS={name:name.upper()+'_ID' for name in TITLES}
TURNS=('braking_in_turn','throttle_in_turn','power_off_cornering','crc_open','cornering_steer_release')

# The first choice is the default. The same routing table generates CM visibility
# and selects a backend variant, so a hidden control cannot change the active job.
ROUTES={
    'accel_open':('ACCEL_CONTROL','Acceleration control',[
        ('PEDAL','Throttle / hold gear','accel_open'),('SHIFT','Throttle / allow shifts','accel_open_shift'),
        ('TARGET','Target acceleration','accel_closed')]),
    'brake_open':('BRAKE_CONTROL','Brake control',[
        ('PEDAL','Brake pedal','brake_open'),('TARGET','Target deceleration','brake_closed')]),
    'crc_open':('SHIFT_POLICY','Transmission',[
        ('HOLD','Hold entry gear','crc_open'),('AUTO','Automatic shifts','crc_closed')]),
    'power_off_straight':('STRAIGHT_LIFT','Lift-off method',[
        ('RELEASE','Release throttle','power_off_straight'),('CLUTCH','Release with clutch','power_off_straight_clu')]),
    'power_off_cornering':('TURN_LIFT','Lift-off method',[
        ('RELEASE','Release throttle','power_off_cornering'),('CLUTCH','Release with clutch','power_off_cornering_clu'),
        ('ENGINE','Target engine deceleration','power_off_cornering_eng'),('TURNIN','Lift during turn-in','lift_off_turn_in')])}


def routes():
    for name in TITLES:
        tag,_,choices=ROUTES.get(name,(None,None,[(None,None,name)]))
        for value,_,api in choices:
            required={tag:value} if tag else {}
            if name in TURNS and api not in ('throttle_in_turn','power_off_cornering_eng'):
                yield api,name,dict(required,ENTRY_PROFILE='DIRECT')
                yield api+'_dyn',name,dict(required,ENTRY_PROFILE='PROGRESSIVE')
            else:
                yield api,name,required


VARIANTS={api:(name,conditions) for api,name,conditions in routes()}


def resolve(opts):
    for api,(name,conditions) in VARIANTS.items():
        if opts['EVENT']==IDS[name] and all(opts[tag]==value for tag,value in conditions.items()):
            return api
    raise ValueError('Select a current maneuver and control method in Handling Lab')


def events(names):
    return '('+' or '.join('EVENT:'+IDS[n] for n in names)+')'


def visible(apis):
    """Keep expressions short for settings shared by every variant of a test."""
    apis=set(apis)
    items=[]
    for name in TITLES:
        cases=[(api,req) for api,(parent,req) in VARIANTS.items() if parent==name]
        active=[req for api,req in cases if api in apis]
        if not active: continue
        event='EVENT:'+IDS[name]
        if len(active)==len(cases):
            items.append(event)
        else:
            clauses=['('+' and '.join(k+':'+v for k,v in req.items())+')' for req in active]
            items.append('('+event+' and ('+' or '.join(clauses)+'))')
    return '('+' or '.join(items)+')'


def controls(add):
    def field(tag,default,title,kind,condition,view='CONTROL'):
        add(tag,default,title,kind,'VIEW:'+view+' and PLAN:SINGLE and '+condition)
    for name,(tag,title,choices) in ROUTES.items():
        field(tag,choices[0][0],title,', '.join(v+' for '+label for v,label,_ in choices),events([name]),'PARAMS')
    turn=events(TURNS)
    field('ENTRY_PROFILE','DIRECT','Turn entry','DIRECT for Direct, PROGRESSIVE for Progressive',turn,'PARAMS')
    field('TURN_BRAKE','TARGET','Brake control','TARGET for Target deceleration, PEDAL for Brake pedal',
          events(['braking_in_turn']),'PARAMS')
    brake=events(['braking_in_turn'])
    field('BRAKE_ONSET',1,'Brake start, s','number',brake+' and ENTRY_PROFILE:DIRECT','PARAMS')
    field('BRAKE_ONSET_PROGRESSIVE',.1,'Brake start, s','number',brake+' and ENTRY_PROFILE:PROGRESSIVE','PARAMS')
    field('TURN_PEDAL',.25,'Brake pedal, 0 to 1','number',brake+' and TURN_BRAKE:PEDAL','PARAMS')
    field('TURN_RISE',.15,'Brake rise time, s','number',brake+' and TURN_BRAKE:PEDAL','PARAMS')
    field('TURN_THROTTLE','PEDAL','Throttle control','PEDAL for Throttle pedal, TARGET for Target acceleration',
          'EVENT:THROTTLE_IN_TURN_ID','PARAMS')
    field('TURN_ACCEL',1,'Target acceleration, m/s²','number',
          'EVENT:THROTTLE_IN_TURN_ID and TURN_THROTTLE:TARGET','PARAMS')
    field('RELEASE_END',5,'End time, s','number',events(['cornering_steer_release']),'PARAMS')
    field('ENGINE_ONSET',.1,'Deceleration start, s','number',
          'EVENT:POWER_OFF_CORNERING_ID and TURN_LIFT:ENGINE','PARAMS')
    field('PEDAL_SHAPE','SMOOTH','Throttle release','SMOOTH for Smooth, LINEAR for Linear',
          '(EVENT:POWER_OFF_STRAIGHT_ID or (EVENT:POWER_OFF_CORNERING_ID and (TURN_LIFT:RELEASE or TURN_LIFT:CLUTCH)))')
    field('STEP_SHAPE','SMOOTH','Step transition','SMOOTH for Smooth, LINEAR for Linear','EVENT:STEP_STEER_ID','PARAMS')
    ramp='EVENT:RAMP_STEER_ID and STEERING_INPUT:ROTATION'
    field('RAMP_END','CONTINUE','Ramp endpoint','CONTINUE for Continue to end, HOLD for Hold at limit',ramp,'PARAMS')
    field('RAMP_LIMIT_DEG',40,'Maximum change, deg','number',ramp+' and RAMP_END:HOLD','PARAMS')
    field('SINE_PERIOD','PERIOD','Sine timing','PERIOD for Cycle length, HZ for Frequency','EVENT:SINE_STEER_ID','PARAMS')
    field('SINE_HZ',.5,'Frequency, Hz','number','EVENT:SINE_STEER_ID and SINE_PERIOD:HZ','PARAMS')
    field('SWEEP_PROFILE','RATE','Frequency progression','RATE for Fixed rate, END for Reach maximum at end',
          'EVENT:SWEPT_STEER_ID')
    common='not EVENT:CSV_ID and not EVENT:BRAKING_SPLIT_MUE_ID'
    field('TRIGGER_RULE','STABLE','Trigger after stabilization',
          'STABLE for Immediately, WAIT for Additional stable time, TRAVEL for Minimum approach distance',common,'ENDING')
    field('TRIGGER_DELAY',1,'Extra stable time, s','number',common+' and TRIGGER_RULE:WAIT','ENDING')
    field('TRIGGER_DISTANCE',50,'Minimum approach distance, m','number',common+' and TRIGGER_RULE:TRAVEL','ENDING')
    field('EARLY_STOP','NONE','Additional stop condition',
          'NONE for None, DIST for Distance travelled, LOW for Speed below, HIGH for Speed above',common,'ENDING')
    field('STOP_DISTANCE',100,'Stop distance, m','number',common+' and EARLY_STOP:DIST','ENDING')
    field('STOP_SPEED_KMH',9,'Stop speed, km/h','number',common+' and (EARLY_STOP:LOW or EARLY_STOP:HIGH)','ENDING')


def configure(api,p,o):
    name=VARIANTS[api][0]
    if name not in ('csv','braking_split_mue'):
        trigger=o['TRIGGER_RULE']
        if trigger=='WAIT': p['trigger_delay']=float(o['TRIGGER_DELAY'])
        elif trigger=='TRAVEL':
            if p['initial_speed']<=0: raise ValueError('Distance trigger requires a positive entry speed')
            p['trigger_distance']=float(o['TRIGGER_DISTANCE'])
        elif trigger!='STABLE': raise ValueError('Invalid trigger')
        stop=o['EARLY_STOP']
        if stop=='DIST': p['stop_distance']=float(o['STOP_DISTANCE'])
        elif stop in ('LOW','HIGH'):
            p['stop_below' if stop=='LOW' else 'stop_above']=float(o['STOP_SPEED_KMH'])/3.6
        elif stop!='NONE': raise ValueError('Invalid stop condition')
    if name=='step_steer': p['step_shape']=o['STEP_SHAPE']
    if name=='ramp_steer' and o['RAMP_END']=='HOLD' and p['steering_input']=='ROTATION':
        p['ramp_limit']=math.radians(float(o['RAMP_LIMIT_DEG']))
    if name=='sine_steer' and o['SINE_PERIOD']=='HZ':
        hz=float(o['SINE_HZ'])
        if not math.isfinite(hz) or hz<=0: raise ValueError('Sine frequency must be positive')
        p['cycle_length']=1/hz
    if name=='swept_steer' and o['SWEEP_PROFILE']=='END':
        span=p['end_time']-p['start_time']
        if span<=0: raise ValueError('Sweep must start before the end time')
        p['frequency_rate']=(p['maximum_frequency']-p['initial_frequency'])/span
    if name=='braking_in_turn':
        p['start_time']=float(o['BRAKE_ONSET_PROGRESSIVE' if api.endswith('_dyn') else 'BRAKE_ONSET'])
        if o['TURN_BRAKE']=='PEDAL':
            p.update(final_brake=float(o['TURN_PEDAL']),step_duration=float(o['TURN_RISE']))
    if name=='throttle_in_turn' and o['TURN_THROTTLE']=='TARGET':
        p['acceleration']=float(o['TURN_ACCEL'])
    if name=='cornering_steer_release': p['end_time']=float(o['RELEASE_END'])
    if api=='power_off_cornering_eng':
        p.update(entry_profile=o['ENTRY_PROFILE'],start_time=float(o['ENGINE_ONSET']))
    elif api.startswith('power_off_'):
        p['pedal_shape']=o['PEDAL_SHAPE']
