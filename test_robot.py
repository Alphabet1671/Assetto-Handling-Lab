import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace

from robot import State, Demand, PID, Robot, Config, waveform, TURN, STRAIGHT
from run import presets
import session


class ControlTests(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(waveform(Config("ramp"), 1), 20)
        self.assertEqual(waveform(Config("ramp", direction=-1), 5), -40)
        self.assertEqual(waveform(Config("step", rise_s=.2), .1), 20)
        self.assertAlmostEqual(waveform(Config("sine"), .5), 40)
        self.assertAlmostEqual(waveform(Config("sweep", hz=.5, end_hz=1.5), 1),
                               40 * math.sin(1.25*math.pi))

    def test_antiwindup(self):
        pid = PID((2, 4, .5), -.5, .5)
        for _ in range(300):
            self.assertEqual(pid.step(10, 0, .01), .5)
        self.assertEqual(pid.step(0, 0, .01), 0)
        self.assertEqual(pid.step(-10, 0, .01), -.5)

    def test_limits(self):
        for kwargs in ({"speed_kmh":float("nan")},{"direction":0},{"speed_pid":[1,2]},
                       {"amplitude_deg":500},{"pedal":1.5}):
            with self.assertRaises(ValueError):
                Config("step", **kwargs)
        for state, dt in [(State(40,0,0),.003), (State(0,0,0),.2), (State(1,0,2),.01),
                          (State(0,float("nan"),0),.01)]:
            b=Robot(Config("sine"))
            self.assertEqual(b.update(state, dt).gas, 0)
            self.assertTrue(b.reason)
            self.assertEqual(b.update(State(0,0,0),.01).gas,0)

    def test_settle_and_timeout(self):
        b=Robot(Config("brake_turn", timeout_s=1,wheelbase_m=2.45,steering_ratio=15))
        for _ in range(110):
            b.update(State(50/3.6,-50/3.6/30,0), .01)
        self.assertEqual(b.reason, "entry timeout")

    def test_every_preset(self):
        # A deterministic test plant, not a source of performance results.
        for name, c in presets().items():
            c=replace(c,wheelbase_m=2.45,steering_ratio=15)
            for direction in (-1, 1):
                with self.subTest(name=name, direction=direction):
                    b=Robot(replace(c,direction=direction))
                    v=yaw=0
                    test=[]
                    for _ in range(5000):
                        d=b.update(State(v,yaw,v*yaw/9.81),.01)
                        if b.reason:
                            break
                        self.assertFalse(d.brake*d.gas)
                        self.assertLessEqual(abs(d.steer),c.lock_deg/2)
                        if d.phase=="test":
                            test.append(d)
                        v=max(0,v+.01*(5*d.gas-10*d.brake-.015*v))
                        yaw+=.1*(v*math.tan(math.radians(d.steer/c.steering_ratio))/c.wheelbase_m-yaw)
                    self.assertEqual(b.reason,"complete")
                    self.assertGreater(len(test),20)
                    self.assertEqual(test[0].t,0)
                    if c.mode in TURN:
                        self.assertEqual(len({x.steer for x in test}),1)
                        if not c.decel_mps2:
                            self.assertIsNone(test[-1].target)
                            self.assertAlmostEqual(test[-1].brake,c.pedal if name=="brake_turn" else 0)
                            self.assertAlmostEqual(test[-1].gas,c.pedal if name=="throttle_turn" else 0)
                        else:
                            self.assertLess(test[-1].target,test[0].target)
                    elif c.mode in STRAIGHT:
                        self.assertTrue(all(x.target == c.speed_kmh/3.6 for x in test))
                    else:
                        self.assertGreater(test[-1].target,test[0].target)

    def test_cm_only(self):
        from urllib.parse import urlparse, parse_qs
        exe = Path("Content Manager.exe")
        request = Path("local files/AC & robot.ini")
        application, uri = session.cm_command(exe, request)
        self.assertEqual(application, str(exe))
        self.assertTrue(uri.startswith("acmanager://race/config?"))
        self.assertEqual(parse_qs(urlparse(uri).query)["configFile"], [str(request.resolve())])

    def test_restore_on_exception(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg=Path(temp)
            with patch.object(session,"CFG",cfg), patch.object(session,"BACKUP",cfg/"backup"):
                path=cfg/"controls.ini"
                path.write_bytes(b"original")
                with self.assertRaises(RuntimeError):
                    with session.temporary({"controls.ini":b"robot"}):
                        self.assertEqual(path.read_bytes(),b"robot")
                        raise RuntimeError("simulated crash")
                self.assertEqual(path.read_bytes(),b"original")
                self.assertFalse(session.BACKUP.exists())


if __name__=="__main__":
    unittest.main()
