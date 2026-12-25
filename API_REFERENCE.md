# Handling Lab Python reference

[Plan and run](PROGRAMS.md) · [Event IDs](#event-ids) · [Parameter lookup](#parameter-lookup) · [Robot tuning](#robot-tuning) · [Observe and export](#observe-and-export) · [Results and failures](#results-and-failures)

## Call boundaries

| Call | Behavior |
| --- | --- |
| `programs.event(name, *, robot=None, path_file=None, split_mu=None, cornering_radius_m=None, **options)` | Build a validated `Program` offline. Supply a flat dictionary of event options. |
| `programs.csv_program(path, *, initial_speed=0., interpolation="linear", robot=None)` | Read and validate [timed CSV](PROGRAMS.md#csv-replay) offline. |
| `simulation.Simulation(car="lotus_elise_sc", mu=None, minimal=True, dashboard=False)` | Define an offline single-car CM practice. No launch until the run call. |
| `program.run(simulation=None, observer=None, *, exports=(), hz=100)` | Launch through CM, drive, stop, save, then convert. Returns `(summary_path, result)`. Use this method for event and CSV programs so the correct controller is selected. |
| `programs.run_event(name, *, simulation=None, observer=None, exports=(), hz=100, **kwargs)` | Build and run one event immediately. |
| `programs.run_csv(path, *, simulation=None, observer=None, exports=(), hz=100, **kwargs)` | Build and run one CSV immediately. |

Use installed car folder IDs. `minimal=True` requests a 960 × 540 window. `dashboard=True` requires the matching custom mode. Keep Steam and the Windows desktop available. Always launch through Content Manager.

**Grip persists for Python runs.** The factor scales the road surface. Measured tire grip also depends on the car and conditions. `mu=None` uses the current single-surface factor. An explicit `mu` writes a value from 0.001 to 5 to the ground before loading. Read `ground.read_mu()` before a sweep if you need to restore it later. After the practice closes, `ground.set_mu(previous)` restores the saved value. Split braking takes `split_mu=(left, right)` on the event with `Simulation(mu=None)`.

## Event IDs

For the complete multi-car benchmark, use the [objective suite](OBJECTIVE.md). It composes existing programs in Python and adds no GUI maneuver.

Each ID below selects one entry in [api_examples.json](api_examples.json). Pass its object to `event(name, **args)`. The `csv` entry goes to `csv_program(**args)`. The catalog covers 36 events and one replay. The [CM menu](cm_maneuvers.py) groups several IDs under one choice. `driver` and `smart_driver` are unsupported. No Adams installation is needed.

### Steering and straight tests

| Goal | ID | Main controls |
| --- | --- | --- |
| Sinusoid | `sine_steer` | `amplitude`, `cycle_length=1/frequency_hz`. Set `end_time = start_time + cycles * cycle_length`. |
| Ramp | `ramp_steer` | Signed `ramp` in rad/s. Optional positive `ramp_limit` caps the magnitude of the change. |
| Step | `step_steer` | `initial_steer` to `final_steer` over `duration`. `step_shape` is SMOOTH or LINEAR. |
| Frequency sweep | `swept_steer` | `maximum_steer`, `initial_frequency`, `maximum_frequency` in Hz and `frequency_rate` in Hz/s. Hold the maximum frequency after reaching it. |
| Half-sine pulse | `impulse_steer` | `maximum_steer` and positive `duration`. |
| Reversal | `fish_hook` | Blend in `initial_steer` then add `final_steer` as a signed change. Require `0 < transition_time1 <= transition_time2 < transition_time3`. The test disengages the clutch and coasts. |
| Throttle, hold entry gear | `accel_open` | `final_throttle` over `step_duration`. AUTO resolves to the entry gear. |
| Throttle, allow shifts | `accel_open_shift` | Same pedal input with automatic shifts during the test. |
| Target acceleration | `accel_closed` | `acceleration` in m/s². `trans_method="OPEN"` needs an explicit gear. |
| Brake pedal | `brake_open` | `final_brake`, `step_duration`, `minimum_speed`. AUTO holds the entry gear. |
| Target deceleration | `brake_closed` | `deceleration` in m/s², e.g. −2, and `minimum_speed`. |
| Straight lift | `power_off_straight`, `power_off_straight_clu` | `throttle_delay` and `throttle_duration`. The clutch variant adds `clutch_delay` and `clutch_duration`. |
| Straight tracking | `maintain_straight` | `steer_method` and `long_method` independently select MACHINE or OPEN. For open steering use `steer_input` and `steer_mode`. |
| Split grip | `braking_split_mue` | Required `split_mu`. Use `brake_start`, `brake_final` and `brake_duration` for pedal onset, fraction and rise time. See [split conditions](#split-conditions). |

### Cornering tests

For paired IDs the first applies full curvature on entry. The second ramps curvature across `entry_distance` and checks lateral acceleration before the test. The suffix `_dyn` changes entry behavior. Choose the test-phase steering method separately where offered.

| Goal | ID | Main controls |
| --- | --- | --- |
| Braking | `braking_in_turn`, `braking_in_turn_dyn` | Target `brake_decel` or use `final_brake` **and** `step_duration` for pedal control. `brake_duration` is the test length here. `start_time` defaults to 1 s direct or 0.1 s progressive. |
| Throttle | `throttle_in_turn` | Supply `start_time`, `final_throttle` and `step_duration`, or positive `acceleration` to replace the pedal ramp. For progressive entry include `entry_distance`, `allow_error` and `settle_time`. |
| Skidpad, hold entry gear by default | `crc_open`, `crc_open_dyn` | Track radius, ramp the speed target by `accel_rate` to `final_speed`, bounded by `abort_time`. |
| Skidpad, automatic shifts | `crc_closed`, `crc_closed_dyn` | Same yaw and speed feedback with automatic shifting. |
| Steering release | `cornering_steer_release`, `cornering_steer_release_dyn` | Supply both `robot={"column_inertia": 0.08, "column_damping": 1.5}` values. The virtual column integrates measured steering torque into an angle demand. |
| Cornering lift | `power_off_cornering`, `power_off_cornering_dyn` | `throttle_start_time`, `throttle_duration`, optional `pedal_shape` and `minimum_speed`. |
| Cornering lift with clutch | `power_off_cornering_clu`, `power_off_cornering_clu_dyn` | Add `clutch_delay` and `clutch_duration` to the release settings. |
| Target engine deceleration | `power_off_cornering_eng` | Set `entry_profile` to DIRECT or PROGRESSIVE. `brake_decel` changes the speed target after `start_time`. The controller can apply brakes. |
| Lift with turn-in ramp | `lift_off_turn_in`, `lift_off_turn_in_dyn` | Use `steering_method="OPEN"` for the prescribed ramp. Set `steering_control_type` to RAMP or CONSTANT, `start_time`, `ramp`, `throttle_delay`, `throttle_duration`. Set `clutch_control_type="STEP"` to use the clutch schedule. |

### Paths and custom inputs

| Goal | ID | Main controls |
| --- | --- | --- |
| Lane change | `iso_lane_change` | Built-in path or `path_file`. Finish at `distance - distance_error` or `abort_time`. |
| Planar path | `3d_road` | Required `3d_road_file`. Pass via `**{"3d_road_file": "example_path.txt"}` because identifiers cannot start with digits. `lateral_path_offset` shifts the path. |
| Drift input | `drift` | Ramp to `steer_value` from t=1 to 5 s. Add `throttle_ramp` per second to `initial_throttle` after 5 s. |
| Roll stop | `embankment` | Required `steering_function` pairs and positive `rollangle` in rad. The ground stays flat. |
| Four command tables | `vtd_adams` | Supply `steering_function`, `throttle_function`, `braking_function` and `gear_function`, each a list of [time in s, value] pairs. Use radians, gas and brake fractions, and integer gears respectively. |
| Timed file | `csv` | [CSV columns and exclusivity rules](PROGRAMS.md#csv-replay). |

Python file arguments are local paths. [example_path.txt](example_path.txt) uses headerless forward-distance and lateral-offset pairs in metres. Use two or more finite rows with increasing first values. Separate columns with commas or whitespace. For `3d_road`, `speed_control_method` is MAINTAIN, LON_ACCEL with `acceleration_target`, or FILE with `dcd_file` containing time in seconds and speed in m/s. No elevation is generated.

## Parameter lookup

For the exact accepted fields of one ID, inspect the installed version offline. This snippet lists base and extra options, choices and the **resolved** example. `DEFAULTS` alone misses per-event overrides and computed fields.

```python
import json
from pathlib import Path
import programs as p

name = "braking_in_turn_dyn"
args = json.loads(Path("api_examples.json").read_text(encoding="utf-8"))[name]
keys = set(p.PARAMETERS[name]) | p.OPTIONAL.get(name, set())
print(sorted(keys))
print({k: p.CHOICES[k] for k in sorted(keys) if k in p.CHOICES})
program = p.event(name, **args)
print(program.params, program.curves, program.duration_s)
```

[Base event keys](event_parameters.json) exclude the special arguments `robot`, `path_file`, `split_mu` and `cornering_radius_m`. Use only applicable options. The example values are starting points. To inspect the defaults, build with only the required fields and inspect the returned program. The catalog supplies all required fields. A valid combination can still produce the wrong test. For instance, a ramp needs `end_time > start_time` to develop any steering change.

### Units and defaults

| Input | Meaning and constraints |
| --- | --- |
| `initial_speed` | Normally 11 m/s for events, 0 for CSV. Require 0 ≤ speed < `max_kmh / 3.6`. Turns require positive speed and entry lateral acceleration below `max_g × 9.81`. |
| `gear` | AUTO or an integer 1–12 supported by the car. Some events resolve AUTO to HOLD internally. |
| `step_size` | Default and minimum 0.003 s. Schedules waveform updates against incoming packets. It does not set the physics rate. |
| `start_time`, `end_time`, `abort_time` | Seconds from test start. Common defaults are 1, 5 and 8 s respectively. Inspect `program.duration_s` for the actual cap. `duration` and `step_duration` are transition lengths. |
| `trigger_delay`, `trigger_distance` | Additional stable seconds or minimum approach metres. If supplied together both must be satisfied. Distance requires nonzero entry speed. |
| `stop_distance`, `stop_below`, `stop_above` | At most one additional stop. Positive test distance in m or speed in m/s. These triggers and stops exclude CSV and split braking. |
| `speed_method`, `speed_mode` | MACHINE holds speed. With OPEN, RELATIVE holds the entry pedal and ABSOLUTE coasts. |
| `steering_method` | In applicable turns OPEN holds the entry angle and MACHINE regulates yaw. On a straight MACHINE follows a path. |
| `steering_input` | ROTATION uses handwheel radians and rad/s. CORNERING_RADIUS needs OPEN steering and signed `cornering_radius_m` (+ left, − right). Use `steer_input` for maintain straight and `steering_input2` for split grip. |
| `turn_radius`, `turn_direction` | Positive metres and LEFT or RIGHT, normally 30 m LEFT. Omit lateral acceleration to compute speed²/radius. If supplied, `lat_acc` or `lat_accel` must agree in magnitude within 2%. Without explicit speed the solver derives it from the acceleration and radius. |
| Progressive entry | Normally `entry_distance=10` m, `allow_error=0.4` m/s² and `settle_time=0.75` s. `lat_acc_end` or `lat_accel_end` sets the final entry check where supported. |
| Pedals and shapes | Fractions 0–1. `step_shape` and `pedal_shape` accept SMOOTH or LINEAR. Use negative values for requested deceleration in m/s², e.g. `brake_decel=-2`. |
| `setup_method` | DYNAMIC by default. STRAIGHT and SKID_PAD must match the event geometry. Split braking uses `static_setup` with DYNAMIC or STRAIGHT. |

A geometric radius is converted once to handwheel radians using `abs(steering_ratio) × atan(wheelbase_m / radius_m)`. It replaces angular amplitude and offset. A radius ramp reaches that angle at the end time and cannot also take `ramp_limit`. A scalar radius of zero is invalid. For embankment radius tables only, zero denotes straight ahead. Tire slip can change the achieved radius.

### Split conditions

Supply two factors in left/right order. Entry uses `steering_input1="ROTATION"` and tracks the boundary. `allowed_error1` is speed tolerance in m/s, `allowed_error2` is longitudinal acceleration tolerance in m/s². Test steering uses `steering_input2`, `steering_method` and `steering_mode`. The test ends when `end_condition` reaches `end_value` within `allowed_error3` for `filter_time` seconds, or at `abort_time`.

| Condition | Units for value and tolerance |
| --- | --- |
| VELOCITY | m/s |
| DISTANCE | m |
| TIME | s |
| LON_ACCEL | m/s² |

Use `end_operator` of `<<` for at or below, `>>` for at or above, or `==` for within tolerance.

## Robot tuning

Pass these fields in `robot={...}`. Keep the car's geometry and lock out of the plan. They are read again for every session.

| Field | Default | Function |
| --- | --- | --- |
| `speed_pid` | [0.18, 0.085, 0.018] | Speed error in m/s to signed pedal demand |
| `yaw_pid` | [120, 125, 4] | Yaw rate error in rad/s to handwheel degrees |
| `feedforward` | 0.085 | Multiplier on target acceleration in the speed loop |
| `throttle_limit`, `brake_limit` | 0.65 each | Speed controller bounds, each in (0, 1]. Direct pedal commands have their own 0–1 bounds. |
| `settle_s`, `timeout_s` | 0.75, 35 | Stable entry and approach timeout in seconds. Require 0 < settle < timeout. Event-specific entry settings can override settling. |
| `speed_tol_kmh`, `turn_tol` | 1, 0.06 | Entry speed tolerance in km/h and fractional yaw tolerance |
| `max_kmh`, `max_g` | 100, 1.25 | Speed ceiling in km/h and lateral acceleration limit in g |
| `column_inertia`, `column_damping` | Unset | Required for steering release. Positive inertia in kg·m² and nonnegative damping in N·m·s/rad. |

Both PID triples are nonnegative `[P, I, D]`. The controller filters the derivative of the measurement and limits integral windup. For a tracking problem, inspect entry speed, saturation and timing first. Adjust one gain at a time and compare the same maneuver, car and surface.

## Observe and export

The synchronous `observer(live, demand)` runs after the current command is sent. Its return value is ignored. Read scalar values promptly. Blocking I/O, plotting or an exception in the callback can interrupt the run. This example defines a callback for `test.run(sim, observer=observe)`.

```python
from collections import deque

samples = deque(maxlen=5000)

def observe(live, demand):
    if demand.phase == "test":
        car = live["car"]
        samples.append((demand.t, car["speedKmh"], demand.steer, demand.brake))
```

`demand.t` is test time in seconds. `demand.phase` includes entry, test and stop. `steer` is handwheel degrees, `gas` and `brake` are fractions, `target` is m/s or None for direct pedal control. Live sources include `car`, `lua`, `physics`, `graphics`, `static`, `public` and `python`. The recorder also stores `input`. The sample read by the controller precedes the command's effect.

For automatic conversion use `test.run(sim, exports=("ld", "mf4", "mat"), hz=100)` **instead of** a separate call to `test.run`. For an existing capture, use this function to convert without rerunning. Install dependencies with `setup.cmd analysis`. Sample rate applies only to LD and must be an integer 1–1000.

```python
from pathlib import Path
from logtools import export
from recorder import export_csv, read_frames

def convert_summary(summary_path):
    archive = Path(summary_path).with_suffix(".acbin")
    stamp_ns, car = next(read_frames(archive, "car"))
    print(stamp_ns, car["speedKmh"])
    return export(archive, "ld", hz=100), export_csv(archive, "lua")
```

Use `logtools.streams(archive)` in the analysis environment for arrays grouped by source and acquisition time. Join on timestamps. Leave unavailable physics fields absent. See [format details](STUDIO.md).

## Results and failures

`summary_path` is a `Path` to the JSON file in `runs`. Its siblings are the compact `.csv` trace and original `.acbin`. `result` is the summary dictionary. Use `.get()` for conditional fields.

| Decision | Fields to inspect |
| --- | --- |
| Did the intended test run? | `car`, `track`, `config`, `surface_mu`, `wheel_surface_factors`, `assists`, `outcome`, `event_end` |
| Which samples count? | `test_window_ns` for the acquisition interval or `phase == "test"` in the compact CSV. Use the CSV column `test_s` as the time axis after filtering. |
| Is the comparison usable? | `entry_kmh`, `end_kmh`, `test_samples`, `test_packets_missed`, `max_gap_ms`, `streams[source]["missed"]` and `speed_rmse_kmh` when speed control is active |
| What was the response? | `peak_abs_ay_g`, `peak_abs_yaw_rad_s` and the source channels for the requested analysis |

- **Construction failure** — check ID, flat option names, units, mutually exclusive settings and input files. Invalid options usually raise `ValueError` or `TypeError`. Unsupported drivers raise `NotImplementedError`.
- **Entry timeout or vehicle limit** — inspect speed, grip, radius, available space and car data. Avoid automatically increasing safety limits or retrying an operator abort.
- **Runtime failure** — after capture begins, the recorder attempts to save partial files before re-raising. A startup failure can leave no recording. Check the newest matching summary and its outcome before using any data.
- **Export failure** — the raw recording may already be complete. Check the local analysis installation and existing destinations. Convert the saved archive separately. Existing output files can raise `FileExistsError`.
- **Interrupted session** — after AC closes and the worker exits, follow [recovery](STUDIO.md#recover-an-interrupted-run) before the next launch.
