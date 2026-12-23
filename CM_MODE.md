# Running tests in Content Manager

Open **Quick Drive** and choose the **Handling Lab** custom driving mode. Use **Flat Test Ground 2 km**, select a car and skin, and turn off automatic braking and stability control. Maximize the CM window if the last controls are clipped. The mode accepts one offline practice car. Leave the desktop available while AC loads and drives.

## Choose a plan

**Run** selects Single maneuver, Batch JSON or Manual practice. Manual practice leaves the car to you and skips the robot and its recorder. For automation, set the plan before pressing **Go**. Hold **F9** to stop a running test.

| Show | What to configure |
| --- | --- |
| Maneuver and exports | Test type, entry speed, waveform or pedal demand, timing and optional file formats |
| Session | Road friction factor, repetitions, small window and dashboard |
| Control methods | Which axes the robot regulates and which follow prescribed commands |
| Entry and exit | Stabilization, trigger delay or approach distance, stopping rules |
| Robot tuning | Speed and yaw PID gains in P, I, D order, tolerances and response settings |
| Limits and vehicle | Available operating limits and vehicle-specific control settings |

Fields change with the test and method. CM displays speeds in km/h, steering wheel angles in degrees, steering rates in degrees/s, times in seconds, distances in metres and acceleration in m/s². Pedal commands range from 0 to 1. A brake pedal value of 0.25 requests 25% pedal travel. A target deceleration uses a negative acceleration value.

## Select the maneuver

| Entry | Input or response to examine |
| --- | --- |
| Sine steer | Set amplitude and specify cycle length or frequency. |
| Ramp steer | Increase rotation at a fixed rate, optionally holding at a limit, or ramp to a geometric radius target. |
| Step steer | Transition to a target using a smooth or linear step. |
| Swept steer | Increase frequency at a fixed rate or reach the maximum at the end. |
| Impulse steer | Apply a half-sine pulse with a peak and duration. |
| Fish hook | Set the initial steering movement, reversal and three transition times. |
| Braking in turn | Choose target deceleration or brake pedal with a rise time. |
| Throttle in turn | Choose throttle pedal or target acceleration. |
| Lift-off in turn | Release the throttle, include the clutch, target engine deceleration or lift during turn-in. |
| Constant radius / skidpad | Increase speed in a turn with entry gear held or automatic shifts allowed. |
| Steering release in turn | Study a simulated steering column response with configurable inertia and damping. |
| Straight acceleration | Prescribe throttle with or without shifts, or target acceleration. |
| Straight braking | Prescribe the brake pedal or target deceleration. |
| Straight lift-off | Release the throttle with optional clutch action. |
| Split-grip braking | Specify separate left and right surface factors, braking and an end condition. |
| Maintain straight | Compare steering and longitudinal control methods on a straight approach. |
| ISO lane change | Follow the built-in path or supply distance and lateral offset pairs. |
| Drift | Apply a steering demand and throttle ramp. Sustained drift depends on the car. |
| Embankment | Replay steering on the flat ground with a roll-angle stop in radians. |
| 3D road | Follow a planar path with optional speed data. The ground stays flat. |
| VTD Adams | Replay steering, throttle, braking and gear tables locally. |
| CSV replay | Play timed inputs or controller targets from a [CSV file](PROGRAMS.md#csv-replay). |

### Steering input and radius

For open-loop steering, **Rotation** exposes a steering wheel angle or rate. **Cornering radius** replaces the angular amplitude with a signed radius. Positive means left and negative means right. A scalar radius must be nonzero. In an embankment radius table, zero denotes straight ahead.

At load time CSP supplies the selected car's wheelbase, steering ratio and steering lock. The robot computes the no-slip steering wheel angle in radians as `steering_ratio × atan(wheelbase_m / radius_m)`. For example, a 2.5 m wheelbase, 15:1 ratio and 100 m radius give about 21.5° at the wheel. The conversion sets the waveform amplitude. Actual path radius can differ because of tire slip. A radius ramp reaches its target at the end time. Targets beyond measured lock are rejected.

A **Turn radius** in a cornering test serves a different purpose. Enter a positive radius and choose the turn direction. The robot uses yaw feedback during entry. Where a lateral acceleration target is optional, leave it blank to use speed squared divided by radius, with speed in m/s. An explicit target must agree within 2%.

### When the test starts

**Direct** requests the full entry curvature immediately. **Progressive** increases curvature over the entry distance and checks lateral acceleration as well as speed and yaw. The default progressive settings use 10 m, 0.4 m/s² tolerance and 0.75 s stable time. Entry consumes time and space before the timed test starts.

For example, select **Braking in turn**, **Progressive**, a 30 m left turn and 36 km/h entry speed. Choose **Brake pedal**, 0.25 pedal, a 0.15 s rise time and a 0.1 s brake start. With the default trigger, braking begins 0.1 s after the stabilized test starts. Select **Target deceleration** to regulate speed reduction instead.

Under **Entry and exit**, the trigger can require additional stable time or a minimum approach distance. A distance trigger needs positive entry speed. An additional stop can end the test by travel or a speed threshold. CSV replay follows the file timeline and split-grip braking has its own conditions. The ground is finite, so allow room for acceleration, stabilization and stopping.

## Queue a batch

Save the following as a local UTF-8 file named `grip-study.json`. Choose **Batch JSON**, select the file, select the Lotus Elise SC in CM and press **Go**. These two practices change only the road factor.

```json
[
  {"id":"sine_steer","car":"lotus_elise_sc","mu":1.0,"params":{"initial_speed":10,"amplitude":0.25,"cycle_length":2,"start_time":1,"end_time":5}},
  {"id":"sine_steer","car":"lotus_elise_sc","mu":0.8,"params":{"initial_speed":10,"amplitude":0.25,"cycle_length":2,"start_time":1,"end_time":5}}
]
```

- Use [API names and units](PROGRAMS.md) inside `params`. Here 10 m/s is 36 km/h and 0.25 rad is about 14.3°. The CM display units apply only to the GUI.
- `car` is the installed folder ID and defaults to the CM selection. The first car must match CM. Later rows can change car. Geometry is read again for each practice.
- Optional row keys are `robot`, `minimal`, `dashboard`, `exports` and `hz`. For example, `"exports":["mat","csv.lua"]` overrides the GUI export choices for that row. Omit `mu` for split braking and set `params.split_mu` to a left/right pair.
- Put file **contents** in batch fields such as `params.csv` using escaped newlines. A batch cannot refer to arbitrary local files. The single-test file picker accepts a local path. Selected JSON and CSV files are limited to 16 MiB each.
- Repetitions repeat the whole list in order. The combined limit is 200 practices. The worker checks the plan before starting, launches each subsequent practice through CM and writes progress to `runs/batch_*.json` for multi-run plans.

## Pre-drive conflicts

CM has a shared pre-drive command. Setup refuses to replace someone else's command. If it is occupied, keep that command and use the [CLI or Python API](PROGRAMS.md) to run automated tests through CM. Alternatively, save the existing command, clear it in CM, close CM and repeat automatic setup if you want Handling Lab to own that slot.

The hook checks the selected mode before starting Python. The worker skips remote sessions, replays, other tracks and practices already managed by the controller. For a failed start, see [run diagnostics](STUDIO.md#diagnose-a-run).
