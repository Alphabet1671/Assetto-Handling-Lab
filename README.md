# Handling Lab for Assetto Corsa

[Download the Windows package, track or dashboard](https://github.com/Alphabet1671/Assetto-Handling-Lab/releases/latest) · [Installation](INSTALL.md) · [GPL v2](LICENSE)

**[Robot API, CSV playback and analysis guide](PROGRAMS.md)** covers the Adams/Car event names, control options, native channel availability, example plots and conversions to MoTeC LD, MATLAB MAT and ASAM MDF4. Try `.\robot.cmd events` for the catalog.

Reproduce steering and pedal maneuvers, compare cars and log all eight telemetry streams on a flat 2 km square. Use **Content Manager** and **Custom Shaders Patch** in offline practice. Automatic tests require 64-bit Windows Python 3.11 or newer. No Adams installation or virtual wheel is required.

![Flat Test Ground layout](assets/flat_test_ground/ui/preview.png)

The original project and generated track are licensed under [GNU GPL version 2 only](LICENSE). See [NOTICE.md](NOTICE.md) for third-party software and validation limits.

**First use** — Extract the entire Windows package to a writable folder, read [INSTALL.md](INSTALL.md), then run **setup.cmd**. Keep that folder. The optional Handling Lab mode is also available in Content Manager's Drive mode selector. This independent project is unaffiliated with the game and launcher developers.

## Choose how to drive

| Goal | Command | Driver and output |
| --- | --- | --- |
| Drive manually | `.\robot.cmd cm` | Open the CM preset, select a car and press Go. Live dashboard only. |
| Watch a robotic run | `.\robot.cmd auto ramp --dashboard` | Automatic control, live dashboard and all logs |
| Run a test matrix | `.\robot.cmd batch handling_matrix.json` | Automatic control, per-run logs and batch summary |

The first two options use the optional mode installed by double-click setup. If CM was open during installation, restart it so the mode list refreshes. You can also select **Drive → Handling Lab → Flat Test Ground 2 km** manually. Loading the included preset can change the current Quick Drive selections. The HUD shows speed, signed steering and yaw rate, lateral and longitudinal acceleration, front-left road factor and distance to the nearest edge. The outside ring represents 1 g. The dot clamps at the ring. Peak absolute lateral g updates above 5 km/h and resets below 1 km/h. The warning changes color within 80 m of the edge. No external service runs in the background.

## Run unattended

Sign into Steam, close any existing AC session and keep the Windows desktop available. Double-click **robot.cmd** and enter a test name, or run the following commands from this folder in PowerShell. The first two commands inspect the setup. Each automatic run starts a fresh practice through Content Manager, waits for a drivable car, measures the steering lock, executes the maneuver, stops and closes its practice. There is no Drive click or Insert key. Hold **F9** to abort.

```powershell
.\robot.cmd list
.\robot.cmd channels
.\robot.cmd auto ramp --speed 40 --rate 15 --amplitude 40 --mu 1
.\robot.cmd auto sine --frequency 0.5 --amplitude 20 --mu 0.75
.\robot.cmd auto brake_turn --radius 30 --pedal 0.25 --mu 1
.\robot.cmd auto throttle_turn --visual
.\robot.cmd batch handling_matrix.json
```

The default Lotus Elise SC uses CSP automatic clutch and shifting. Use **--car** with a local car folder ID. Check the car's setup, steering ratio and PID tuning before comparing cars. A fresh practice resets initial conditions for each case. An invalid run stays on disk with its failure reason. Batch mode retries a timing gap or stale telemetry once in a new practice. Other faults stop the sequence. Every launch goes through Content Manager. Set **AC_CONTENT_MANAGER** to the full path of Content Manager.exe if you move it.

This is unattended real-time AC. The default robot profile opens a 960 × 540 window, mutes audio, hides the UI and reduces shadows and smoke. Textures and post-processing stay enabled so the cockpit, asphalt and painted markings remain visible. **--visual** uses your normal video settings. On this installation, 640 × 360 crashed during CSP startup in two trials. Avoid heavy concurrent work and check packet loss before using a result. Neither mode guarantees a deterministic 3 ms control cycle.

## Flat ground and friction

For manual driving use **Content Manager → Drive → Practice** and select **Flat Test Ground 2 km** with **Optimal** grip. The single-car start is at the center of the 2,000 × 2,000 m level surface. White crosses mark 100 m intervals and the two blue circles have 30 m radii. The robot aborts 80 m before the edge. It does not follow painted lines. The 80,000 collision triangles have uniform elevation and one ROAD material.

```powershell
.\robot.cmd mu
.\robot.cmd mu --mu 0.75
.\robot.cmd mu --mu 1
```

Change grip while AC is closed. A value set with **--mu** persists on this map for later GUI and automatic drives. A blank setting retains the current value. The example matrix finishes at 1.00. The setting is the AC surface friction multiplier. Tire behavior, load, temperature and slip determine the realized force. Robot practice requests 100% session grip and zero wind. Check **wheel_surface_factors** in each summary against the requested factor.

## Telemetry and analysis

Each run creates three files with the same timestamp under **runs**.

- **.json** records completion, requested parameters, actual lock, active assists, CSP version, surface factors, per-source sample and gap counts, and test metrics.
- **.csv** is the compact control trace. Select **phase = test** for measurement. A positive command is left in degrees. AC steer readback is normalized and positive right. A row reads the prior vehicle response before writing the new command. The stop phase lies outside the test.
- **.acbin** is a ZIP archive of source frames and a self-contained **schema.json**. Each record starts with a signed little-endian 64-bit acquisition timestamp in nanoseconds relative to capture start. The schema specifies the remaining Python struct format and channel order. Samples are kept in memory during control and compressed after stopping.

| Source | Contents |
| --- | --- |
| car | CSP Custom AI v0 car, drivetrain and four wheels, nominal 333 Hz |
| input | Exact 72-byte CSP commands sent during the loop |
| physics | Full AC 1.16.4 native physics layout, nominal 333 Hz |
| static | Vehicle, setup and session metadata including player names |
| graphics | AC position, tire compound, lap timing, wind and track grip |
| public | CSP public car state |
| lua | SDK car, wheel, physics, wing and simulation fields including wheel forces, moments, torques and temperatures |
| python | All 73 installed acsys.CS identifiers with per-wheel vectors and three aerodynamic queries |

The Lua and Python apps run at graphics cadence. Data sources have independent clocks and are not resampled. **packet** is source-specific. Python stores each result's **count** and up to four numeric elements, with -1 for a failed call and NaN for unused entries. Lua uses NaN for missing numeric fields. The game can return zero or -1 for unsupported channels, such as drive torque on vehicles without extended physics. Array slots, repeated signals and metadata count toward the displayed column totals. They are not independent physical measurements. Lua limits are 32 wings, 32 gear ratios, 16 splits per array and 256 script inputs. The exported numeric state excludes arbitrary functions, private solver variables and other mods' private data.

Use **outcome = complete** as the first screen. Inspect **max_gap_ms** during the test and **streams** over the full run. The recorder keeps observed samples and reports skipped packet IDs. It never synthesizes missing frames. Compare steering and pedal readback to the previous command. The skidpad radius estimate uses speed divided by yaw rate and is sensitive to sideslip. Fit X/Z positions for a geometric radius.

```powershell
$run = (Get-ChildItem .\runs\*.acbin | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
.\robot.cmd export "$run" car
.\robot.cmd export "$run" lua
.\robot.cmd export "$run" mf4
.\robot.cmd export "$run" mat
.\robot.cmd export "$run" ld --hz 100
```

Exports refuse to overwrite existing files. Install the converters with **setup.cmd analysis**. Version 2 ACbin records are transposed by byte position within each stream before ZIP compression. The reader handles both versions. Recordings and exported files can contain local player names. Keep them private.

Each batch creates a **matrix_*.json** index alongside the individual results. The index lists the successful attempt for each case, any retry, the per-wheel surface factors and timing gaps. Check that **completed** equals **planned**. A failed attempt is retained separately. **test_packets_missed** counts unobserved control packets between the first and last measurement rows. A skipped frame in another source is reported independently.

## Python API

```python
from dataclasses import replace
from simulation import Simulation
from run import presets
from recorder import read_frames

cfg = replace(presets()["sine"], hz=0.6, speed_kmh=40)
path, result = Simulation(mu=1.0).run(cfg)
for ns, wheel in read_frames(path.with_suffix(".acbin"), "car"):
    print(ns, wheel["FL.slipAngleDeg"])
    break
```

**Simulation.run** accepts a controller factory that takes a Config. A controller supplies **reason** and returns a Demand from **update(state, dt)** or **update_live(state, dt, live)**. Use **live["lua"]["FL.fy"]** for the latest lateral force or **live.data** and **live.times** for raw bytes and acquisition times. Only decode needed sources in time-critical code. An optional **observer(live, demand)** runs synchronously after each command. Keep disk I/O and plotting out of both callbacks.

The controller and maneuver waveforms live in **robot.py**, the session lifecycle in **session.py** and **simulation.py**, temporary settings in **staging.py**, control in **controls.py**, acquisition in **telemetry.py**, **channels.py** and **bridges.py**, and recording and export in **recorder.py** and **mdf_export.py**. Set per-case overrides using Config field names in a JSON list like **handling_matrix.json**.

## Presets and control

Edit **presets.json** before launch. Values in a named test override defaults. Copy an entry and specify its original `mode` to add another variant. Angles are steering wheel degrees, positive left. Set `direction` to -1 for right. Pedals are fractions from zero to one. The three PID gains are proportional, integral and derivative, in that order. Timing uses 0.003 seconds per AC physics packet. Gaps are preserved.

| Preset | Input during the test |
| --- | --- |
| ramp | Constant handwheel rate up to the amplitude, then hold |
| step | Linear rise over rise_s, then hold |
| sine | Fixed amplitude and frequency in Hz |
| sweep | Linear frequency sweep from hz to end_hz with continuous phase |
| brake_turn | Hold entry angle and ramp the signed pedal to a brake fraction |
| decel_turn | Hold entry angle and track a decreasing speed reference with pedal PID |
| throttle_turn | Hold entry angle and ramp to an absolute throttle fraction |
| lift_off | Hold entry angle and release throttle over rise_s |
| skidpad | Increase speed while the yaw-rate PID tracks speed divided by target radius |

The straight tests keep longitudinal speed control active with prescribed steering. Turn entry uses geometric steering feedforward based on wheelbase and steering ratio, plus yaw feedback. Both speed and yaw must stay in tolerance for the settle interval. The in-turn events then latch the wheel command. Direct pedal tests disable speed feedback. The optional skidpad exercise keeps both feedback loops active. It controls curvature and does not lock the vehicle to a particular circle center.

The speed loop outputs a signed pedal with derivative filtering, conditional integration and a slew limit. The speed PID takes m/s error. The yaw PID takes rad/s error and outputs degrees. The deceleration feedforward coefficient gives signed pedal change per m/s². Tune it for other vehicles. PID output limits apply to speed regulation. Direct pedal commands use their own explicit fractions. No route planner, tire-limit prediction or SmartDriver is involved.

## Recovery and legacy operation

Only the robot's practice temporarily enables CSP Custom AI, automatic start and extended track physics. The local Python and Lua exporters are staged for the run. Exit AC before attempting recovery. **.\robot.cmd restore** restores the recorded settings after an interrupted session. The runner retains backups if it detects conflicting changes. Keep **session-backup**, **session-history** and **robot-staging.json** private. Do not change settings or start other sessions while a test is running.

**.\robot.cmd start ramp** selects the older vJoy path and needs Drive followed by Insert. **launch** and **run** also use the legacy path. **auto** and **batch** use direct shared memory exclusively. The double-click prompt uses **auto**. The robot never starts AC directly or via the stock launcher.

Run **python -m unittest -v** after setup with AC closed. **build_ground.py** regenerates the track with Pillow and Windows fonts. Setup uses bundled assets. The developer-only **--install** option rebuilds the installed track in place. See [RELEASING.md](RELEASING.md) for packaging and [INSTALL.md](INSTALL.md) for updates, removal and recovery.

## Interface references

- [CSP Custom AI protocol](https://cup.acstuff.club/docs/csp/other-things/custom-ai)
- [Extended track physics](https://cup.acstuff.club/docs/csp/tracks/enabling-extended-physics)
- [AC shared memory reference](https://github.com/ac-custom-shaders-patch/acc-extension-apps/blob/master/apps/python/AccExtHelper/sim_info.py)
- [CSP Lua SDK](https://github.com/ac-custom-shaders-patch/acc-lua-sdk)
