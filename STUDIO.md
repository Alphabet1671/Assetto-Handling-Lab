# Recordings and exports

Open the `runs` directory in the folder where you installed Handling Lab. Match files by their timestamp and test name. Keep the original recording and summary together, even when your analysis tool reads an export.

## What a run saves

| File | Use |
| --- | --- |
| `.json` | Check the outcome, configuration, car, surface, entry speed, sample counts and timing. The event end condition and test window appear when available. |
| `.csv` | Review the compact controller trace, including phase, commands and observed motion. Filter on `phase=test` to exclude the approach. |
| `.acbin` | Preserve the recorded streams, field layouts, original sample bytes and relative acquisition times. |
| `batch_*.json` | Follow a multi-practice CM plan and find its completed runs. |

The archive is a compressed ZIP container with `schema.json` and binary stream files. Each stream uses its own sample timing. The recorder stores bytes by position within the record for compression. [recorder.py](recorder.py) reverses that layout. Acquisition timestamps are nanoseconds relative to the capture start on the host clock.

The eight sources are `car`, `lua`, `physics`, `static`, `input`, `public`, `python` and `graphics`. Use `robot.cmd channels` to see layout counts for the installed SDKs. The static record is saved once. Dynamic sources can update at different rates. Avoid joining rows by index.

For wheel data, inspect the Lua fields under FL, FR, RL and RR, including `fx`, `fy`, `load`, `mz`, `slipAngle` and `suspensionTravel` where exposed. Check units and axis conventions for each source. A load channel alone cannot establish a complete body or tire force and moment vector. Handling Lab does not synthesize missing physics channels. The controller trace and summary include commands and quality statistics separately.

## Select an export

In CM, select **Maneuver and exports** and enable the desired formats before pressing Go. For offline conversion replace `my_test` with an actual recording stem. Run `setup.cmd analysis` once for MF4, MAT, LD and the plotting dependencies.

```bat
robot.cmd export runs\my_test.acbin lua
robot.cmd export runs\my_test.acbin mf4
robot.cmd export runs\my_test.acbin mat
robot.cmd export runs\my_test.acbin ld --hz 100
```

| Output | Interpretation |
| --- | --- |
| Source CSV | Substitute any of the eight source names for `lua`. CM's **All CSV streams** writes a separate file for each source. |
| MDF 4 (`.mf4`) | Exchange grouped time series with MDF tools. Keep the original archive for exact record bytes and source CSV export. |
| MATLAB (`.mat`) | Each source has `elapsed_ns`, `names`, `units` and numeric `data`. Text values use `text_names` and `text`. |
| MoTeC i2 (`.ld`) | Open the LD file in i2 and keep the adjacent `.ld.json` map. It records channel names, omitted fields, sampling details and the writer revision. |

LD uses a uniform 1–1000 Hz grid, 100 Hz by default, holding the last observation at each timestamp. A higher export rate cannot recover missed samples. The CLI refuses to overwrite an existing conversion. Move an earlier output and its sidecar together before requesting another conversion with the same filename.

### Re-export an older recording

If a 0.6.0 LD file is missing from i2's log browser, run `setup.cmd analysis` in the updated Windows package. Copy the original `.acbin` into an empty folder, then export the copy. For example, with a recording named `my_test.acbin` in `runs`, use Command Prompt from the package folder.

```bat
mkdir runs\i2
copy /-Y runs\my_test.acbin runs\i2\my_test.acbin
robot.cmd export runs\i2\my_test.acbin ld --hz 100
```

In i2, choose **File → Open Log File** and browse to `runs\i2`. Select the **Flat Test Ground** entry. The writer uses an ADL file header for compatibility. The device information in the header is synthetic. The data comes from the AC recording. If a sample worksheet shows an empty graph, choose the recorded channels from the Channels panel using the names in the map.

### Plot and inspect

From Command Prompt, run `.mdf-env\Scripts\python.exe plot_run.py runs\my_test.acbin --save runs\wheels.png`. In MATLAB, set the working directory to the package folder and call `plot_run("runs/my_test.mat")`.

To list available channels with their actual sample counts, run this in the analysis environment from the package folder.

```python
from logtools import streams

for source, elapsed_ns, fields in streams("runs/my_test.acbin"):
    print(source, len(elapsed_ns), list(fields))
```

## Diagnose a run

Check `runs/cm-status.json` for the latest worker state and `runs/cm-backend.log` for the pre-drive decision and errors. For a completed capture, inspect `outcome`, `event_end`, `test_packets_missed`, `max_gap_ms` and each stream's `missed` count. Compare these against the timing resolution your experiment requires. A completed test can still have gaps.

| Symptom | Check |
| --- | --- |
| Go opens ordinary practice | Confirm Handling Lab, Flat Test Ground, a single offline car and an automated plan. Check that the pre-drive command still points to the installed folder. |
| Setup or the worker reports a mismatched mode | Close CM and AC, run `setup.cmd doctor --mode` and follow [the update instructions](INSTALL.md#update-or-remove). |
| Geometry error | The loaded car needs valid `suspensions.ini [BASIC] WHEELBASE` and `car.ini [CONTROLS] STEER_RATIO` through CSP. Verify the car data and patch installation. |
| Entry timeout | Check available grip, speed, radius, gearing, tolerance and distance. Try a slower approach or wider turn before changing PID gains. |
| Packet gap or stale telemetry | Check CPU load and CSP compatibility. Use **Small window** for a 960 × 540 window. Inspect the new run's timing before using it. |
| Analysis dependency error | Run `setup.cmd analysis` in the same installation that CM launches. Export an existing archive after setup if one was saved. |

## Recover an interrupted run

1. Exit AC and wait for the controller to finish. Close Content Manager before changing the installation.
2. From the original installation folder, run `robot.cmd restore`. Keep `session-backup` and `robot-staging.json` in place until recovery has finished. They identify the settings and files staged for the practice.
3. If restoration reports a conflict, preserve the conflicting file and compare it with the backup before making further changes. Run `setup.cmd doctor --mode` before starting another practice.
