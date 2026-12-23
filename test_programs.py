"""Controller and archive regressions. No GUI or simulator launches."""
from unittest import TestCase
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json, math, struct, zipfile
from programs import event, csv_program, Driver, PARAMETERS, UNAVAILABLE, steering, sample
from robot import State
from recorder import Recorder, raw_frames, read_frames
from channels import Layout

ROOT=Path(__file__).parent

class Programs(TestCase):
    def setUp(self):
        td=TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.file=Path(td.name)/'input.csv'

    def test_catalog(self):
        self.assertEqual(len(PARAMETERS),38)
        for name in UNAVAILABLE:
            with self.assertRaises(NotImplementedError): event(name)
        self.file.write_text('0,0\n100,1\n200,0\n')
        zero=[(0.,0.),(5.,0.)]
        for name in PARAMETERS.keys()-UNAVAILABLE.keys():
            with self.subTest(name=name):
                opts={'braking_split_mue':dict(split_mu=(.55,1.)),
                      '3d_road':{'3d_road_file':str(self.file)},
                      'embankment':dict(steering_function=zero,rollangle=.75),
                      'vtd_adams':dict(steering_function=zero,throttle_function=zero,
                                       braking_function=zero,gear_function=[(0.,2.),(5.,2.)])}.get(name,{})
                if name.startswith('cornering_steer_release'):
                    opts=dict(robot=dict(column_inertia=.08,column_damping=1.5))
                # Synthetic plant has no simulator or CSP car configuration.
                opts.setdefault('robot',{}).update(wheelbase_m=2.45,steering_ratio=15)
                c=event(name,**opts)
                d=Driver(c)
                car={'look.x':0.,'look.z':-1.,'position.x':0.,'position.z':0.,'gear':3}
                lua={w+'.surfaceGrip':g for w,g in zip(('FL','FR','RL','RR'),(.55,1.,.55,1.))}
                lua['car.steerTorque']=0.
                v=d.goal
                yaw=v/c.params['turn_radius'] if 'turn_radius' in c.params else 0.
                state=State(v,yaw,yaw*v/9.81)
                for i in range(3000):
                    a=d.update_live(state,.015,{'car':car,'lua':lua,'physics':{'roll':0.}})
                    if d.reason: break
                    self.assertTrue(0<=a.gas<=1 and 0<=a.brake<=1 and not a.gas*a.brake)
                self.assertEqual(d.reason,'complete')
                self.assertTrue(d.running)

    def test_csv_checks(self):
        for data in ['time_s,gas\n1,0\n2,1','time_s,gas\n0,0\n0,1',
                     'time_s,gas,brake\n0,1,0\n1,0,1','time_s,gas\n0,0\n1,nan',
                     'time_s,gas,speed_kmh\n0,0,0\n1,0,30','time_s,gear\n0,1\n1,-1',
                     'time_s,steer_deg,yaw_rad_s\n0,0,0\n1,1,0','time_s,clutch\n0,1\n1,2',
                     'time_s,steer_degg\n0,1\n1,2']:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.file.write_text(data)
                csv_program(self.file)

    def test_playback(self):
        self.file.write_text('time_s,steer_deg,gas,clutch,handbrake,gear\n0,0,0,0,0,1\n0.1,10,.3,1,.1,2')
        car={'look.x':0.,'look.z':-1.,'position.x':0.,'position.z':0.,'gear':2}
        for interp,expected in [('linear',5.),('hold',0.)]:
            d=Driver(csv_program(self.file,interpolation=interp))
            def tick(): return d.update_live(State(0,0,0),.05,{'car':car})
            self.assertEqual(tick().t,0)
            mid=tick()
            self.assertAlmostEqual(mid.steer,expected)
            self.assertAlmostEqual(mid.controls['clutch'],expected/10)
            end=tick()
            self.assertEqual(end.steer,10)
            self.assertEqual(end.controls['shift'],1)
            self.assertEqual(tick().phase,'complete')

    def test_signals(self):
        for k,opts,t,result in [('step_steer',dict(final_steer=.6,duration=.4),1.2,.3),
            ('ramp_steer',dict(initial_steer=-.2,ramp=.1),2.,-.1),
            ('sine_steer',dict(amplitude=.6,cycle_length=4.),2.,.6),
            ('impulse_steer',dict(maximum_steer=.4,duration=1.),1.5,.4),
            ('fish_hook',{},2.,-.6),('swept_steer',dict(initial_frequency=1.,frequency_rate=1.,
             maximum_frequency=2.,maximum_steer=.3),2.125,-.3)]:
            self.assertAlmostEqual(steering(k,event(k,**opts).params,t),result)
        self.assertAlmostEqual(sample([(0,1),(1,2)],.5),1.5)

    def test_radius_waveforms_and_vehicle_lock(self):
        for mode,t in [('sine_steer',1.5),('step_steer',1.25),('impulse_steer',1.125),
                       ('swept_steer',2.),('ramp_steer',5.),('drift',5.),('brake_open',0.)]:
            with self.subTest(mode=mode):
                extra={'frequency_rate':0.} if mode=='swept_steer' else {}
                cfg=event(mode,steering_input='CORNERING_RADIUS',cornering_radius_m=-75.,**extra)
                with self.assertRaisesRegex(ValueError,'geometry'):
                    Driver(cfg)
                for wb,ratio in [(2.3,18.5),(2.7,14.)]:
                    d=Driver(replace(cfg,wheelbase_m=wb,steering_ratio=ratio))
                    self.assertAlmostEqual(steering(mode,d.p,t),-ratio*math.atan(wb/75))
                self.assertIsNone(cfg.wheelbase_m)
                with self.assertRaisesRegex(ValueError,'lock'):
                    Driver(replace(cfg,wheelbase_m=2.7,steering_ratio=18.,lock_deg=40.))
        for radius in [0.,None,math.inf,math.nan]:
            with self.assertRaises(ValueError):
                event('sine_steer',steering_input='CORNERING_RADIUS',cornering_radius_m=radius)
        with self.assertRaisesRegex(ValueError,'OPEN'):
            event('brake_open',steering_method='MACHINE',steering_input='CORNERING_RADIUS',cornering_radius_m=55.)
        with self.assertRaisesRegex(ValueError,'end_time'):
            event('ramp_steer',start_time=5.,steering_input='CORNERING_RADIUS',cornering_radius_m=55.)

    def test_radius_is_open_loop_and_signed(self):
        car={'look.x':0.,'look.z':-1.,'position.x':0.,'position.z':0.,'gear':2}
        for r in (80.,-80.):
            d=Driver(event('sine_steer',steering_input='CORNERING_RADIUS',cornering_radius_m=r,
                           initial_speed=0.,initial_steer=1.,amplitude=3.,start_time=0.,cycle_length=.4,
                           robot=dict(wheelbase_m=2.4,steering_ratio=15.)))
            def tick(yaw): return d.update_live(State(4,yaw,0),.1,{'car':car}).steer
            expected=math.degrees(15*math.atan(2.4/r))
            self.assertAlmostEqual(tick(0.),0.)
            self.assertAlmostEqual(tick(-.3),expected)
            self.assertAlmostEqual(tick(.3),0.)
            self.assertAlmostEqual(tick(.3),-expected)

    def test_invalid_options(self):
        for key,v in [('amplitude',math.inf),('step_size',.001),('cycle_length',0),('steering_input','TORQUE'),
                       ('bad_name',1),('initial_speed',100),('gear',-1)]:
            with self.assertRaises(ValueError): event('sine_steer',**{key:v})
        with self.assertRaises(ValueError): event('cornering_steer_release')
        with self.assertRaises(ValueError): event('braking_in_turn',initial_speed=10.,turn_radius=30.,lat_acc=9.)
        with self.assertRaises(ValueError): event('braking_split_mue')
        with self.assertRaises(ValueError): event('crc_closed',robot={'speed_pid':[-1,1,1]})

    def test_byte_planes(self):
        layout=Layout('packet:i speed _:2x name:6s')
        rec=Recorder(SimpleNamespace(layouts={'car':layout}))
        for i in range(13):
            rec.append('car',rec.start+i*33000,struct.pack('<II2s6s',i,0x7fc00011,b'ab',b'Z\0'))
        rec.save(self.file)
        with zipfile.ZipFile(self.file) as z:
            spec=json.loads(z.read('schema.json'))['streams']['car']
            self.assertEqual(raw_frames(z,'car',spec),rec.frames['car'])
        data=list(read_frames(self.file,'car'))
        self.assertEqual(data[-1][0],396000)
        self.assertEqual(data[0][1]['name'],'Z')
        self.assertTrue(math.isnan(data[0][1]['speed']))
