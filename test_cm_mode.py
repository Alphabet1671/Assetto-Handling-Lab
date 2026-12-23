import json
import math
from collections import Counter
from configparser import ConfigParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import cm_config as c
import cm_hook
import cm_worker
import studio_model as model
from programs import Driver, STEERING_SELECTOR, steering
from robot import State
from simulation import vehicle_config
from dataclasses import replace

CAR='lotus_elise_sc'


class QuickDrive(TestCase):
    def defaults(self):
        return c.options(c.ROOT/'build/no-settings-fixture.ini')

    def configured(self,name,**changes):
        opts=self.defaults()
        opts.update(EVENT=c.IDS[name],**changes)
        cfg=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2]
        return replace(cfg,wheelbase_m=2.3,steering_ratio=18.5)

    def test_waveform_options(self):
        def angle(name,t,**settings):
            driver=Driver(self.configured(name,**settings))
            return math.degrees(steering(driver.name,driver.p,t))
        for shape,expected in [('LINEAR',10.),('SMOOTH',6.25)]:
            self.assertAlmostEqual(angle('step_steer',.25,STEP_SHAPE=shape,START_TIME='0',DURATION='1',
                                         FINAL_STEER_DEGREES='40'),expected)
        for mode,expected in [('CONTINUE',-60.),('HOLD',-40.)]:
            self.assertAlmostEqual(angle('ramp_steer',3,RAMP_END=mode,START_TIME='0',RAMP_DEG_S='-20',
                                         RAMP_LIMIT_DEG='40'),expected)
        self.assertAlmostEqual(angle('sine_steer',.25,SINE_PERIOD='HZ',SINE_HZ='1',START_TIME='0',
                                     CYCLE_LENGTH='stale',AMPLITUDE_DEGREES='30'),30.)
        sweep=self.configured('swept_steer',SWEEP_PROFILE='END',FREQUENCY_RATE='stale')
        self.assertAlmostEqual(sweep.params['frequency_rate'],(2-.25)/4)
        with self.assertRaises(ValueError):
            self.configured('sine_steer',SINE_PERIOD='HZ',SINE_HZ='0')

    def test_entry_and_pedal_options(self):
        for profile,onset in [('DIRECT',1.),('PROGRESSIVE',.1)]:
            for name,key,tag in [('braking_in_turn','final_brake','TURN_BRAKE'),
                                 ('throttle_in_turn','final_throttle','TURN_THROTTLE')]:
                cfg=self.configured(name,ENTRY_PROFILE=profile,**{tag:'PEDAL'})
                self.assertEqual('entry_distance' in cfg.params,profile=='PROGRESSIVE')
                if name=='braking_in_turn': self.assertEqual(cfg.params['start_time'],onset)
                self.assertIn(key,cfg.params)
                d=Driver(cfg)
                d.running=True
                d.entry_angle=24.
                d.t=cfg.params['start_time']+cfg.params['step_duration']
                out=d.update_live(State(10,0,0),.01,{'car':{'gear':3}})
                self.assertEqual(out.steer,24.)
                self.assertAlmostEqual(out.gas-out.brake,-.25 if name=='braking_in_turn' else .4)
                self.assertIsNone(out.target)
                feedback=Driver(self.configured(name,ENTRY_PROFILE=profile,**{tag:'TARGET'}))
                feedback.running=True
                feedback.t=feedback.p['start_time']+.5
                cmd=feedback.update_live(State(10,0,0),.01,{'car':{'gear':3}})
                self.assertEqual(cmd.target>feedback.goal,name=='throttle_in_turn')
        for val in ('0','1.1'):
            with self.assertRaises(ValueError):
                self.configured('braking_in_turn',TURN_BRAKE='PEDAL',TURN_PEDAL=val,TURN_RISE='-.1' if val=='0' else '.1')

    def test_trigger_and_stop_rules(self):
        car={'position.x':0.,'position.z':0.,'look.x':0.,'look.z':-1.,'gear':3}
        for rule in ('WAIT','TRAVEL'):
            d=Driver(self.configured('sine_steer',TRIGGER_RULE=rule,TRIGGER_DELAY='.5',
                                     TRIGGER_DISTANCE='13',EARLY_STOP='DIST',STOP_DISTANCE='1'))
            def tick(): return d.update_live(State(11,0,0),.05,{'car':car})
            for _ in range(20): self.assertEqual(tick().phase,'entry')
            for _ in range(10):
                if tick().phase=='test': break
            self.assertTrue(d.running)
            self.assertEqual(tick().phase,'test')
            self.assertEqual(tick().phase,'complete')
            self.assertEqual(d.end_condition,'stop_distance')
        for stop,speed,reason in [('LOW',9.,'stop_below'),('HIGH',12.,'stop_above')]:
            d=Driver(self.configured('sine_steer',EARLY_STOP=stop,STOP_SPEED_KMH='36'))
            d.running=True
            self.assertEqual(d.update_live(State(speed,0,0),.01,{'car':car}).phase,'complete')
            self.assertEqual(d.end_condition,reason)

    def test_vehicle_parameters_are_bound_per_run(self):
        for name in ['braking_in_turn','preset.brake_turn','csv']:
            cfg=model.prepare([dict(id=name,car=CAR)],{CAR:CAR})[0][2]
            self.assertIsNone(cfg.wheelbase_m)
            self.assertIsNone(cfg.steering_ratio)
            for wb,ratio in [(2.3,-18.5),(2.62,14.2)]:
                lua={'vehicle.wheelbase_m':wb,'vehicle.steering_ratio':ratio}
                actual,src=vehicle_config(cfg,lua,CAR)
                self.assertEqual((actual.wheelbase_m,actual.steering_ratio),(wb,abs(ratio)))
                self.assertIn('WHEELBASE',src['wheelbase_m'])
                self.assertIsNone(cfg.wheelbase_m)
            for bad in (0,float('nan'),float('inf'),None):
                lua['vehicle.steering_ratio']=bad
                with self.assertRaisesRegex(ValueError,'STEER_RATIO'):
                    vehicle_config(cfg,lua,CAR)
                with self.assertRaisesRegex(ValueError,'STEER_RATIO'):
                    vehicle_config(replace(cfg,steering_ratio=12),lua,CAR)
            with self.assertRaisesRegex(ValueError,'WHEELBASE'):
                vehicle_config(cfg,{'vehicle.wheelbase_m':-2.3},CAR)

    def test_no_geometry_fields_or_cached_overrides(self):
        opts=self.defaults()
        self.assertNotIn('WHEELBASE_M',opts)
        self.assertNotIn('STEERING_RATIO',opts)
        self.assertFalse(any(key in ('wheelbase_m','steering_ratio') for _,_,key,_,_ in c.fields()))
        opts.update(WHEELBASE_M='2.7',STEERING_RATIO='14.6')
        cfg=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2]
        self.assertEqual((cfg.wheelbase_m,cfg.steering_ratio),(None,None))
        stale=replace(cfg,wheelbase_m=2.7,steering_ratio=14.6)
        live,_=vehicle_config(stale,{'vehicle.wheelbase_m':2.3,'vehicle.steering_ratio':-18.5},CAR)
        self.assertEqual((live.wheelbase_m,live.steering_ratio),(2.3,18.5))

    def test_saved_batch_geometry_is_ignored(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'old.json'
            old=dict(wheelbase_m=3,steering_ratio=17)
            path.write_text(json.dumps([dict(preset='brake_turn',**old),
                                        dict(id='braking_in_turn',robot=old)]))
            opts=self.defaults()
            opts.update(PLAN='FILE',BATCH=str(path))
            for _,_,cfg in model.prepare(c.jobs(opts,CAR),{CAR:CAR}):
                self.assertEqual((cfg.wheelbase_m,cfg.steering_ratio),(None,None))

    def test_mode_schema_and_all_defaults(self):
        self.assertEqual(c.schema(),c.SCHEMA.read_text(encoding='utf-8'))
        self.assertEqual(set(c.menu.VARIANTS),{k for k in model.CATALOG if not k.startswith('preset.')})
        self.assertEqual(len(set(c.IDS.values())),22)
        self.assertFalse(any(k.endswith('_dyn') or k.startswith('preset.') for k in c.IDS))
        self.assertNotIn('Quick ',c.schema())
        self.assertNotIn('_DYN_ID',c.schema())
        self.assertNotIn('[',c.schema().split('\n',1)[1])
        opts=self.defaults()
        for name,(parent,conditions) in c.menu.VARIANTS.items():
            with self.subTest(name=name):
                opts=self.defaults()
                opts.update(conditions)
                event=c.IDS[parent]
                opts['EVENT']=event
                opts['CSV']=str(c.ROOT/'example_inputs.csv')
                rows=c.jobs(opts,CAR)
                self.assertEqual(rows[0]['id'],name)
                cfg=model.prepare(rows,{CAR:CAR})[0][2]
                expected=model.prepare([dict(id=name,car=CAR)],{CAR:CAR})[0][2]
                self.assertEqual(cfg.mode,expected.mode)
                self.assertEqual(cfg.duration_s,expected.duration_s)
                for key in c.ANGLES | c.SPEEDS | c.EXIT_SPEED.keys():
                    self.assertEqual(getattr(cfg,'params',{}).get(key),getattr(expected,'params',{}).get(key))
                self.assertEqual(getattr(cfg,'curves',{}),getattr(expected,'curves',{}))
                # Count the rotation layout. Its angle and the radius are mutually exclusive.
                panels=Counter(c.panel(s,k) for _,s,k,_,names in c.fields()
                               if name in names and k!='cornering_radius_m')
                if name in STEERING_SELECTOR and name not in c.ANGLE_TARGETS:
                    panels['PARAMS']+=1  # Constant radius has no corresponding angle field.
                # Two columns, with Run, Show, Maneuver and five export controls.
                self.assertLessEqual(3+panels.pop('PARAMS',0)+5,20)
                self.assertLessEqual(max(panels.values(),default=0),9)
                self.assertFalse(any(other!=event and other.startswith(event) for other in c.IDS.values()))

    def test_combined_menu(self):
        lines={line.split('=',1)[0]:line for line in c.schema().splitlines() if '=' in line}
        self.assertTrue(lines['VIEW'].startswith('VIEW=PARAMS ; Show; PARAMS for Maneuver and exports,'))
        self.assertNotIn('PAGE',lines)
        for label in ('SETUP for','EXPORT for'):
            self.assertNotIn(label,lines['VIEW'])
        for tag in ('ENTRY_PROFILE','INITIAL_SPEED_KMH','GEAR','START_TIME','END_TIME','STEP_SIZE',
                    'AMPLITUDE_DEGREES','RAMP_DEG_S','CSV','TURN_RADIUS'):
            self.assertIn('visible with VIEW:PARAMS and PLAN:SINGLE',lines[tag])
        for tag in ('LD','MAT','MF4','CSVS','RATE'):
            self.assertTrue(lines[tag].endswith('visible with VIEW:PARAMS and not PLAN:MANUAL'))
        with TemporaryDirectory() as d:
            path=Path(d)/'saved.ini'
            for old in ('SETUP','PARAMS','EXPORT'):
                path.write_text(f'[SETTINGS]\nPAGE={old}\nINITIAL_SPEED=18\nAMPLITUDE=0.15\nMAT=1\n')
                opts=c.options(path)
                self.assertEqual(opts['VIEW'],'PARAMS')
                item=c.jobs(opts,CAR)[0]
                # CM retains obsolete keys in saved presets. They must never override
                # displayed defaults or silently acquire new units.
                self.assertEqual((item['params']['initial_speed'],item['params']['amplitude'],
                                  item['exports']),(11,.35,['mat']))

    def test_overrides(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'settings.ini'
            p.write_text('[SETTINGS]\nAMPLITUDE_DEGREES=17\nINITIAL_SPEED_KMH=54\nSPEED_PID=0.2,0.09,0.01\nMU=0.72\nLD=1\nRATE=50\n')
            item=c.jobs(c.options(p),CAR)[0]
            self.assertEqual(item['robot']['speed_pid'],[.2,.09,.01])
            self.assertAlmostEqual(item['params']['amplitude'],math.radians(17))
            self.assertAlmostEqual(item['params']['initial_speed'],15.)
            self.assertEqual((item['mu'],item['exports'],item['hz']),(.72,['ld'],50))
            model.prepare([item],{CAR:CAR})

    def test_amplitude_slot_and_saved_units(self):
        lines={line.split('=',1)[0]:line for line in c.schema().splitlines() if '=' in line}
        for key in ('STEERING_INPUT','CORNERING_RADIUS_M','RADIUS_TABLE','AMPLITUDE_DEGREES','MAXIMUM_STEER_DEGREES'):
            self.assertIn('visible with VIEW:PARAMS and PLAN:SINGLE',lines[key])
        for key in ('AMPLITUDE_DEGREES','MAXIMUM_STEER_DEGREES'):
            self.assertIn('Amplitude - steering wheel angle, deg',lines[key])
            self.assertIn('STEERING_INPUT:ROTATION',lines[key])
        self.assertIn('Amplitude - cornering radius, m',lines['CORNERING_RADIUS_M'])
        self.assertIn('STEERING_INPUT:CORNERING_RADIUS',lines['CORNERING_RADIUS_M'])
        opts=self.defaults()
        opts.update(AMPLITUDE_DEGREES='21',CORNERING_RADIUS_M='-85')
        for mode in ('ROTATION','CORNERING_RADIUS','ROTATION'):
            opts['STEERING_INPUT']=mode
            params=c.jobs(opts,CAR)[0]['params']
            if mode=='ROTATION':
                self.assertAlmostEqual(params['amplitude'],math.radians(21))
                self.assertNotIn('cornering_radius_m',params)
            else:
                self.assertEqual(params['cornering_radius_m'],-85.)
                self.assertNotIn('amplitude',params)

    def test_radius_menu_to_loaded_car(self):
        self.assertIn('ROTATION for Rotation, CORNERING_RADIUS for Cornering radius',c.schema())
        for name,selector in STEERING_SELECTOR.items():
            with self.subTest(name=name):
                opts=self.defaults()
                parent,conditions=c.menu.VARIANTS[name]
                opts.update(conditions)
                opts.update(EVENT=c.IDS[parent],STEERING_INPUT='CORNERING_RADIUS',
                            CORNERING_RADIUS_M='-60',RADIUS_TABLE='0,0 | 1,-60 | 2,60',
                            AMPLITUDE_DEGREES='stale',INITIAL_STEER_DEGREES='stale',
                            STEERING_FUNCTION_DEGREES='stale')
                if name in c.OPEN_METHOD:
                    opts[c.OPEN_METHOD[name]]='OPEN'
                item,_,cfg=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0]
                self.assertEqual(cfg.params[selector],'CORNERING_RADIUS')
                self.assertEqual(model.preview(cfg),[])
                for wb,ratio in [(2.3,-18.5),(2.8,14.)]:
                    loaded,_=vehicle_config(cfg,{'vehicle.wheelbase_m':wb,'vehicle.steering_ratio':ratio},CAR)
                    driver=Driver(loaded)
                    expected=abs(ratio)*math.atan(wb/-60.)
                    if name=='embankment':
                        self.assertEqual(driver.curves['steer_deg'],[(0.,0.),(1.,math.degrees(expected)),
                                                                      (2.,-math.degrees(expected))])
                    elif name=='sine_steer':
                        self.assertAlmostEqual(steering(name,driver.p,1.5),expected)
                        self.assertAlmostEqual(max(model.preview(loaded)),math.degrees(-expected))
                    else:
                        self.assertEqual(driver.p['cornering_radius_m'],-60.)
                self.assertIsNone(cfg.wheelbase_m)

    def test_inactive_radius_is_ignored(self):
        opts=self.defaults()
        opts.update(CORNERING_RADIUS_M='bad',AMPLITUDE_DEGREES='45')
        cfg=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2]
        self.assertAlmostEqual(cfg.params['amplitude'],math.pi/4)
        self.assertNotIn('cornering_radius_m',cfg.params)
        opts.update(EVENT=c.IDS['brake_open'],STEERING_METHOD='MACHINE',STEERING_INPUT='CORNERING_RADIUS')
        cfg=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2]
        self.assertEqual(cfg.params['steering_input'],'ROTATION')
        self.assertNotIn('cornering_radius_m',cfg.params)

    def test_display_units_across_maneuvers(self):
        opts=self.defaults()
        opts.update(INITIAL_SPEED_KMH='36',FINAL_SPEED_KMH='72',MINIMUM_SPEED_KMH='18',
                    INITIAL_STEER_DEGREES='-12',FINAL_STEER_DEGREES='24',RAMP_DEG_S='-60',
                    INITIAL_STEER_2_DEGREES='30',FINAL_STEER_2_DEGREES='-75',
                    MAXIMUM_STEER_DEGREES='35',STEER_VALUE_DEGREES='-45',
                    SPEED_TOL_KMH='2',MAX_KMH='105')
        def config(name):
            parent,conditions=c.menu.VARIANTS[name]
            opts.update(conditions)
            opts['EVENT']=c.IDS[parent]
            return model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2]
        for name,key,deg in [('step_steer','initial_steer',-12),('step_steer','final_steer',24),
            ('fish_hook','initial_steer',30),('fish_hook','final_steer',-75),('drift','steer_value',-45),
            ('swept_steer','maximum_steer',35),('impulse_steer','maximum_steer',35),
            ('lift_off_turn_in','ramp',-60),('ramp_steer','ramp',-60)]:
            with self.subTest(name=name,key=key):
                cfg=config(name)
                self.assertAlmostEqual(math.degrees(cfg.params[key]),deg)
                self.assertEqual(cfg.params['initial_speed'],10.)
                self.assertEqual((cfg.max_kmh,cfg.speed_tol_kmh),(105.,2.))
        self.assertEqual(config('crc_open').params['final_speed'],20.)
        self.assertEqual(config('brake_open').params['minimum_speed'],5.)
        opts.update(CSV=str(c.ROOT/'example_inputs.csv'),INITIAL_SPEED_2_KMH='18')
        self.assertEqual(config('csv').params['initial_speed'],5.)
        quick=model.prepare([dict(car=CAR,preset='sine',amplitude_deg=26,speed_kmh=48)],{CAR:CAR})[0][2]
        self.assertEqual((quick.amplitude_deg,quick.speed_kmh),(26,48))

    def test_steering_tables_and_exit_units(self):
        opts=self.defaults()
        for name,tag in [('embankment','STEERING_FUNCTION_DEGREES'),('vtd_adams','STEERING_FUNCTION_2_DEGREES')]:
            opts['EVENT']=c.IDS[name]
            opts[tag]='0,0 | 1.5,-90 | 3,45'
            cfg=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2]
            self.assertEqual(cfg.curves['steer_deg'],[(0.,0.),(1.5,-90.),(3.,45.)])
        opts.update(EVENT=c.IDS['braking_split_mue'],ALLOWED_ERROR1_KMH='1.8',
                    END_VALUE_KMH='18',ALLOWED_ERROR3_KMH='.36',END_VALUE='12',ALLOWED_ERROR3='.2')
        for condition in ('VELOCITY','DISTANCE','TIME','LON_ACCEL'):
            opts['END_CONDITION']=condition
            p=model.prepare(c.jobs(opts,CAR),{CAR:CAR})[0][2].params
            self.assertAlmostEqual(p['allowed_error1'],.5)
            self.assertAlmostEqual(p['end_value'],5 if condition=='VELOCITY' else 12)
            self.assertAlmostEqual(p['allowed_error3'],.1 if condition=='VELOCITY' else .2)

    def test_run_choices(self):
        self.assertEqual(c.schema().splitlines()[1],
                         'PLAN=SINGLE ; Run; SINGLE for Single maneuver, FILE for Batch JSON, MANUAL for Manual practice')
        s=self.defaults()
        for retired in ('PAIR','MATRIX'):
            self.assertNotIn('PLAN:'+retired,c.schema())
            s['PLAN']=retired
            with self.assertRaisesRegex(ValueError,'Run menu'):
                c.jobs(s,CAR)

    def test_batch_and_invalid_files(self):
        s=self.defaults()
        with TemporaryDirectory() as d:
            batch=Path(d)/'tests.json'
            batch.write_text(json.dumps([dict(id='sine_steer'),dict(id='ramp_steer')]))
            s.update(PLAN='FILE',BATCH=str(batch),REPEAT='2',CSVS='1',LD='1',MAT='1',MF4='1')
            rows=c.jobs(s,CAR)
            self.assertEqual([x['id'] for x in rows],['sine_steer','ramp_steer']*2)
            self.assertEqual(set(rows[0]['exports']),set(model.OUTPUTS))
            s['REPEAT']='101'
            with self.assertRaisesRegex(ValueError,'200 tests'): c.jobs(s,CAR)
        s.update(BATCH=str(c.ROOT/'handling_matrix.json'),REPEAT='1')
        self.assertEqual(len(model.prepare(c.jobs(s,CAR),{CAR:CAR})),9)
        for invalid in ['other.json',str(c.ROOT/'example_inputs.csv'),r'\\server\share\batch.json']:
            s['BATCH']=invalid
            with self.assertRaises(ValueError): c.jobs(s,CAR)
        s['PLAN']='MANUAL'
        self.assertEqual(c.jobs(s,CAR),[])

    def test_offline_only(self):
        r=ConfigParser()
        r.read_dict(dict(RACE=dict(TRACK='flat_test_ground',MODEL=CAR,CARS='1',__CM_CUSTOM_MODE='handling-lab'),
                         SESSION_0=dict(TYPE='1'),REMOTE=dict(ACTIVE='0'),REPLAY=dict(ACTIVE='0')))
        self.assertTrue(cm_worker.eligible(r))
        for section,key,value in [('RACE','TRACK','other'),('RACE','CARS','2'),('REPLAY','ACTIVE','1'),
                                  ('REMOTE','ACTIVE','1'),('SESSION_0','TYPE','2'),('RACE','__CM_CUSTOM_MODE','')]:
            old=r[section][key]
            r[section][key]=value
            self.assertFalse(cm_worker.eligible(r))
            r[section][key]=old

    def test_preference_roundtrip_no_clobber(self):
        base=b'version: 2\nkeep\ttext\\nvalue'
        compressed=b'\x0b'+bytes([len(base)-1])+base
        for original in (base,compressed):
            result=cm_hook.change(original,True)
            self.assertEqual(cm_hook.change(result,True),result)
            self.assertEqual(cm_hook.unpack(cm_hook.change(result,False)),base)
        other=base+b'\n'+cm_hook.KEY+b'other'
        with self.assertRaises(ValueError): cm_hook.change(other,True)
        self.assertEqual(cm_hook.change(other,False),other)
        with self.assertRaises(ValueError): cm_hook.change(b'unknown',True)
