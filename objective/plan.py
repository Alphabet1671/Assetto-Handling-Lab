"""Frozen Rev 2 design. All builders are offline, including the adaptive stage."""

import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

from programs import Program, curve, event

CATALOG = json.loads(
    (Path(__file__).resolve().parents[1] / "api_examples.json").read_text(encoding="utf-8")
)
SPEEDS = tuple(20 * 10 ** (j / 9) for j in range(10))
FREQUENCIES = (0.2, *(2 ** (k / 2) for k in range(-4, 5)))
REFERENCE = 5
LEVELS = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80)
# Reserve at least 1.75 km for entry, stopping and boundary margin.
MAX_TRAVEL = 4250


@dataclass
class Practice:
    car: str
    case: dict
    program: Program

    def __post_init__(self):
        v = SPEEDS[self.case["j"]]
        if not math.isclose(self.program.params["initial_speed"] * 3.6, v):
            raise ValueError("Entry speed must be in m/s")
        if self.program.duration_s * v / 3.6 > MAX_TRAVEL:
            raise ValueError("Practice exceeds ground travel budget")


def controls(v):
    return dict(
        max_kmh=max(100.0, v + 12), timeout_s=65.0, throttle_limit=1.0, settle_s=1.25, speed_tol_kmh=0.8
    )


def steady(i, car, label, j, sign):
    """Two monotone staircases per speed. Construct API curves directly in memory."""
    v = SPEEDS[j]
    speed = v / 3.6
    pts = [(0.0, 0.0), (1.0, 0.0)]
    windows = []
    levels = sorted([*LEVELS, 0.71, 0.72, 0.73]) if j == 0 else LEVELS
    for g in levels:
        t = pts[-1][0] + 0.75
        curvature = sign * g * 9.80665 / speed**2
        pts.extend([(t, curvature), (t + 3.0, curvature)])
        windows.append([g, t + 1.5, t + 3.0])
    end = pts[-1][0] + 2.5
    pts.append((end, 0.0))
    axes = {"speed_kmh": [(0.0, v), (end, v)], "curvature_1_m": pts}
    for name, points in axes.items():
        curve(points, name)
    p = Program(
        "csv",
        dict(initial_speed=speed, step_size=0.003, gear="AUTO"),
        end,
        curves=axes,
        interpolation=CATALOG["csv"]["interpolation"],
        **controls(v),
    )
    meta = dict(
        key=f"cal_{i}_{j}_{sign}",
        i=i,
        label=label,
        j=j,
        sign=sign,
        kind="cal",
        repeat=False,
        windows=windows,
    )
    return Practice(car, meta, p)


def calibration_plan(cars):
    return [
        steady(i, car, label, j, s)
        for i, (car, label) in enumerate(cars)
        for j in range(10)
        for s in (1, -1)
    ]


def part(idx):
    f = FREQUENCIES[idx]
    skip = max(1, math.ceil(1.5 * f))
    return dict(idx=idx, frequency=f, skip=skip, cycles=skip + 3)


def limit(parts):
    return sum(p["cycles"] / p["frequency"] for p in parts) + 10 * (len(parts) - 1) + 5


def batches(j):
    """Greedy contiguous packing, including the worst permitted re-entry time."""
    block = []
    for idx in range(len(FREQUENCIES)):
        p = part(idx)
        if block and limit(block + [p]) * SPEEDS[j] / 3.6 > MAX_TRAVEL:
            yield block
            block = []
        block.append(p)
    yield block


def dynamics(cars, calibration=None, windows=None):
    """Without measurements validate templates only. Never submit those to a simulator."""
    dry = calibration is None
    if not dry:
        table = {(int(r.i), int(r.j), int(r.sign)): r for r in calibration.itertuples()}
    for repeat in (False, True):
        suffix = "_repeat" if repeat else ""
        for i, (car, label) in enumerate(cars):
            for j in [REFERENCE] if repeat else range(10):
                v = SPEEDS[j]
                base = dict(i=i, label=label, j=j, repeat=repeat)

                def angle(level, sign):
                    if dry:
                        return 10.0
                    row = table[i, j, sign]
                    x = float(getattr(row, "swa" + str(level), math.nan))
                    return x if 0 < x < 0.99 * row.lock else None

                for n in (30, 70):
                    for sign in (1, -1):
                        amp = angle(n, sign)
                        if amp is None:
                            continue
                        args = dict(
                            CATALOG["step_steer"],
                            initial_speed=v / 3.6,
                            final_steer=math.radians(sign * amp),
                            start_time=1.0,
                            duration=0.1,
                            end_time=11.1 if j <= 2 and n == 70 else 6.1,
                            speed_method="MACHINE",
                            robot=controls(v),
                        )
                        m = dict(
                            base,
                            key=f"step_{i}_{j}_{n}_{sign}" + suffix,
                            kind="step",
                            level=n / 100,
                            sign=sign,
                            amp=amp,
                        )
                        yield Practice(car, m, event("step_steer", **args))
                if j < 2:
                    continue
                if not dry:
                    holds = windows[(windows.i == i) & (windows.j == j) & windows.valid]
                for n in (20, 50):
                    angles = [angle(n, s) for s in (1, -1)]
                    if None in angles or max(angles) / min(angles) >= 1.15:
                        continue
                    amp = statistics.mean(angles)
                    # Estimate drag from steady holds near RMS lateral load.
                    pedal, gear = 0.1, 1
                    if not dry:
                        load = 0.125 if n == 20 else 0.35
                        near = holds.loc[(holds.ay - load).abs().nsmallest(4).index]
                        if near.empty:
                            continue
                        gear = int(near.gear.mode().iloc[0])
                        pedal = float(near[near.gear == gear].gas.mean())
                        if not 0 <= pedal < 1:
                            continue
                    for b, parts in enumerate(batches(j)):
                        for p in parts:
                            opts = dict(
                                CATALOG["sine_steer"],
                                initial_speed=v / 3.6,
                                amplitude=math.radians(amp),
                                cycle_length=1 / p["frequency"],
                                start_time=0.0,
                                end_time=p["cycles"] / p["frequency"],
                                speed_method="OPEN",
                                speed_mode="RELATIVE",
                                robot=dict(controls(v), settle_s=2.0),
                            )
                            event("sine_steer", **opts)
                            p.update(options=opts, pedal=pedal, gear=gear)
                        parent = event("sine_steer", **dict(parts[0]["options"], end_time=limit(parts)))
                        m = dict(
                            base,
                            key=f"sine_{i}_{j}_{n}_{b}" + suffix,
                            kind="sine",
                            level=n / 100,
                            amp=amp,
                            parts=parts,
                            windows=[],
                        )
                        yield Practice(car, m, parent)
