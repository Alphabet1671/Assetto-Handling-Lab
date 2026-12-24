"""Small format fixtures. Use the analysis environment for the optional tests."""
from unittest import TestCase, skipUnless, mock
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import io, json, os, struct, time, zipfile
import setup_harness as setup
from channels import Layout
from recorder import Recorder
from session import startup_dump

class StartupTests(TestCase):
    def test_missing_or_changed_ld_writer(self):
        with TemporaryDirectory() as td, mock.patch.object(setup,'LD_WRITER',Path(td)/'ldparser.py'):
            with self.assertRaisesRegex(RuntimeError,'setup.cmd analysis'):
                setup.check_ld_writer()
            setup.LD_WRITER.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'setup.cmd analysis'):
                setup.check_ld_writer()
            with mock.patch('urllib.request.urlopen',return_value=io.BytesIO(b'unexpected')):
                with self.assertRaisesRegex(RuntimeError,'Unexpected ldparser download'):
                    setup.install_ld_writer()
            self.assertEqual(setup.LD_WRITER.read_bytes(),b'changed')

    def test_only_fresh_completed_dump(self):
        with TemporaryDirectory() as td:
            folder=Path(td)
            stamp=time.time()-20
            dump=folder/'dmp-test.zip'
            log=folder/'custom_shaders_patch.log'
            log.write_text('Crashed: unhandled exception\nReport file is ready: dmp-test.zip')
            dump.write_bytes(b'incomplete')
            os.utime(dump,(stamp,stamp))
            self.assertIsNone(startup_dump(folder,stamp-1))
            with zipfile.ZipFile(dump,'w') as z: z.writestr('test','test')
            os.utime(dump,(stamp,stamp))
            self.assertIsNone(startup_dump(folder,stamp+1))
            self.assertEqual(startup_dump(folder,stamp-1),dump)
            log.write_text('Report file is ready: dmp-test.zip')
            self.assertIsNone(startup_dump(folder,stamp-1))

class Formats(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'run.acbin'
        a=Layout('packet:i FL.fx missing a_very_long_field_name_with_a_common_prefix_a a_very_long_field_name_with_a_common_prefix_b')
        b=Layout('carModel:16s speed')
        rec=Recorder(SimpleNamespace(layouts={'lua':a,'static':b}))
        rec.append('static',rec.start,b.wire.pack('test'.encode('utf-16-le'),10.))
        for i,t in enumerate([0,12,20,35]):
            rec.append('lua',rec.start+t*1000000,a.wire.pack(i*2,-i,float('nan'),1.,2.))
        rec.save(self.path)

    @skipUnless(all(find_spec(m) for m in ('numpy','scipy','asammdf')),'Install the optional analysis environment')
    def test_mdf_and_mat(self):
        import numpy as np
        from scipy.io import loadmat
        from logtools import streams,mat
        from mdf_export import convert
        convert(self.path)
        mdf=self.path.with_suffix('.mf4')
        a=list(streams(self.path))
        b=list(streams(mdf))
        self.assertEqual(len(a),len(b))
        for (s,t,d),(s2,t2,d2) in zip(a,b):
            self.assertEqual((s,list(d)),(s2,list(d2)))
            np.testing.assert_array_equal(t,t2)
            for k in d: np.testing.assert_array_equal(d[k],d2[k])
        mat(mdf)
        m=loadmat(self.path.with_suffix('.mat'),struct_as_record=False)
        np.testing.assert_array_equal(m['lua'][0,0].data[:,1],[0,-1,-2,-3])
        self.assertEqual(m['static'][0,0].text[0,0][0],'test')
        with self.assertRaises(FileExistsError): mat(self.path)

    @skipUnless(find_spec('numpy') and setup.LD_WRITER.is_file(),'Run setup.cmd analysis for LD')
    def test_ld(self):
        from logtools import ld
        ld(self.path,100)
        meta=json.loads(self.path.with_suffix('.ld.json').read_text())
        self.assertEqual((meta['writer'],meta['revision']),('gotzl/ldparser',setup.LD_REVISION))
        self.assertEqual(len(meta['channels']),5)
        self.assertEqual(set(meta['omitted']),{'static.carModel','lua.missing'})
        data=self.path.with_suffix('.ld').read_bytes()
        # i2 silently omits unrecognized logger types from its file browser.
        self.assertEqual(data[74:82].rstrip(b'\0'),b'ADL')
        self.assertEqual(struct.unpack_from('<H',data,86)[0],len(meta['channels']))
        self.assertIn(b'Handling Lab',data[:2916])
        pos=struct.unpack_from('<I',data,8)[0]
        actual={}
        while pos:
            self.assertLess(len(actual),len(meta['channels']))
            _,nxt,off,n=struct.unpack_from('<4I',data,pos)
            name=data[pos+32:pos+64].split(b'\0')[0].decode()
            self.assertNotIn(name,actual)
            self.assertEqual(struct.unpack_from('<H',data,pos+22)[0],100)
            actual[name]=struct.unpack_from('<%df'%n,data,off)
            pos=nxt
        self.assertEqual(actual['lua.FL.fx'],(0.,0.,-2.,-2.))
        self.assertEqual(actual.keys(),meta['channels'].keys())
        with self.assertRaises(FileExistsError): ld(self.path,100)
