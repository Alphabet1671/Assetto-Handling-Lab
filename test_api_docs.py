"""Offline checks for the published Python workflow. Never start a practice."""
from contextlib import chdir, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock
import io
import json
import math
import re

import programs
from build_release import PUBLIC
from channels import Layout
from recorder import Recorder
from robot import Demand
from simulation import Simulation

ROOT = Path(__file__).resolve().parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def snippets(name, language="python"):
    return re.findall(r"```" + language + r"\n(.*?)\n```", read(name), re.S)


class ApiDocs(TestCase):
    def setUp(self):
        self.enterContext(chdir(ROOT))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(mock.patch("simulation.launch", side_effect=AssertionError("Live launch")))

    def test_catalog(self):
        cases = json.loads(read("api_examples.json"))
        self.assertEqual(set(cases), (set(programs.PARAMETERS) - set(programs.UNAVAILABLE)) | {"csv"})
        table = read("API_REFERENCE.md").split("## Event IDs\n")[1].split("## Parameter lookup")[0]
        for name, options in cases.items():
            with self.subTest(name=name):
                self.assertIn("`" + name + "`", table)
                test = programs.csv_program(**options) if name == "csv" else programs.event(name, **options)
                self.assertEqual(test.mode, name)
                self.assertGreater(test.duration_s, 0)

    def test_guide(self):
        plan, live, catalog, sweep = snippets("PROGRAMS.md")
        scope = {}
        with TemporaryDirectory() as tmp, mock.patch.object(Simulation, "run", autospec=True) as run:
            path = Path(tmp) / "result.json"
            path.with_suffix(".acbin").touch()
            run.return_value = path, {"outcome": "complete", "event_end": "duration", "test_samples": 10}
            exec(plan, scope)
            test = scope["test"]
            self.assertEqual((test.mode, test.duration_s, test.params["initial_speed"]), ("sine_steer", 5, 10))
            self.assertAlmostEqual(test.params["amplitude"], math.radians(15))
            run.assert_not_called()
            exec(live, scope)
            run.assert_called_once()
            exec(catalog, scope)
            self.assertEqual(scope["test"].mode, "braking_in_turn_dyn")
            exec(sweep, scope)
            run.assert_called_once()
            self.assertEqual([row[0] for row in scope["run_sweep"]()], [5, 10, 15])
            self.assertEqual(run.call_count, 4)
            csv = Path(tmp) / "inputs.csv"
            csv.write_text(snippets("PROGRAMS.md", "csv")[0], encoding="utf-8")
            replay = programs.csv_program(csv, initial_speed=10, interpolation="linear")
            self.assertEqual(replay.duration_s, 5)
            self.assertEqual(set(replay.curves), {"speed_kmh", "steer_deg"})

    def test_reference(self):
        scope = {}
        with mock.patch("logtools.export", autospec=True) as export, TemporaryDirectory() as tmp:
            for block in snippets("API_REFERENCE.md"):
                exec(block, scope)
            self.assertEqual(scope["program"].mode, "braking_in_turn_dyn")
            scope["observe"]({"car": {"speedKmh": 36}}, Demand(phase="test", t=0.3, steer=10, brake=0.2))
            self.assertEqual(list(scope["samples"]), [(0.3, 36, 10, 0.2)])
            archive = Path(tmp) / "sample.acbin"
            layouts = {"car": Layout("packet:i speedKmh"), "lua": Layout("packet:i FL.fx")}
            rec = Recorder(SimpleNamespace(layouts=layouts))
            for name, layout in layouts.items():
                rec.append(name, rec.start, layout.wire.pack(2, 36.0))
            rec.save(archive)
            _, csv = scope["convert_summary"](archive.with_suffix(".json"))
            export.assert_called_once_with(archive, "ld", hz=100)
            self.assertIn("FL.fx", csv.read_text(encoding="utf-8"))

    def test_packaged_links(self):
        for name in ("PROGRAMS.md", "API_REFERENCE.md", "api_examples.json", "example_inputs.csv", "example_path.txt"):
            self.assertIn(name, PUBLIC)
        for guide in ("AGENTS.md", "PROGRAMS.md", "API_REFERENCE.md"):
            for link in re.findall(r"\]\(([^)]+)\)", read(guide)):
                if "://" in link:
                    continue
                with self.subTest(guide=guide, link=link):
                    path, _, anchor = link.partition("#")
                    target = path or guide
                    self.assertIn(target, PUBLIC)
                    self.assertTrue((ROOT / target).is_file())
                    if anchor:
                        titles = re.findall(r"^#+ (.+)$", read(target), re.M)
                        self.assertIn(anchor, [re.sub(r"[^\w -]", "", t.lower()).replace(" ", "-") for t in titles])
