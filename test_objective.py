"""The objective suite must be testable with no installed cars, CM or live process."""

import math
import zipfile
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock, skipUnless

from objective.plan import FREQUENCIES, MAX_TRAVEL, SPEEDS, calibration_plan, dynamics
from robot import State

CARS = [("car_a", "First car")]
READY = all(find_spec(p) for p in ("asammdf", "pandas", "reportlab", "PIL"))


class Design(TestCase):
    def test_all_templates(self):
        with mock.patch("simulation.launch", side_effect=AssertionError("Unexpected launch")):
            plans = calibration_plan(CARS) + list(dynamics(CARS))
        self.assertEqual(len(set(p.case["key"] for p in plans)), 92)
        self.assertEqual(
            Counter((p.case["kind"], p.case["repeat"]) for p in plans),
            {
                ("cal", False): 20,
                ("step", False): 40,
                ("sine", False): 26,
                ("step", True): 4,
                ("sine", True): 2,
            },
        )
        points = []
        for p in plans:
            c = p.case
            j = c["j"]
            self.assertAlmostEqual(p.program.params["initial_speed"] * 3.6, SPEEDS[j])
            self.assertLessEqual(p.program.duration_s * SPEEDS[j] / 3.6, MAX_TRAVEL)
            if c["repeat"]:
                self.assertEqual(j, 5)
            if c["kind"] == "sine":
                self.assertGreaterEqual(j, 2)
                for x in c["parts"]:
                    self.assertEqual(x["cycles"] - x["skip"], 3)
                    self.assertAlmostEqual(x["options"]["amplitude"], math.radians(c["amp"]))
                    self.assertAlmostEqual(x["options"]["cycle_length"], 1 / FREQUENCIES[x["idx"]])
                    points.append((j, c["level"], x["idx"], c["repeat"]))
        self.assertEqual(len(points), 180)
        self.assertEqual(len(set(points)), 180)
        self.assertAlmostEqual(SPEEDS[9], 200)
        self.assertAlmostEqual(SPEEDS[2], 33.362010744)
        self.assertEqual(
            calibration_plan(CARS)[0].program.curves["curvature_1_m"][2][1],
            0.05 * 9.80665 / (20 / 3.6) ** 2,
        )


@skipUnless(READY, "Use setup.cmd objective for scientific tests")
class Offline(TestCase):
    def test_capture_and_resume_without_exports(self):
        """Exercise the actual simulation save path with a deterministic fake control loop."""
        import contextlib
        import io

        from asammdf import MDF

        import simulation
        from channels import Layout
        from objective import workflow
        from objective.archive import metadata
        from objective.live import drive

        p = next(dynamics(CARS))
        layouts = {
            "static": Layout("value:i"),
            "car": Layout("packet:i speedKmh"),
            "input": Layout("gas"),
        }

        class Live(dict):
            pass

        live = Live(
            static={"carModel": p.car},
            graphics={"surfaceGrip": 1.0},
            lua={w + ".surfaceGrip": 1.0 for w in ("FL", "FR", "RL", "RR")},
        )
        live.layouts = layouts
        live.data = {"static": layouts["static"].wire.pack(1)}
        ctl = SimpleNamespace(half_lock=450, send=lambda _: None)

        def loop(live, process, ctl, cfg, bot, rows, observer, half_size):
            self.assertEqual(half_size, 6000)
            for n in range(3):
                now = live.recorder.start + 3_000_000 * n
                live.recorder.append("car", now, layouts["car"].wire.pack(n + 1, 20.0))
                live.recorder.append("input", now, layouts["input"].wire.pack(0.1))
                rows.append((n + 1, n * 0.003, "test", n * 0.003, 20.0, 20.0, 0.0, 0.0, 0))
            bot.finish("duration")

        def fake_run(sim, config, controller, observer):
            return simulation.record_test(
                live, None, ctl, config, controller, observer, objective_sink=sim.objective_sink
            )

        settings = {
            "VERSION": {"SHADERS_PATCH": "test", "SHADERS_PATCH_BUILD": "1"},
            "ASSISTS": {"TRACTION_CONTROL": "1"},
        }
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            target = root / (p.case["key"] + ".mf4")
            with (
                mock.patch.object(simulation.Simulation, "run", fake_run),
                mock.patch.object(simulation, "sampling_priority", contextlib.nullcontext),
                mock.patch.object(simulation, "control_loop", loop),
                mock.patch.object(simulation, "settings", return_value=settings),
                mock.patch("run.settings", return_value=settings),
                mock.patch("run.save", side_effect=AssertionError("Unexpected default export")),
            ):
                drive(p, target)
            self.assertEqual(list(root.iterdir()), [target])
            with MDF(target) as m:
                self.assertEqual(metadata(m)["run"]["event_end"], "duration")
            with (
                mock.patch.object(workflow, "acquire", side_effect=AssertionError("Duplicate practice")),
                mock.patch.object(
                    workflow, "reduce_record", return_value=[dict(entry=20, gap=3, valid=True)]
                ),
            ):
                files, rows = [], []
                workflow.collect([p], root, files, rows)
                self.assertEqual(files, [target])
                p.case["amp"] += 1
                with self.assertRaisesRegex(ValueError, "Checkpoint"):
                    workflow.collect([p], root, [], [])

    def test_selection_and_lock(self):
        import pandas as pd

        from objective.workflow import select_cars

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "car_a").mkdir()
            self.assertEqual(select_cars(["car_a"], folder), [("car_a", "car_a")])
            for ids in ([".."], ["car_b"], ["car_a", "car_a"]):
                with self.assertRaises(ValueError):
                    select_cars(ids, folder)
        table = pd.DataFrame(
            [
                dict(
                    i=0,
                    j=j,
                    sign=s,
                    lock=400.0,
                    swa20=10.0,
                    swa30=16.0,
                    swa50=27.0 + s,
                    swa70=400.0 if j == 0 else 39.0,
                )
                for j in range(10)
                for s in (-1, 1)
            ]
        )
        windows = table.assign(ay=0.35, gas=0.2, valid=True, gear=2)
        cases = [p.case for p in dynamics(CARS, table, windows)]
        self.assertEqual(len(cases), 70)
        self.assertFalse(any(c["j"] == 0 and c["level"] == 0.7 for c in cases))
        self.assertEqual({c["amp"] for c in cases if c["level"] == 0.5}, {27.0})

    def test_block_and_abort(self):
        from objective.live import Block

        test = next(p for p in dynamics(CARS) if p.case["kind"] == "sine")
        b = Block(test.program, test.case)
        live = {"car": {"position.x": 0.0, "position.z": 0.0, "look.x": 0.0, "look.z": 1.0, "gear": 2}}
        state = State(b.goal, 0.0, 0.0)
        for _ in range(25000):
            d = b.update_live(state, 0.01, live)
            if b.reason:
                break
            if b.go is not None:
                self.assertEqual(d.gas, 0.1)
                self.assertEqual(d.brake, 0.0)
                self.assertIsNone(d.target)
        self.assertEqual((b.reason, b.end_condition), ("complete", "duration"))
        self.assertEqual(len(b.meta["windows"]), 10)
        for w in b.meta["windows"]:
            self.assertAlmostEqual(w["end"] - w["start"], w["cycles"] / w["freq"], delta=0.011)
        from objective.workflow import acquire

        with mock.patch("objective.live.drive", side_effect=RuntimeError("F9 abort")) as drive:
            with self.assertRaisesRegex(RuntimeError, "F9 abort"):
                acquire(test, None)
            drive.assert_called_once()

    def test_raw_roundtrip(self):
        import numpy as np

        from channels import Layout
        from objective.archive import bundle, metadata, recordings, write_mdf
        from recorder import Recorder

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            layouts = {"car": Layout("packet:i speedKmh"), "lua": Layout("packet:i FL.fx")}
            recorder = Recorder(SimpleNamespace(layouts=layouts))
            for k, layout in layouts.items():
                for n in range(3):
                    recorder.append(
                        k, recorder.start + 123 + n * 3000000, layout.wire.pack(n + 1, n + 35.0)
                    )
            src = root / "tmp.acbin"
            info = dict(
                outcome="complete", event_end="duration", test_samples=2, streams=recorder.save(src)
            )
            target = root / "test.mf4"
            case = {"kind": "step", "key": "test"}
            write_mdf(src, target, case, info, [2, 3], [0.0, 0.003])
            bundle([target], root / "Raw_MDF4.zip")
            with zipfile.ZipFile(root / "Raw_MDF4.zip") as z:
                self.assertEqual(z.namelist(), ["test.mf4"])
            for mdf in recordings(root / "Raw_MDF4.zip"):
                self.assertEqual(metadata(mdf)["case"], case)
                sig = mdf.get("car.speedKmh")
                np.testing.assert_array_equal(sig.samples, [35, 36, 37])
                np.testing.assert_allclose(
                    sig.timestamps, [0.000000123, 0.003000123, 0.006000123], atol=1e-12
                )
                np.testing.assert_array_equal(mdf.get("objective.packet").samples, [2, 3])
            with self.assertRaises(ValueError):
                write_mdf(src, target, case, dict(info, outcome="aborted"), [2, 3], [0.0, 0.003])
            self.assertFalse(any(p.suffix in (".mat", ".csv", ".ld") for p in root.iterdir()))

    def test_steady_and_frequency_math(self):
        import numpy as np
        import pandas as pd

        from objective.analysis import calibrations, harmonic

        holds = pd.DataFrame(
            [
                dict(
                    kind="cal",
                    i=0,
                    j=1,
                    sign=1,
                    car="a",
                    L=2.5,
                    lock=400,
                    ratio=12,
                    req=g,
                    ay=g,
                    valid=True,
                    extra=3 * g + 2 * g * g,
                    swa=g * 10,
                    road=g,
                    yaw=np.deg2rad(4 * g),
                    rear=0,
                    beta=g / 10,
                )
                for g in [0.05, 0.1, 0.15, 0.25, 0.30, 0.35, 0.65, 0.70]
            ]
        )
        cal = calibrations(holds).iloc[0]
        self.assertAlmostEqual(cal.K30, 4.2)
        self.assertNotIn("K70", cal)
        self.assertAlmostEqual(cal.gain_road, 4.0)
        t = np.arange(0.0, 3.0, 0.003)
        x = np.sin(2 * np.pi * t)
        y = 2.3 * np.sin(2 * np.pi * t - 0.7)
        h = harmonic(t, y, [1])[0] / harmonic(t, x, [1])[0]
        self.assertAlmostEqual(abs(h), 2.3)
        self.assertAlmostEqual(np.angle(h), -0.7)
