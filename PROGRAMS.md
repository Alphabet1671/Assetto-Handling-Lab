# Automate a handling test

Run commands from the extracted Windows package in Command Prompt. Complete [setup](INSTALL.md) first. Every live route opens an offline practice through Content Manager. Use `--check` to validate an event or CSV without driving. A check cannot verify the loaded car's steering lock, CSP telemetry or achievable entry conditions.

## Command line

```bat
robot.cmd events
robot.cmd channels
robot.cmd event sine_steer example_sine.json --check
robot.cmd event braking_in_turn example_braking.json --check
robot.cmd event cornering_steer_release example_release.json --check
robot.cmd event braking_split_mue example_split.json --check
robot.cmd csv example_inputs.csv --check
```

`events` prints event IDs and parameter names. `channels` reports the available layouts, field counts and sizes using the local SDKs. To run a test after validation, omit `--check`. These examples start separate practices.

```bat
robot.cmd event sine_steer example_sine.json --car lotus_elise_sc --mu 1 --export mat --export ld --hz 100
robot.cmd csv example_inputs.csv --initial-speed 0 --interpolation linear --dashboard
```

The first command needs `setup.cmd analysis`. Repeat `--export` for multiple formats. `--hz` affects only LD output. CLI runs use a small rendering window by default. Add `--visual` to retain the fuller presentation. Hold F9 to abort.

## Python

Import the modules from the package root. Constructing a program validates its arguments. Calling `run` launches the practice, waits for completion and returns the summary path and result dictionary.

```python
from programs import event
from simulation import Simulation

test = event(
    "sine_steer",
    initial_speed=10.0,
    start_time=1.0,
    end_time=5.0,
    steering_input="ROTATION",
    amplitude=0.25,
    cycle_length=2.0,
    speed_method="MACHINE",
    robot={"speed_pid": [0.18, 0.085, 0.018]},
)
sim = Simulation(car="lotus_elise_sc", mu=1.0, minimal=True, dashboard=True)
summary, result = test.run(sim)
print(summary, result["outcome"], result.get("test_packets_missed"))
```

Use `programs.run_event(name, simulation=sim, **parameters)` for a single call. For CSV use `programs.csv_program(path, initial_speed=0, interpolation="linear")` or `programs.run_csv(path, simulation=sim)`. The run methods accept `exports=("mf4", "mat", "ld")` and `hz=100`.

### Parameter reference

Event JSON files contain the keyword arguments passed to `event`. Event speeds use **m/s**, steering wheel angles **radians**, angular rates **rad/s**, lengths **metres**, accelerations **m/s²** and times **seconds**. Names with an explicit unit suffix take that unit. Controls expressed as fractions run from 0 to 1.

| Task | Where to look |
| --- | --- |
| Identify the API variant for a CM choice | [Menu and routing table](cm_maneuvers.py). A progressive brake-in-turn uses `braking_in_turn_dyn`. The CM menu groups variants under one name. |
| Find base event fields | [Event parameter list](event_parameters.json) or `programs.PARAMETERS` |
| Check accepted choices, extra fields and defaults | `CHOICES`, `OPTIONAL`, `DEFAULTS` and `event()` in [programs.py](programs.py) |
| Check controller settings | `Program` in [programs.py](programs.py) and the [batch model](studio_model.py) |
| Inspect built-in examples | [Sine](example_sine.json), [braking in turn](example_braking.json), [steering release](example_release.json), [split braking](example_split.json) |

- Use `speed_method="MACHINE"` for feedback and `"OPEN"` for a prescribed longitudinal mode where supported. The speed loop commands pedals and the yaw loop commands steering. `speed_pid` and `yaw_pid` each take proportional, integral and derivative gains in that order.
- For a geometric sine input, use `steering_input="CORNERING_RADIUS", cornering_radius_m=100`. The loaded car resolves the angle. Do not supply an angle amplitude as a second demand.
- For a triggered test, use `trigger_delay` or `trigger_distance`. Optional stops include `stop_below`, `stop_above` and `stop_distance` on supported events. `step_size` must be at least 0.003 s. It schedules commands against arriving packets and cannot change AC's physics rate.
- A single road factor `mu` accepts 0.001 through 5. It scales the AC surface. It is not a measured tire friction coefficient. For split braking use `split_mu=[0.55, 1.0]` in the event and omit the simulation's `mu`.
- `iso_lane_change` accepts an optional `path_file`. `3d_road` uses `3d_road_file` and can use a `dcd_file` for speed targets. Supply increasing numeric pairs separated by commas or whitespace. Paths describe forward distance and lateral displacement on the plane.
- The controller implements AC-specific test programs. It does not execute Adams solver files or provide the Adams learning driver. The `driver` and `smart_driver` entries are explicitly unavailable.

## CSV replay

Start from [example_inputs.csv](example_inputs.csv). Save UTF-8 comma-separated data with unique headers, at least two numeric rows and strictly increasing times beginning at zero. The last time defines the program duration.

```csv
time_s,steer_deg,gas,brake
0,0,0,0
1,0,0.3,0
2,12,0.3,0
3,0,0,0
4,0,0,0.2
5,0,0,0
```

| Columns after `time_s` | Rule |
| --- | --- |
| `steer_deg`, `yaw_rad_s`, `curvature_1_m` | Choose one steering command or target. |
| `gas`, `brake` | Fractions from 0 to 1. Insert a zero-pedal row between gas and braking so interpolation cannot overlap them. |
| `speed_kmh` | Speed target for feedback control. Omit gas and brake when using it. |
| `clutch`, `handbrake` | Fractions from 0 to 1. |
| `gear`, `drs`, `kers` | Forward gear 1–12 or binary 0/1 switches, subject to vehicle support. |

Choose `linear` for interpolation or `hold` for sampled commands. The CSV header determines units even when the file is selected in CM. CLI `--initial-speed` is in m/s.

## Batch interfaces

Use the [CM batch example](CM_MODE.md#queue-a-batch) for mixed API events and per-row exports. A Python loop over programs can inspect each result before scheduling the next run.

The CLI also includes a preset runner. `robot.cmd list` shows preset names and `robot.cmd auto ramp --speed 40` runs one preset. `robot.cmd batch handling_matrix.json` runs the bundled [preset matrix](handling_matrix.json). This command takes rows keyed by `preset` with flat overrides such as `speed_kmh`, separate from the CM `id` and `params` format. See [presets.json](presets.json) for defaults and field units.

For offline conversion and plotting, see [Recordings and exports](STUDIO.md).
