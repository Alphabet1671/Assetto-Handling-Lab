# Handling Lab 0.2 · Driving robot and analysis

Use this guide after [installation](INSTALL.md). All runs use Content Manager, one offline car and the Flat Test Ground. Run commands from the extracted Windows package. Hold **F9** to abort a running maneuver. Keep the Windows desktop available.

## First test

```powershell
.\setup.cmd analysis
.\robot.cmd events
.\robot.cmd event sine_steer example_sine.json --check
.\robot.cmd event sine_steer example_sine.json --export mat --export ld
.\robot.cmd csv example_inputs.csv --interpolation linear --export mf4
```

Each launch makes a fresh practice. Use `--car` with an installed car folder name, `--mu` for a uniform surface factor, `--visual` for normal rendering or `--dashboard` for the optional mode. The default profile uses a muted 960 × 540 window. A uniform `--mu` persists on the track. Split grip lasts one run. The controller stops the car after the test. Keep the JSON summary, control CSV and ACbin together.

```python
from programs import PARAMETERS, event, run_event, run_csv
from simulation import Simulation

print(PARAMETERS["sine_steer"])
sim = Simulation(car="lotus_elise_sc", mu=1.0)
plan = event("sine_steer", initial_speed=11.0, cycle_length=2.0,
             amplitude=0.35, start_time=0.5, end_time=4.5,
             robot={"speed_pid": (0.18, 0.085, 0.018)})
summary_path, result = plan.run(sim, exports=("mf4", "mat", "ld"), hz=100)
print(result["outcome"], result["test_packets_missed"])

run_event("braking_in_turn", simulation=sim, initial_speed=13.286,
          turn_radius=30, turn_direction="LEFT", steering_method="OPEN",
          brake_decel=-1.961, brake_duration=7, minimum_speed=2.5)
run_csv("example_inputs.csv", simulation=sim, initial_speed=0,
        interpolation="linear", exports="mat")
```

The calls above start three runs. `event(...)` and `csv_program(...)` only build plans. Loop over plans for a parameter sweep. The optional `observer(live,demand)` is synchronous. Reading `live["lua"]["FL.fy"]` inside it yields the latest available value. Avoid plotting and disk access there. `exports` run after session restoration. An export failure leaves the source recording in place.

## CSV programs

The first header must be `time_s`. Use at least two finite rows, start at zero, then increase strictly. Every column must have a value at each timestamp. The last sample is issued before stopping. Linear interpolation is the default. `--interpolation hold` uses the preceding row. Gear, DRS and KERS always use a hold. Input changes faster than the control loop can be skipped. See [a runnable launch, steer and brake sequence](example_inputs.csv).

| Optional header | Meaning |
| --- | --- |
| `steer_deg` | Steering wheel degrees, positive left. Bounded by the car's measured lock |
| `gas`, `brake` | Direct fractions from 0 to 1. Insert a zero-pedal row before changing pedals with linear interpolation |
| `speed_kmh` | Longitudinal PID target. Omit gas and brake |
| `yaw_rad_s` or `curvature_1_m` | Positive left. Choose one lateral target or direct steer |
| `clutch` | AC engagement from 0 disconnected to 1 engaged. Supplying this column disables automatic clutch assistance during the program |
| `gear` | Positive integer gear requested by sequential shifts. The transmission can delay or refuse a shift |
| `handbrake` | Fraction from 0 to 1 |
| `drs`, `kers` | 0 or 1. Vehicle support is required |

Omitted direct axes are zero. Transmission and clutch default to automatic. The default CSV starts from rest. Use `--initial-speed 11` for a rolling start at 11 m/s. CSV time starts after the entry has settled. Gear changes from rest may take time. Simultaneous gas and brake, reverse, out-of-range commands, conflicting targets and arbitrary code in files are unsupported.

## Adams/Car parameter map

[The parameter catalog](event_parameters.json) lists the argument names found in all 37 Adams/Car 2024.2 DCP prototypes. Use `.\robot.cmd events` or `PARAMETERS[name]` for each list. The two learning-driver templates `driver` and `smart_driver` are excluded. The remaining 35 names select AC procedures or the explicitly limited reproductions below. The harness does not invoke Adams, evaluate Adams expressions or import a DCF, ESF or vehicle model. A matching key does not guarantee identical actuation, path, solver, controller gains or numeric results.

**Units**. DCP-style arguments here use seconds, meters, m/s, m/s², radians, rad/s, Hz and Hz/s. Convert degrees, g or km/h from an Adams GUI before calling. For example, `amplitude=0.35` means 20.05° at the handwheel. Pedal parameters are normalized fractions. Brake deceleration accepts either sign and uses the magnitude. Lateral acceleration uses magnitude with `turn_direction="LEFT"` or `"RIGHT"`. Use `turn_radius` with `initial_speed` or `lat_acc` / `lat_accel`. Supplying both speed and acceleration requires consistency within 2%.

**Initial conditions**. Every practice accelerates from the pits. `setup_method` may request DYNAMIC, STRAIGHT or SKID_PAD as applicable. The last two select the corresponding physical rolling entry in AC. Quasi-static initialization is unavailable. Speed, yaw and optional lateral acceleration must settle first. Dynamic turn variants ramp curvature over `entry_distance` and check `allow_error` and `settle_time`. A separately specified `lat_acc_end` or `lat_accel_end` is a settling criterion. Inconsistent conditions can time out. `step_size` controls the sampled reference at the first available 3 ms tick on or after each scheduled update. PID feedback runs each observed physics packet. It does not alter AC integration or telemetry rates.

**Actuation**. Use ROTATION for steering inputs. Torque and rack displacement are unavailable. OPEN commands the event's prescribed signal. MACHINE uses the applicable speed, straight-path or yaw controller. Relative speed mode with OPEN holds entry effort. Absolute mode coasts. A numeric `gear` requests a forward gear during entry. The default AUTO delegates shifts to CSP except where the event holds the entry gear. `accel_open_shift`, `crc_closed` and machine transmission control allow automatic shifts during the test. Actual clutch and gear behavior depends on the car. Compare requested inputs with readback.

| Event names | Procedure and limits |
| --- | --- |
| `step_steer`, `ramp_steer`, `sine_steer` | Delayed cubic step over `duration`, linear ramp or sine with `cycle_length`. Includes `initial_steer`. Ramp ends at the test duration, with an abort on excess lock |
| `impulse_steer`, `swept_steer` | Half-sine approximation over `duration`, or phase-continuous linear frequency sweep capped at `maximum_frequency` |
| `fish_hook`, `drift` | Two additive cubic transitions using three times, or a delayed steering step and throttle ramp. Fish-hook `final_steer` is the second increment. Drift prescribes commands and does not stabilize sideslip |
| `accel_open`, `accel_open_shift`, `brake_open` | Timed cubic pedal step. The first and third hold the entry gear by default. Braking stops at `minimum_speed` or the time limit |
| `accel_closed`, `brake_closed` | Speed PID follows a velocity ramp from `start_time` with acceleration feedforward. This approximates a longitudinal acceleration controller |
| `maintain_straight` | Straight-line preview and speed hold, independently selectable with `steer_method` and `long_method` |
| `crc_open`, `crc_closed` and both `_dyn` variants | Both track radius using speed divided by radius as the yaw target. Speed rises at `accel_rate` until `final_speed` or `abort_time`. Open holds entry gear by default. Closed permits shifts |
| `braking_in_turn` and `_dyn` | Hold entry steer or continue yaw feedback. Braking starts at 1 s or 0.1 s for dynamic entry. See [reference-like inputs](example_braking.json) |
| `power_off_straight`, `power_off_straight_clu` | Release throttle over the specified delay and duration with optional clutch disengagement |
| `power_off_cornering`, `power_off_cornering_clu` and both `_dyn` variants | Hold or regulate steering, release throttle, optionally disengage the clutch. The `power_off_cornering_eng` prototype instead requests a delayed deceleration and a minimum speed |
| `lift_off_turn_in` and `_dyn` | Add a steering ramp to the latched angle or hold constant while releasing throttle. Clutch control accepts STEP or CONSTANT |
| `braking_split_mue` | Provide `split_mu=[left,right]` alone. [Example](example_split.json). The temporary model changes the surface key of the existing left tiles. It steers along X=0 on entry, checks four grip values at launch and test entry and restores the model afterward. Monitor the four surfaceGrip channels in case a wheel crosses the boundary. End tests accept VELOCITY, DISTANCE, LON_ACCEL or TIME with <<, >> or ==, tolerance and filter duration |
| `iso_lane_change` | Preview steering follows a nominal 3.5 m double lane change. Supply `path_file` to follow your installed `driver_data.tbl/iso_lane_change.dcd` coordinates. No ISO compliance claim |
| `3d_road` | Flat XY projection only. Pass `3d_road_file` via a JSON key or `**dict`. The two-column path is distance ahead and offset left in meters. Optional `dcd_file` is time and speed for FILE control. MAINTAIN and LON_ACCEL are also available. Use increasing first coordinates and whitespace or comma-separated values without a header, or a two-column DCD DATA block |
| `vtd_adams` | Provide `steering_function`, `throttle_function`, `braking_function` and `gear_function` as lists of time/value pairs. Numerical input playback only. No external VTD connection |
| `embankment` | Replays a steering time/radian table, coasting, clutch step and absolute roll cutoff on the flat pad. It cannot reproduce bank geometry |
| `cornering_steer_release` and `_dyn` | Requires an explicit [virtual column](example_release.json). The controller integrates measured CSP steerTorque against the supplied inertia and viscous damping and sends the resulting angle. AC receives a handwheel angle and has no native zero-torque actuator. The example coefficients are illustrative and require calibration |

The nine existing presets remain available via `.\robot.cmd list` including `throttle_turn` and `skidpad`. For controller tuning pass `robot={...}`. [Program](programs.py) defines the defaults for speed and yaw PID triples, pedal limits, steering ratio, wheelbase, acceleration feedforward, settling tolerances, entry timeout, maximum speed and lateral g. Keep limits appropriate for the available stopping distance. `column_inertia` is in kg·m² and `column_damping` in N·m·s/rad assuming CSP steerTorque is in N·m.

## Recording and conversion

Keep **ACbin** for exact captured samples, source clocks and missing values. Use **MDF4** as the compressed standard interchange format. Both can feed the MAT and LD converters. None of the exporters calculate missing physics channels.

```powershell
$run = (Get-ChildItem .\runs\*.acbin | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
.\robot.cmd export "$run" mf4
.\robot.cmd export "$run" mat
.\robot.cmd export "$run" ld --hz 100
.\robot.cmd export "$run" lua
.\.mdf-env\Scripts\python.exe plot_run.py "$run" --save wheel_plot.png
```

Use `.\robot.cmd export runs\my_test.mf4 ld` to convert an existing Handling Lab MDF4 directly. The converters refuse to overwrite files. Use a different basename when comparing conversions.

- **ACbin v2** uses ZIP Deflate and transposes full records into byte planes before compression. For N frames of width W, byte j of frame i is at offset `j*N+i`. Reassemble each row before decoding the signed int64 nanosecond clock and little-endian struct in `schema.json`. The reader also accepts row-oriented v1. The archive contains eight streams. Preserve the separate JSON for configuration and quality checks.
- **MDF 4.10** stores each source in its own compressed acquisition group. Field names use `source.field`. The reader expects groups generated by Handling Lab. Other MDF layouts are outside its scope.
- **MAT v5** is compressed with [SciPy savemat](https://docs.scipy.org/doc/scipy/reference/generated/scipy.io.savemat.html). Each source struct has `elapsed_ns`, `names`, `units` and a samples-by-channels numeric matrix `data`. Text is stored separately in `text_names` and `text`. In MATLAB use `plot_run("runs/my_test.mat")`. For a specific wheel use `s=load("runs/my_test.mat","lua")` then `plot(double(s.lua.elapsed_ns)*1e-9,s.lua.data(:,strcmp(s.lua.names,'FL.fy')))`.
- **MoTeC LD** is an experimental view for i2. Open the LD directly if supported by your edition and [MoTeC licence](https://www.motec.com.au/products/I2). The converter uses the overlapping dynamic time range, previous-sample hold and float32 at an integer 1–1000 Hz. The default is 100 Hz. It never interpolates between values. Increasing the rate cannot recover lost packets. Names are shortened to 31 characters with collision handling. The LD JSON maps every name and identifies text or entirely non-finite fields omitted from the view. Mixed missing values remain NaN. Large integers may lose precision. The [independent LD reader](https://github.com/gotzl/ldparser) was used for validation. Actual i2 compatibility still needs confirmation. No entitlement is added.
- **CSV** exports one original ACbin source at its acquisition times. The small control CSV written automatically is for test windows and command comparison. It is separate from the full archive.

```python
from logtools import streams
from matplotlib import pyplot as plt

source, ns, values = next(group for group in streams("runs/my_test.acbin")
                          if group[0] == "lua")
plt.plot(ns*1e-9, values["FL.fy"])
plt.xlabel("Acquisition time (s)")
plt.ylabel("Front-left Fy (N)")
plt.show()
```

### Native channels and quality

| Request | Native fields in this installation |
| --- | --- |
| Longitudinal and lateral forces, vertical load, self-aligning moment | `lua.FL.fx`, `lua.FL.fy`, `lua.FL.load`, `lua.FL.mz`. Replace FL with FR, RL or RR. Load is the reported normal load. Preserve AC signs |
| Slip and suspension | `lua.FL.slipRatio`, `lua.FL.slipAngle`, `lua.FL.suspensionTravel`, `lua.FL.extendedDamperTravel`. Extended values depend on the vehicle |
| Aero | `lua.wings.count`, `lua.wing.0.cl`, `lua.wing.0.cd`, `lua.car.aeroLiftFront` and `lua.car.aeroLiftRear` are native outputs. Coefficients are not newtons |
| Body motion | `car.accG.x`, `car.accG.y`, `car.accG.z`, `car.localAngularVelocity.y`, `physics.roll` and other motion signals retain source coordinates |
| Unavailable | No synthetic tire Mx/My, six-component body loads or downforce in newtons. A brake or drivetrain torque is not a tire contact moment |

The 2,557 recorded fields on this build include repeated signals, identifiers, command channels, fixed-capacity array slots and text. See [source limits](README.md) for the Lua and Python array caps. Some native fields may be constant, NaN, zero or -1 when unsupported. The harness does not expose internal solver state. No inferred physical values are substituted. Original input fractions and raw signs remain unchanged.

Read the JSON `outcome`, `test_packets_missed`, `max_gap_ms` and each stream's `missed` count before analysis. New program summaries report the stopping condition in `event_end` and the first and last test input timestamps in `test_window_ns`. A completed event can reach its time limit before a target. Check actual speed, radius or endpoint. For plotting the test only, use the `phase=test` row range in the control CSV and matching `input` acquisition timestamps. Lua and Python update near graphics cadence. AC physics runs independently. Each timestamp records local acquisition. The solver snapshots can differ between sources.

### Reliability

There have been intermittent startup crashes on CSP 0.3.1. During startup only, a fresh completed CSP ZIP, an unhandled-exception marker, matching report name, live run PID and verified AC executable are required before closing the crashed process. The robot restores the previous session, then requests one fresh practice through CM. It never sends the report. The underlying CSP fault remains unresolved. If startup fails again or the evidence is incomplete, inspect the simulator and [recovery instructions](INSTALL.md). Test timing remains subject to Windows scheduling.
