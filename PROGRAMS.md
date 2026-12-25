# Plan and run handling tests with Python

Use this guide from the **Handling Lab package root** on 64-bit Windows with Python 3.11+. The Python API launches each live practice through **Content Manager** on **Flat Test Ground 2 km**. If CM is unavailable, report the problem. Never launch AC directly.

[Pick a maneuver](API_REFERENCE.md#event-ids) · [Copy validated inputs](api_examples.json) · [Look up parameters](API_REFERENCE.md#parameter-lookup) · [Inspect recordings](STUDIO.md)

## 1. Translate the request

For a full objective handling comparison, follow the [standard suite](OBJECTIVE.md). It builds the event programs, calibrates each car, checks the recordings and produces the PDF and MDF4 ZIP automatically.

| User asks for | Python input |
| --- | --- |
| Vehicle, road grip, small window, dashboard | `Simulation(car="lotus_elise_sc", mu=1.0, minimal=True, dashboard=False)` |
| Test, steering, pedal, speed, timing | `event("sine_steer", ...)` or `csv_program("inputs.csv", ...)` |
| PID gains, entry tolerances, limits | `robot={...}` inside the constructor |
| Live observation, exports, LD sample rate | `program.run(sim, observer=fn, exports=("ld", "mat"), hz=100)` |

Convert **km/h ÷ 3.6 → m/s** and **degrees → radians** with `math.radians`. Steering rate uses rad/s. Time is seconds, length metres, acceleration m/s², pedal commands fractions from 0 to 1. Explicit unit suffixes and CSV headers take precedence. A positive handwheel angle turns left.

An explicit `Simulation(mu=...)` changes the ground's saved friction factor on a live run. Use `mu=None` to keep the current value or for [split grip](API_REFERENCE.md#split-conditions).

Choose the exact Python ID from the [event table](API_REFERENCE.md#event-ids). Use the installed **car folder ID**. For example, use `lotus_elise_sc` for the Lotus Elise SC. Record any assumed speed, amplitude, direction, grip, repetitions and stop criteria. The simulator reads wheelbase, steering ratio and lock at load time.

## 2. Build the plan offline

The following example requests 36 km/h, ±15° steering at 0.5 Hz, two cycles, a one-second lead-in and speed feedback. Save this block as `plan.py` beside `robot.cmd` and run `python -B plan.py`. This block only validates the plan.

```python
import math
from programs import event
from simulation import Simulation

sim = Simulation(car="lotus_elise_sc", mu=1.0, minimal=True)
period = 1 / 0.5
test = event(
    "sine_steer",
    initial_speed=36 / 3.6,
    amplitude=math.radians(15),
    cycle_length=period,
    start_time=1.0,
    end_time=1.0 + 2 * period,
    speed_method="MACHINE",
)
print(test.mode, test.duration_s, test.params)
```

The test clock begins after entry. Here `end_time=5` includes the lead-in and excludes the approach and stop. Inspect `test.params`, `test.curves`, `test.split_mu` and `test.duration_s` before running. Construction checks arguments. Vehicle data, available grip, achievable entry and telemetry require a live practice.

## 3. Run and verify

Complete [setup](INSTALL.md) once. With AC closed, use `robot.cmd channels` to check SDK layouts and `setup.cmd doctor` to check the installation. Steam and an interactive desktop are required. Runs share simulator settings and must execute **one at a time**. Hold **F9** to abort.

**Live Python** — append this block to `plan.py`. Each execution of `python -B plan.py` now starts a fresh practice.

```python
summary, result = test.run(sim)
archive = summary.with_suffix(".acbin")
print(summary, result["outcome"], result.get("event_end"))
print({k: result.get(k) for k in (
    "entry_kmh", "test_samples", "test_packets_missed", "max_gap_ms", "speed_rmse_kmh"
)})
if result["outcome"] != "complete" or result.get("event_end") != "duration":
    raise RuntimeError(f"Unexpected end of sine steer. Check {summary}")
if not result.get("test_samples") or not archive.is_file():
    raise RuntimeError("Run has no usable test window")
```

Check the requested **end condition**, actual entry speed, packet gaps and per-stream missed counts before calling a test successful. A distance or speed stop can finish early with `outcome="complete"`. A failed run can raise an exception before the tuple is returned. See [failure handling](API_REFERENCE.md#results-and-failures).

Report the car, test ID, requested and achieved conditions, end reason, timing quality and paths to the files actually created. Distinguish offline validation from a live result.

## Reuse the catalog

[api_examples.json](api_examples.json) contains one constructor argument object per supported ID. Select only the requested maneuver. If your installed package predates the catalog, copy `api_examples.json`, [example_path.txt](example_path.txt) and [example_inputs.csv](example_inputs.csv) beside `programs.py` before using this block. This standalone block validates a progressive 30 m left turn with 25% brake pedal. Change `name` to select another example.

```python
import json
from pathlib import Path
from programs import event, csv_program

cases = json.loads(Path("api_examples.json").read_text(encoding="utf-8"))
name = "braking_in_turn_dyn"
args = dict(cases[name])
test = csv_program(**args) if name == "csv" else event(name, **args)
print(test.mode, test.params, test.duration_s)
```

For split braking use `Simulation(mu=None)` and specify `split_mu` in the event. For open-loop steering by radius use `event("sine_steer", steering_input="CORNERING_RADIUS", cornering_radius_m=100)`. For a sustained turn use `turn_radius=100, turn_direction="LEFT"` on a cornering event. These demands have different meanings.

## Run a parameter sweep

This standalone example validates every row first. Calling `run_sweep()` starts the practices in order. The first failing run stops the loop. For car comparisons create a separate `Simulation` for each car.

```python
import math
from programs import event
from simulation import Simulation

plan = [
    (degrees, event("sine_steer", initial_speed=10, start_time=1, end_time=5,
                    cycle_length=2, amplitude=math.radians(degrees)))
    for degrees in (5, 10, 15)
]

def run_sweep():
    sim = Simulation(car="lotus_elise_sc", mu=1.0)
    results = []
    for degrees, test in plan:
        path, r = test.run(sim)
        print(degrees, path, r.get("event_end"), r.get("test_packets_missed"))
        if r["outcome"] != "complete" or r.get("event_end") != "duration" or not r.get("test_samples"):
            raise RuntimeError(f"Check {path} before continuing")
        results.append((degrees, path, r))
    return results
```

## CSV replay

Use [example_inputs.csv](example_inputs.csv) for direct controls. Use this format for feedback targets. Save as UTF-8, start at zero and supply at least two finite rows with strictly increasing times.

```csv
time_s,speed_kmh,steer_deg
0,36,0
1,36,0
1.25,36,15
3,36,15
3.25,36,0
5,36,0
```

Build it with `csv_program("inputs.csv", initial_speed=10, interpolation="linear")`. The **file** uses km/h and degrees. The **entry speed argument** uses m/s. The last timestamp sets the duration. Choose `linear` or `hold`. Gear and switches always use hold.

| Columns after `time_s` | Constraint |
| --- | --- |
| `steer_deg`, `yaw_rad_s`, `curvature_1_m` | At most one steering command or target |
| `speed_kmh` or `gas`, `brake` | Choose speed feedback or pedals. Insert a zero-pedal row when changing from gas to brake to avoid overlap during interpolation. |
| `clutch`, `handbrake` | 0–1. CSP clutch 1 means engaged. |
| `gear`, `drs`, `kers` | Forward gears 1–12 and binary 0/1 switches, subject to car support |

A steering-only CSV commands zero gas and brake during the test. Include `speed_kmh` to hold speed.

## Command line

Run these from Command Prompt. The four event files contain flat keyword arguments for `event()`. These checks do not launch AC.

```bat
robot.cmd events
robot.cmd event sine_steer example_sine.json --check
robot.cmd event braking_in_turn example_braking.json --check
robot.cmd event cornering_steer_release example_release.json --check
robot.cmd event braking_split_mue example_split.json --check
robot.cmd csv example_inputs.csv --check
```

Omit `--check` to run. For example, after `setup.cmd analysis`, this command starts one test and exports MAT and LD.

```bat
robot.cmd event sine_steer example_sine.json --car lotus_elise_sc --mu 1 --export mat --export ld --hz 100
```

Use `--visual` for the fuller presentation, `--dashboard` for the mode display and `--initial-speed` in m/s for CSV. `--hz` only sets the LD rate.

| Interface | Input shape |
| --- | --- |
| Python or CLI event | Flat keyword arguments for one ID. Extract one object from the catalog. |
| [CM Batch JSON](CM_MODE.md#queue-a-batch) | List of objects with `id`, `params`, optional `robot`, `car` and run options. Embed file contents in CM batch fields. |
| CLI presets | `robot.cmd list` shows names. `robot.cmd auto ramp --speed 40` uses km/h. `robot.cmd batch handling_matrix.json` takes [preset rows](handling_matrix.json) with flat overrides using [preset units](presets.json). |

[Python reference](API_REFERENCE.md) · [Live observer and exports](API_REFERENCE.md#observe-and-export) · [Recovery](STUDIO.md#recover-an-interrupted-run)
