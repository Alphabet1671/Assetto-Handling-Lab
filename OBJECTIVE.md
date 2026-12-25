# Objective handling suite

Ask an agent to “run the full objective handling suite on these cars” with the models in the desired order. The [agent skill](.agents/skills/objective-handling/SKILL.md) maps that request to the commands below. The suite uses the [Python program API](PROGRAMS.md), one offline Content Manager practice at a time. Quick Drive and the GUI retain their usual recording and export choices.

## Three commands

Run from the installed Handling Lab root on 64-bit Windows with Python 3.11 or later. Complete [normal setup](INSTALL.md) once. For the suite, run `.\setup.cmd objective` once to install the MDF4 reader, scientific Python packages, Pillow and ReportLab in the project's analysis environment. This step does not install a MoTeC writer or launch AC. ReportLab uses Windows Segoe UI and Consolas.

Use installed car folder IDs from `content\cars`. The CLI displays each car's UI name when available. Names with spaces belong in the report, IDs belong on the command line. The first four arguments map to top left, top right, bottom left and bottom right. Additional groups of up to four continue in the same PDF. The examples use PowerShell.

**Validate offline.** This checks the selected folders, the full calibration plan, and template programs for every dynamic condition. Template amplitudes are never submitted to AC.

```powershell
$python = '.\.mdf-env\Scripts\python.exe'
$cars = 'ks_mazda_rx7_spirit_r','ks_bmw_m4','lotus_elise_sc','ks_porsche_991_carrera_s'
& $python -B -m objective plan @cars
```

**Drive or resume.** The runner includes validation, so a separate plan invocation is optional. Close AC, keep Steam and the interactive desktop available and allow hours for a multi-car study. Do not run two suites or use the GUI during the sweep.

```powershell
& $python -B -u -m objective run @cars --out runs\comparison
```

**Rebuild offline.** Only the ZIP, package and analysis dependencies are required. This command reads the original test index and recomputes the measurements. It does not require a running simulator, the original car folders, an exported table or any GUI action. Without `--pdf`, it replaces the adjacent `Objective_Handling.pdf`.

```powershell
& $python -B -m objective report runs\comparison\Raw_MDF4.zip --pdf runs\comparison\review.pdf
```

## Workflow and storage

1. The runner checks the installation, Content Manager and SDK channel layouts with the project doctor. It checks or creates a separate 12 km square pad, `hl_four_flat_12km`, with surface factor 1.00. This reuses the original ground generator. The normal 2 km pad is untouched. The extra pad stays installed for future studies. Existing content at that ID is never overwritten.
2. The Python API builds all steady programs in memory. It measures each car's steering lock, ratio and wheelbase in practice. After the steady stage, it builds and validates the complete dynamic list again with **measured** steering amplitudes and preset pedals. It omits uncalibrated conditions instead of extrapolating through steering lock.
3. Each practice starts with a fresh, single-car, offline Content Manager session. Speed, grip, track, input, telemetry and boundary guards remain active. The runner requires `complete`, `duration`, a nonempty test index and a matching car and pad. A successful end does not guarantee every measured window qualifies.
4. During execution, `.objective` inside the output directory holds a small study identity and verified MDF checkpoints. A per-practice temporary recorder file is converted after AC exits. There is no CSV control trace or MAT, LD or CSV export. The standard launcher retains its own restoration and conflict history separately.
5. The finished study directory contains **Objective_Handling.pdf** and **Raw_MDF4.zip**. Each ZIP member is a compressed MDF 4.10 recording of one completed practice. The outer ZIP uses ZIP64 for large studies. The runner checks member order and CRCs before removing the matching checkpoints. Allow space for both the checkpoints and ZIP during finalization. In the original four-car migration the 473-member archive occupied about 5.6 GB. Size depends on practice length and capture rate.
6. The PDF gives coverage and quality as well as curves. The console gives actual end conditions, entry speeds, missed packets, worst gaps, accepted counts and paths. Report gaps to the user. Keep large recordings outside Git. A previous campaign's files are never deleted by this workflow.

### Pause and recovery

- Hold **F9** for an immediate abort. Create an empty `PAUSE` file in the study directory for a stop between practices. Remove that file when ready to resume.
- A transient startup or telemetry failure can receive one additional fresh attempt after the normal launcher cleanup. The launcher itself may retry a confirmed startup crash once. F9, safety limits, setup errors and restoration conflicts stop the sweep. No direct or stock launcher fallback is used.
- With AC closed, use `robot.cmd restore` if the launcher reports a pending restoration. Check conflicts before proceeding. Preserve the backup and staging journal. Use the identical run command and car order to resume. The runner checks the study identity and matching completed records. Changing the design, vehicle physics or setup warrants a fresh output directory.
- Rejected windows remain available in the native recording. The report omits those data points. An existing finished PDF or ZIP blocks a new drive into the same directory. If PDF generation fails after archiving, run `report` on the ZIP. A missing calibration or unrecoverable practice is not replaced with estimates.

## Standard design

The public profile is defined in [plan.py](objective/plan.py). Positive steering turns left. Speed inputs use m/s, steering inputs use radians, time uses seconds and 1 g is 9.80665 m/s². The timed curvature program uses km/h and 1/m as declared by its axes.

| Stage per car | Practices | Inputs and reuse |
| --- | ---: | --- |
| Steady | 20 | One staircase in each direction at each speed supplies both yaw gains, both gradients, rear steer, body slip and all steering calibrations. |
| Step | Up to 40 | A fresh positive and negative 100 ms smooth step at each speed and each of 0.3 and 0.7 g supplies both yaw and lateral metrics. |
| Discrete sines | Up to 26 | Eight speeds, two references, ten frequencies. Group adjacent frequencies in one practice with a straight reset between them. |
| Independent repeats | Up to 6 | Repeat four steps and two sine blocks at 71.88 km/h for the repeatability page. |
| **Total** | **Up to 92** | Nominal completed practices per car before omissions or retries. No multisine, separate amplitude sweep, low-speed sine or repeated steady staircase. |

The ten speeds are 20 × 10^(j/9) km/h, j = 0 through 9. They round to 20.00, 25.83, 33.36, 43.09, 55.65, 71.88, 92.83, 119.90, 154.85 and 200.00. Frequency response starts at index 2. Each load uses 1, 1, 1, 1, 2, 2, 2 and 3 practices respectively across those eight speeds. A greedy packer reserves 5 s for the first entry and 10 s per reset and limits nominal test travel to 4,250 m. The remaining pad length allows for acceleration and braking. This is a minimum under the ordered block and travel rules, not a universal minimum for different protocols.

The reference ZIP predates this packing. It contains 86 steady practices including six low-speed refinements, 155 accepted primary steps, 192 primary sine practices, 16 repeated steps and 24 repeated sine practices. Its data can reproduce the revised plots. New studies place additional low-speed holds in the first staircase and pack sine segments more tightly. The legacy and compact schedules have different conditioning histories. Compare their quality indicators before pooling results.

### Steady turns

The timed `csv` API program is constructed from validated in-memory curves. Command curvature is signed target acceleration divided by nominal speed squared. After a 1 s lead-in, move to each level over 0.75 s and hold for 3 s. Average the final 1.5 s. Loads in g are 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75 and 0.80. At 20 km/h include 0.71, 0.72 and 0.73 to resolve the upper bracket.

- Steady yaw gain is the origin-constrained slope of yaw rate against front road-wheel heading or steering-wheel angle for holds commanded up to 0.15 g. Units are (°/s)/°. Left and right are shown separately.
- Understeer gradient is the local derivative of front steer minus arctan(wheelbase × yaw rate / longitudinal velocity) versus measured lateral acceleration in g. Fit a quadratic per direction to the three nearest distinct accepted holds bracketing the target, each within 0.085 g and separated by over 0.005 g. Average available slopes in °/g. Tight-radius geometry and rear steer can influence this front-steer definition.
- Wheel angles average body-relative headings on the corresponding axle, corrected for straight-running offset. Body slip uses atan2(lateral velocity, forward velocity). Sign-correct both directions so positive points into the turn. Interpolate at the measured loads.
- Steering calibration interpolates accepted angle versus measured acceleration when the bracketing span is below 0.11 g and the nearest point is within 0.032 g, or uses a single point within 0.01 g. Reject commands at or above 99% of measured lock.

### Steps and sines

The `step_steer` command starts at 1 s. End at 6.1 s, extended to 11.1 s for 0.7 g at the lowest three speeds. Effective response time is the first 63.2% crossing after 1% of measured steering travel, in ms. Overshoot is the maximum excess above the settled value divided by the full response change, in percent. The last 1.5 s defines the settled value. This time is an effective step metric for an underdamped response.

The `sine_steer` sequence is an adaptation of ISO 7401:2011 §14 with study-specific speeds and 0.2 and 0.5 g references. It is not a conformity test. Average both directional steering amplitudes if the larger is less than 1.15 times the smaller. Keep one peak steering angle per speed and reference over all frequencies. Dynamic lateral acceleration and actual radius are free. Estimate pedal from accepted steady holds near the RMS load. Use the straight-entry average if the gear differs. Freeze throttle before excitation and restore speed feedback only between segments.

Frequencies are 0.2 Hz followed by 2^(k/2) Hz for k from -4 to 4. Discard at least one cycle and at least 1.5 s, then analyse three complete cycles. Divide mean half peak-to-peak response by mean half peak-to-peak steering. Relative magnitude is 20 log10 of that gain divided by the static reference gain. The reference uses the calibrated angle, nominal acceleration and approximate steady yaw rate a/V. Phase is the fitted fundamental relative to steering, unwrapped across frequency. Negative means lag. The grid is logarithmic in frequency. Repeatability uses matched accepted runs and absolute differences, with gain relative to the initial result and overshoot in percentage points.

### Window quality

Exclude gear changes and observed traction control intervention in all analysed windows. The method uses the measured settings and does not assume all assists are off.

| Window | Maximum sample interval | Other conditions |
| --- | ---: | --- |
| Steady | 33 ms | Mean speed error < 1 km/h, yaw coefficient of variation < 2.5%, lateral SD < 0.013 g, positive sign-corrected load, steering < 99.5% of lock. |
| Step | 12 ms | Maximum speed error < 3 km/h, terminal acceleration within 0.03 g, terminal SD < 0.02 g. |
| Sine | 12 ms | Maximum speed error below the greater of 3 km/h and 5% of nominal, amplitude error < 2.5%, entry yaw ≤ 0.5°/s, measured pedal range < 0.00001. |

Dark markers preserve measured nonlinear behavior. They flag combined second and third harmonic distortion above 10%, cycle gain variation above 3%, or phase SD above 3°. Sampling is nominally 3 ms. Interpolation does not create additional time resolution.

## Archive contract and maintenance

[archive.py](objective/archive.py) writes one acquisition group per original telemetry source with its native timestamps. Two additional channels, `objective.packet` and `objective.test_s`, associate controller test samples with the car stream. The embedded `objective.json` MDF attachment carries a schema version, selected car and panel, case and window definitions, program, actual end, geometry, assists and per-source quality. [analysis.py](objective/analysis.py) reads those fields directly. The report does not depend on filenames. A generic MDF without this index and attachment cannot supply the maneuver boundaries.

[workflow.py](objective/workflow.py) exposes `plan(cars)`, `run(cars, output)` and `replot(archive, pdf)`. Use `select_cars(ids, GAME / "content" / "cars")` to obtain the ordered ID and label pairs. Paths are Python `Path` objects. Use [live.py](objective/live.py) only through the runner. [report.py](objective/report.py) owns the report layout. Change the schema version when an incompatible recipe or archive change would invalidate checkpoints.

For offline regression tests use `.\.mdf-env\Scripts\python.exe -B -m unittest -v test_objective`. The Windows package includes these sources and the agent skill. No car data, telemetry archives or local machine configuration belong in the release.
