"""Wire layout, independent clocks, data retention, and no-vJoy launch checks."""
from types import SimpleNamespace
from pathlib import Path
from unittest import TestCase, mock
from tempfile import TemporaryDirectory
import json,struct,zipfile
import bridges,channels,controls,experiments,session,staging
from recorder import Recorder,read_frames,export_csv
from robot import Demand

class CSPTests(TestCase):
    def test_wire(self):
        self.assertEqual({k:l.size for k,l in channels.LAYOUTS.items()},
                         dict(physics=580,graphics=296,static=684,car=672,public=104,input=72))
        page=bytearray(672)
        for pos,value in [(16,-.25),(36,60),(88,123),(116,.4),(148,3.5),(268,1.2)]:
            struct.pack_into('<f',page,pos,value)
        struct.pack_into('<I',page,668,15)
        car=channels.CAR.decode(page)
        self.assertEqual(car['steer'],-.25)
        self.assertEqual(car['speedKmh'],60)
        self.assertAlmostEqual(car['FL.position.x'],3.5)
        self.assertAlmostEqual(car['FR.position.x'],1.2,places=5)
        self.assertEqual(car['wheelsValidSurface'],15)
        self.assertAlmostEqual(car['localAngularVelocity.y'],.4,places=5)

    def test_controls(self):
        ctl=controls.Controls(507)
        ctl.mm=bytearray(72)
        ctl.send(Demand(20,.3))
        self.assertAlmostEqual(struct.unpack_from('<f',ctl.mm,12)[0],-20/507)
        self.assertEqual(ctl.mm[41:44],bytes([1,1,1]))
        self.assertEqual(ctl.mm[68],1)
        for demand in (Demand(508),Demand(0,.1,.1),Demand(float('nan'))):
            with self.assertRaises(ValueError): ctl.send(demand)

    def test_extra_channels(self):
        lua,source=bridges.lua_exporter()
        py,script=bridges.python_exporter()
        compile(script,'app','exec')
        self.assertEqual(len([k for k in py.fields if k.endswith('.count')]),87)
        for corner in channels.WHEELS:
            for channel in ('fx','fy','mz','toeIn','surfaceGrip'):
                self.assertIn(corner+'.'+channel,lua.fields)
            self.assertIn('physics.'+corner+'.brakeTorque',lua.fields)
        self.assertIn('float v[%d]'%(len(lua.fields)-1),source)
        self.assertIn('TyreContactPoint.RR.2',py.fields)
        self.assertEqual(lua.fields[-1],'sampleComplete')

    def test_recorder(self):
        with TemporaryDirectory() as td:
            path=Path(td)/'test.acbin'
            rec=Recorder(SimpleNamespace(layouts={'car':channels.CAR,'lua':channels.Layout('packet:i speed')}))
            for n in (10,10,11,13):
                rec.append('car',rec.start+n,struct.pack('<I',n)+bytes(668))
            rec.append('lua',rec.start+8,struct.pack('<if',2,56.5))
            rec.append('lua',rec.start+9,struct.pack('<if',4,22.0))
            stats=rec.save(path)
            self.assertEqual(stats['car']['missed'],1)
            self.assertEqual(stats['lua']['missed'],0)
            self.assertEqual([t for t,v in read_frames(path,'car')],[10,11,13])
            self.assertEqual(next(read_frames(path,'lua'))[1]['speed'],56.5)
            self.assertIn('8,2,56.5',export_csv(path,'lua').read_text())
            with zipfile.ZipFile(path) as fp: self.assertIsNone(fp.testzip())

    def test_direct_no_device(self):
        profile=session.profile(900,'lotus_elise_sc',None)
        self.assertEqual(profile['controls.ini'],(session.CFG/'controls.ini').read_bytes())
        self.assertIn(b'TRACK=flat_test_ground',profile['race.ini'])
        self.assertIn(b'ACTIVE=0',profile['race.ini'])

    def test_journal(self):
        with TemporaryDirectory() as td:
            a,b=Path(td)/'a',Path(td)/'b'
            a.write_bytes(b'original')
            with mock.patch.multiple(staging,ALLOWED=(a,b),JOURNAL=Path(td)/'journal',
                                     PY=Path(td)/'py',LUA=Path(td)/'lua'):
                staging.materialize({a:b'new',b:b'created'})
                self.assertEqual(a.read_bytes(),b'new')
                staging.recover()
                self.assertEqual(a.read_bytes(),b'original')
                self.assertFalse(b.exists())

    def test_matrix(self):
        jobs=experiments.plan(json.loads((session.ROOT/'handling_matrix.json').read_text()))
        self.assertEqual(len(jobs),9)
        self.assertEqual(jobs[1][0].mu,.75)
        for entry in ({'preset':'bad'},{'preset':'ramp','mu':0},{'preset':'step','speed_kmh':-1}):
            with self.assertRaises(ValueError): experiments.plan([entry])

    def test_compact_render_keeps_ground_textures(self):
        from configparser import ConfigParser
        def parse(data):
            cfg=ConfigParser(interpolation=None)
            cfg.read_string(data.decode('utf8'))
            return cfg
        with mock.patch.object(staging,'materialize') as stage_files:
            staging.stage(minimal=True)
            changes=stage_files.call_args.args[0]
            video=parse(changes[session.CFG/'video.ini'])['VIDEO']
            self.assertEqual(video['FULLSCREEN'],'0')
            self.assertEqual((int(video['WIDTH']),int(video['HEIGHT'])),(960,540))
            self.assertEqual(parse(changes[session.CFG/'video.ini'])['POST_PROCESS']['ENABLED'],'1')
            self.assertEqual(parse(changes[staging.AI])['CUSTOM_AI']['DISABLE_TEXTURES'],'0')
            staging.stage(minimal=False)
            visual=stage_files.call_args.args[0]
            self.assertNotIn(session.CFG/'video.ini',visual)
            self.assertEqual(parse(visual[staging.AI])['CUSTOM_AI']['DISABLE_TEXTURES'],'0')

    def test_cm_video_normalization(self):
        old=b'[VIDEO]\nFPS_CAP_MS=0\nANISOTROPIC=8\nWIDTH=2560\n'
        requested=b'[VIDEO]\nFPS_CAP_MS=8.333333\nANISOTROPIC=1\nWIDTH=1280\n'
        normalized=b'[VIDEO]\nFPS_CAP_MS=8.33333333333333\nANISOTROPIC=8\nWIDTH=1280\n'
        self.assertTrue(staging.video_normalization(requested,normalized,old))
        self.assertFalse(staging.video_normalization(requested,normalized.replace(b'1280',b'1600'),old))

    def test_wait_for_graphics_before_controls(self):
        from telemetry import Telemetry
        class FakeLive:
            data={'static':b'', 'graphics':b'', 'python':b'', 'lua':b''}
            pages={'static':mock.Mock()}
            tick=0
            def check(self,process): pass
            def attach(self): self.tick+=1
            def __getitem__(self,name):
                return dict(status=2,track='flat_test_ground',sampleComplete=1,
                            packet=max(1,self.tick-5),
                            **{'sim.isInMainMenu':self.tick==1,'sim.isPaused':False})
        live=FakeLive()
        with mock.patch('telemetry.time.sleep'),mock.patch('telemetry.time.monotonic',side_effect=lambda:live.tick*.2):
            Telemetry.wait(live,None,timeout=3)
        self.assertEqual(live.tick,7)
