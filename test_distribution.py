"""Round-trip installer tests. No real game files are written."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,mock
import json,zipfile,io
from contextlib import redirect_stdout
import setup_harness as setup
import build_release as release
from locations import resolve

class DistributionTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)/'Two Words'
        self.base.mkdir()
        self.game=self.base/'Steam Library'
        self.track=self.game/setup.SUBDIRS['track']
        self.mode=self.game/setup.SUBDIRS['mode']
        patcher=mock.patch.multiple(setup,STATE=self.base/'state.json',LOCAL=self.base/'local.json')
        patcher.start()
        self.addCleanup(patcher.stop)
        quiet=redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__,None,None,None)

    def install(self):
        setup.install(self.game,self.base/'Docs',self.base/'Content Manager.exe',True)

    def test_fresh_repeat_remove(self):
        self.install()
        self.install()
        self.assertTrue((self.mode/'mode.lua').exists())
        self.assertTrue((self.track/'flat_test_ground.kn5').exists())
        self.assertEqual(setup.remove(self.game),0)
        self.assertFalse(self.track.exists())
        self.assertFalse(self.mode.exists())
        self.assertEqual(setup.remove(self.game),0)

    def test_foreign_folder_prevents_copy(self):
        self.mode.mkdir(parents=True)
        f=self.mode/'mode.lua'
        f.write_text('local work')
        with self.assertRaises(RuntimeError): self.install()
        self.assertEqual(f.read_text(),'local work')
        self.assertFalse(self.track.exists())

    def test_only_upgrade_unchanged_owned_mode(self):
        self.install()
        state=json.loads(setup.STATE.read_text())
        target=self.mode/'manifest.ini'
        target.write_text('[ABOUT]\nVERSION=old\n')
        state['owned']['mode']['manifest.ini']=setup.digest(target)
        (self.mode/'settings.ini').unlink()
        del state['owned']['mode']['settings.ini']
        setup.STATE.write_text(json.dumps(state))
        self.install()
        self.assertTrue(setup.matches(self.mode,'mode',setup.SOURCES['mode']))
        target.write_text('user edit')
        with self.assertRaises(RuntimeError):
            self.install()
        self.assertEqual(target.read_text(),'user edit')

    def test_preserve_preexisting_track_and_edits(self):
        import shutil
        shutil.copytree(setup.ASSETS,self.track)
        surface=self.track/'data/surfaces.ini'
        surface.write_bytes(surface.read_bytes().replace(b'1.000000',b'0.750000'))
        self.install()
        self.assertEqual(list(json.loads(setup.STATE.read_text())['owned']),['mode'])
        path=self.mode/'mode.lua'
        path.write_text('edited')
        self.assertEqual(setup.remove(self.game),1)
        self.assertEqual(path.read_text(),'edited')
        self.assertIn(b'0.750000',surface.read_bytes())

    def test_archives(self):
        objects=release.contents(release.assets(setup.ASSETS))
        self.assertEqual(set(objects),{'track','windows','mode'})
        for name,items in objects.items():
            dest=self.base/(name+'.zip')
            release.write_zip(dest,items)
            with zipfile.ZipFile(dest) as z:
                for member in z.namelist():
                    self.assertFalse(set(Path(member).parts)&{'runs','session-history','session-backup','.mdf-env','..'})
                    self.assertNotIn(Path(member).suffix.lower(),{'.exe','.dll','.acbin','.mf4','.mat','.ld','.local'})
                    if member.endswith('.csv'):
                        self.assertEqual(member,release.PREFIX+'/example_inputs.csv')
                        self.assertTrue(z.read(member).startswith(b'time_s,steer_deg,gas,brake'))
                    self.assertNotIn('local.json',member)
        for contents in objects.values():
            for name in ('LICENSE','NOTICE.md'):
                copies=[data for path,data in contents.items() if Path(path).name==name]
                self.assertEqual(copies,[(setup.ROOT/name).read_bytes()])
        self.assertEqual(len(objects['track']),len(setup.TRACK_FILES)+2)
        self.assertEqual(len(objects['mode']),len(setup.MODE_FILES)+2)
        self.assertIn(release.PREFIX+'/setup.cmd',objects['windows'])
        for name in ('Handling Lab.cmd','build_native.py','native/HandlingLab.xaml','native/HandlingLab.xaml.cs'):
            self.assertIn(release.PREFIX+'/'+name,objects['windows'])
        self.assertFalse(any(k.endswith(('.html','.css','.js')) for k in objects['windows']))

    def test_preset(self):
        cfg=json.loads((setup.ROOT/'cm-mode/Handling Lab.cmpreset').read_text())
        self.assertTrue(cfg['Mode'].endswith('?Id='+setup.MODE))
        self.assertEqual(cfg['TrackId'],setup.TRACK)
        self.assertIn('BASE_MODE=PRACTICE',(setup.ROOT/'cm-mode/manifest.ini').read_text())

    def test_discovery(self):
        self.install()
        with mock.patch.dict('os.environ',{'AC_GAME_DIR':'','AC_DOCUMENTS':'','AC_CONTENT_MANAGER':''}):
            # Hosted Windows runners can use an 8.3 alias for the temporary folder.
            expected=(self.game,self.base/'Docs',self.base/'Content Manager.exe')
            self.assertEqual(resolve(setup.LOCAL),tuple(path.resolve() for path in expected))
