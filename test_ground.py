"""Offline checks against the actual installed track, including the serialized collision mesh."""
from collections import Counter
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from ground import FOLDER, TRACK, TITLE, set_mu, read_mu, surface_text
from session import profile


def parse_kn5(path):
    stream = io.BytesIO(path.read_bytes())

    def read(fmt):
        fmt = "<" + fmt
        return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))

    def n():
        return read("I")[0]

    def string():
        return stream.read(n()).decode("ascii")

    if stream.read(6) != b"sc6969" or read("II") != (6,0):
        raise ValueError("Expected KN5 v6")
    for _ in range(n()):
        n()
        string()
        stream.seek(n(),1)
    for _ in range(n()):
        string()
        string()
        read("BBi")
        for _ in range(n()):
            string()
            read("10f")
        for _ in range(n()):
            string()
            n()
            string()
    def node():
        kind, name, children, active = n(), string(), n(), read("B")[0]
        if not active:
            raise ValueError(name)
        if kind == 1:
            transform = read("16f")
            yield name, transform, None
        elif kind == 2:
            read("BBB")
            vertices = [read("11f")[:3] for _ in range(n())]
            indices = read(str(n())+"H")
            read("IIff4fB")
            yield name, vertices, indices
        else:
            raise ValueError(kind)
        for _ in range(children):
            yield from node()
    yield from node()
    if stream.read():
        raise ValueError("Unexpected trailing geometry")


class GroundTests(unittest.TestCase):
    def test_installed_square(self):
        area = 0
        cells = Counter()
        names = set()
        triangles = 0
        for name, data, idx in parse_kn5(FOLDER/(TRACK+".kn5")):
            self.assertNotIn(name, names)
            names.add(name)
            if idx is None:
                if name in ("AC_PIT_0","AC_START_0","AC_HOTLAP_START_0"):
                    self.assertEqual((data[12], data[14]),(0,0))
                    self.assertGreater(data[13],0)
                continue
            if not name[0].isdigit():
                continue
            self.assertTrue(name.startswith("1ROAD_"))
            for x,y,z in data:
                self.assertEqual(y,0)
                self.assertLessEqual(max(abs(x),abs(z)),1000)
            for j in range(0,len(idx),3):
                (x,_,z),(u,_,v),(p,_,q) = (data[i] for i in idx[j:j+3])
                a = ((v-z)*(p-x)-(u-x)*(q-z))/2
                self.assertEqual(a,50)
                ox,oz=min(x,u,p),min(z,v,q)
                # Each 10 m square has exactly the two complementary triangles.
                self.assertEqual(max(x,u,p)-ox,10)
                self.assertEqual(max(z,v,q)-oz,10)
                cells[ox,oz,x+u+p-3*ox,z+v+q-3*oz]+=1
                triangles+=1
                area+=a
        self.assertTrue({"AC_PIT_0","AC_START_0","AC_HOTLAP_START_0"}<=names)
        self.assertEqual(area,4_000_000)
        self.assertEqual(triangles,80_000)
        for x in range(-1000,1000,10):
            for z in range(-1000,1000,10):
                for k in (10,20):
                    self.assertEqual(cells[x,z,k,k],1)

    def test_gui_registration(self):
        metadata = json.loads((FOLDER/"ui/ui_track.json").read_text())
        self.assertEqual(metadata["name"],TITLE)
        self.assertEqual(int(metadata["pitboxes"]),1)
        self.assertIn("FILE="+TRACK+".kn5",(FOLDER/"models.ini").read_text())
        for image in ("ui/preview.png","ui/outline.png","map.png"):
            self.assertEqual((FOLDER/image).read_bytes()[:8],b"\x89PNG\r\n\x1a\n")
        self.assertGreater(read_mu(),0)

    def test_mu_roundtrip_and_rejection(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"surfaces.ini"
            path.write_text(surface_text(1))
            before = path.read_bytes()
            for mu in (.3, .75, 1.15, 1.):
                set_mu(mu,path)
                self.assertEqual(read_mu(path),mu)
            for invalid in (-1,0,float("nan"),float("inf"),6):
                with self.assertRaises(ValueError):
                    set_mu(invalid,path)
            self.assertEqual(path.read_bytes(),before)

    def test_default_practice(self):
        files = profile(900,"lotus_elise_sc",[("vJoy Device","bead1234-0000-0000-0000-504944564944")])
        race = files["race.ini"].decode()
        for key in ("TRACK="+TRACK,"CONFIG_TRACK=\r\n","SESSION_START=100","RANDOMNESS=0","SPEED_KMH_MAX=0"):
            self.assertIn(key,race)
