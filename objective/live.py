"""Live-only bindings for the standard driver. Never imported to replot."""

import math
import statistics as st
import tempfile
from dataclasses import replace
from pathlib import Path

from ground import OBJECTIVE_TRACK
from programs import Driver, event
from recorder import Recorder
from simulation import Simulation

from .archive import write_mdf


class Reserved:
    """Preallocate capture storage to avoid reallocations in the feedback loop."""

    def __init__(self, n):
        self.buf = bytearray(n)
        self.used = 0

    def extend(self, data):
        end = self.used + len(data)
        self.buf[self.used : end] = data
        self.used = end

    def __len__(self):
        return self.used

    def __getitem__(self, key):
        return self.buf[key]


class Capture(Recorder):
    def __init__(self, live, cfg):
        super().__init__(live)
        duration = cfg.duration_s + min(70, 15 + (cfg.params["initial_speed"] * 3.6) ** 2 / 950)
        for key, layout in self.layouts.items():
            rate = 340 if key in ("car", "physics", "input") else 132
            count = 1 if key == "static" else int(duration * rate)
            self.frames[key] = Reserved((layout.size + 8) * count)

    def save(self, path):
        for k, b in self.frames.items():
            del b.buf[b.used :]
            self.frames[k] = b.buf
        return super().save(path)


class Sink:
    recorder = Capture

    def __init__(self, folder):
        self.path = Path(folder) / "capture"
        self.rows = []


class Block(Driver):
    """Reset straight running between discrete open-loop sine segments.
    Native program driver retains the usual input, speed, surface and yaw limits."""

    def __init__(self, c, meta):
        super().__init__(c)
        self.meta = meta
        self.k = 0
        self.go = None
        self.since = 0.0
        self.samples = []
        self.recover = 0
        self.preset = None
        self.programs = [event("sine_steer", **a["options"]) for a in meta["parts"]]
        self.p = dict(self.p, speed_method="MACHINE", amplitude=0.0)

    def update_live(self, s, dt, live):
        # Native straight-line feedback during entry and re-entry. Freeze pedal in test.
        self.p["speed_method"] = "OPEN" if self.go is not None or self.preset is not None else "MACHINE"
        d = super().update_live(s, dt, live)
        if self.reason or not self.running:
            if self.reason == "complete" and self.k < len(self.programs):
                return self.stop("sine entry unstable")
            return d
        if self.k >= len(self.programs):
            return self.finish("duration")
        p = self.programs[self.k].params
        part = self.meta["parts"][self.k]
        if self.go is not None and self.t - self.go >= p["end_time"] - 1e-9:
            self.meta["windows"][-1]["end"] = self.t
            self.go = None
            self.preset = None
            self.k += 1
            self.since = 0.0
            self.samples = []
            self.recover = self.t
            if self.k == len(self.programs):
                return self.finish("duration")
            return replace(d, steer=0.0)
        if self.go is None:
            if self.preset is not None:
                if self.t - self.preset < 0.15:
                    return replace(d, gas=self.entry_pedal, brake=0.0, target=None)
                if abs(s.speed - self.goal) * 3.6 > 2 or abs(s.yaw) > math.radians(0.5):
                    return self.stop("sine entry unstable")
                self.go = self.t
                self.meta["windows"].append(
                    dict(
                        start=self.t,
                        idx=part["idx"],
                        freq=part["frequency"],
                        skip=part["skip"],
                        cycles=part["cycles"],
                        gas=self.entry_pedal,
                        kmh=s.speed * 3.6,
                        yaw=s.yaw,
                    )
                )
                return replace(d, gas=self.entry_pedal, brake=0.0, target=None)
            ready = (
                abs(s.speed - self.goal) * 3.6 < 0.8
                and abs(s.yaw) < math.radians(0.5)
                and abs(s.ax) < 0.03
                and d.brake == 0.0
            )
            self.since = self.since + dt if ready else 0
            self.samples.append(d.gas)
            if self.since < 0.5 or (self.k and self.t - self.recover < 1.65):
                if self.t - self.recover > (9.95 if self.k else 4.95):
                    return self.stop("sine entry unstable")
                return d
            self.preset = self.t
            self.entry_pedal = (
                part["pedal"]
                if live["car"]["gear"] - 1 == part["gear"]
                else st.mean(self.samples[-100:])
            )
            return replace(d, gas=self.entry_pedal, brake=0.0, target=None)
        steer = self.meta["amp"] * math.sin(math.tau * (self.t - self.go) / p["cycle_length"])
        if abs(steer) > self.c.lock_deg / 2:
            return self.stop("command exceeds measured handwheel lock")
        return replace(d, steer=steer, gas=self.entry_pedal, brake=0.0, target=None)


class Series(Simulation):
    def run(self, config, controller=Driver, observer=None):
        if self.study["kind"] == "sine":

            def controller(c):
                return Block(c, self.study)

        return super().run(config, controller=controller, observer=observer)


def drive(practice, dest):
    """Use the normal CM launcher, verify the actual end and convert after AC exits."""
    from copy import deepcopy

    case = deepcopy(practice.case)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        sink = Sink(folder)
        sim = Series(car=practice.car, mu=None, minimal=True, objective_sink=sink)
        sim.study = case
        source, info = practice.program.run(sim)
        if info["track"] != OBJECTIVE_TRACK or info["car"] != practice.car:
            raise RuntimeError("Wrong vehicle or test pad")
        samples = [(r[0], r[3]) for r in sink.rows if r[2] == "test"]
        if not samples:
            raise RuntimeError("No test samples")
        tmp = Path(folder) / "practice.mf4"
        write_mdf(source, tmp, case, info, *zip(*samples))
        tmp.replace(dest)
