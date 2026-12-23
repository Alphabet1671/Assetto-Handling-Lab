"""Exercise the panel with synthetic content only. No simulator or network service required."""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from threading import Event
import json
import time

import studio
import studio_model as model

CAR = 'lotus_elise_sc'
CARS = {CAR:'Lotus Elise SC'}
TEST = dict(id='sine_steer', car=CAR)
KEY = '20260101_000000_123456_sine_steer'

class ModelTests(TestCase):
    def test_catalog_and_cm_menu(self):
        self.assertEqual(set(model.PARAMETERS)-set(model.UNAVAILABLE),
                         {k for k in model.CATALOG if k!='csv' and not k.startswith('preset.')})
        self.assertEqual(len(model.CATALOG),46)
        for name in model.CATALOG:
            with self.subTest(name=name):
                item,sim,cfg = model.prepare([dict(id=name,car=CAR)],CARS)[0]
                second = model.prepare(json.loads(json.dumps([item])),CARS)[0]
                self.assertEqual(cfg.mode,second[2].mode)
                self.assertEqual(sim.mu,None if name=='braking_split_mue' else 1)
                self.assertTrue(cfg.duration_s>0)
        self.assertEqual(len(model.preview(model.prepare([TEST],CARS)[0][2])),241)

    def test_import_matrix_csv_and_custom_path(self):
        matrix = json.loads((studio.ROOT/'handling_matrix.json').read_text())
        self.assertEqual(len(model.prepare(matrix,CARS)),9)
        jobs = [dict(id='csv',car=CAR,params={'csv':'time_s,gas\n0,0\n1,.2'}),
                dict(id='iso_lane_change',car=CAR,params={'path_file':'0,0\n200,2'})]
        first,second = model.prepare(jobs,CARS)
        self.assertEqual(first[2].curves['gas'][-1],(1,.2))
        self.assertEqual(second[2].curves['path'][-1],(200,2))
        with self.assertRaisesRegex(ValueError,'Test 2'):
            model.prepare([TEST,dict(id='csv',car=CAR,params={'csv':str(studio.ROOT/'example_inputs.csv')})],CARS)

    def test_reject_invalid(self):
        for patch in [dict(car='../'),dict(robot={'mode':'test'}),dict(robot={'lock_deg':50}),
                      dict(hz=0),dict(exports=['../']),dict(id='smart_driver'),
                      dict(params={'initial_speed':None}),dict(mu=0),dict(params={'path_file':'../'})]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                model.prepare([TEST|patch],CARS)

    def test_native_page(self):
        page = (studio.ROOT/'native/HandlingLab.xaml').read_text()
        for control in ('SetupTab','BatchTab','HistoryTab','RunBatch','Export'):
            self.assertIn('x:Name="'+control+'"',page)
        self.assertNotIn('WebBrowser',page)
        self.assertNotIn('WebView',page)

class StudioTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patch = mock.patch.object(studio,'RUNS',self.root)
        patch.start()
        self.addCleanup(patch.stop)
        self.src = self.root/(KEY+'.acbin')
        self.src.write_bytes(b'test')

    def test_artifacts(self):
        self.src.with_suffix('.private').touch()
        self.assertEqual(studio.artifacts(self.src),[self.src.name])
        with self.assertRaises(ValueError):
            studio.recording('../'+KEY)
        self.assertEqual(studio.history()[0]['key'],KEY)
        def fake(src,fmt,hz):
            path = src.with_suffix('.ld')
            path.write_bytes(b'export')
            path.with_suffix('.ld.json').write_text(json.dumps(dict(hz=hz)))
            return path
        with mock.patch.object(studio.logtools,'export',side_effect=fake) as export:
            for rate in (100,100,200):
                dest = studio.convert(self.src,'ld',rate)
            self.assertEqual(dest.name,KEY+'.200Hz.ld')
            self.assertEqual(export.call_count,2)
            self.assertEqual(len(studio.artifacts(self.src)),5)

    def test_exclusive_worker_and_cancel(self):
        runner = studio.Runner()
        started,go = Event(),Event()
        def run(cfg,controller,observer):
            started.set()
            go.wait(3)
            observer(None,None)
        with mock.patch.object(model.Simulation,'run',side_effect=run) as launch:
            jobs = model.prepare([TEST,TEST],CARS)
            runner.start(jobs)
            self.assertTrue(started.wait(3))
            with self.assertRaises(ValueError):
                runner.start(jobs)
            runner.stop()
            go.set()
            for _ in range(100):
                if not runner.state['active']: break
                time.sleep(.01)
            self.assertEqual(runner.state['phase'],'Stopped')
            self.assertEqual(launch.call_count,1)

    def test_ordered_batch_with_conversions(self):
        runner = studio.Runner()
        jobs = model.prepare([TEST|dict(exports=['mat']),dict(preset='skidpad',car=CAR)],CARS)
        events = []
        def run(cfg,controller,observer):
            events.append((cfg.mode,controller.__name__))
            return self.root/(cfg.mode+'.json'),dict(outcome='complete')
        def convert(src,fmt,hz):
            events.append((src.name,fmt,hz))
        with mock.patch.object(model.Simulation,'run',side_effect=run),mock.patch.object(studio,'convert',side_effect=convert):
            runner.work(jobs,None,100)
        self.assertEqual(events,[('sine_steer','Driver'),('sine_steer.acbin','mat',100),('skidpad','Robot')])
        index = json.loads(next(self.root.glob('batch_*.json')).read_text())
        self.assertEqual(index['runs'],['sine_steer','skidpad'])
        self.assertEqual((index['phase'],index['completed']),('Complete',2))

    def test_pipe(self):
        messages = [
            dict(seq=1,op='bootstrap'),dict(seq=2,op='check',body={'jobs':[TEST]}),
            dict(seq=3,op='run',body={'jobs':[TEST,{}]}),dict(seq=4,op='history'),
            dict(seq=5,op='state'),dict(seq=6,op='unknown')]
        out = StringIO()
        with mock.patch.object(model,'cars',return_value=CARS),mock.patch.object(model.Simulation,'run') as run:
            studio.serve(StringIO(''.join(json.dumps(row)+'\n' for row in messages)),out)
            run.assert_not_called()
        results = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r['seq'] for r in results],list(range(1,7)))
        self.assertEqual(len(results[0]['value']['catalog']),46)
        self.assertEqual(results[1]['value']['jobs'][0]['id'],'sine_steer')
        self.assertIn('Test 2',results[2]['error'])
        self.assertEqual(results[3]['value'][0]['key'],KEY)
        self.assertFalse(results[4]['value']['active'])
        self.assertIn('error',results[5])
        self.assertIsNone(studio.session.native_practice)
