# Handling Lab for Assetto Corsa

Run repeatable vehicle handling tests from **Content Manager → Quick Drive**. Choose a car, prescribe steering or pedal inputs, and record the response on a flat 2 km × 2 km surface. The driving robot can hold an entry speed, establish a turn and apply a timed input. You can also supply a complete input history as CSV.

[Download the Windows package](https://github.com/Alphabet1671/Assetto-Handling-Lab/releases/latest) · [Installation](INSTALL.md) · [Maneuver guide](CM_MODE.md) · [Python and CLI](PROGRAMS.md) · [Recordings and troubleshooting](STUDIO.md)

For Python automation, follow the [run guide](PROGRAMS.md), find the [event ID](API_REFERENCE.md#event-ids) and copy one set of [validated inputs](api_examples.json). The guide shows how to check a plan without launching AC.

For repeatable comparisons across cars, the [objective handling suite](OBJECTIVE.md) drives the full study serially through Content Manager. Its two outputs are a comparison PDF and one ZIP of raw MDF4 recordings. The [agent instructions](.agents/skills/objective-handling/SKILL.md) cover planning, running, resuming and offline reporting.

## Try a sine steer

1. Extract the **windows.zip** release asset to a permanent, writable folder. With Assetto Corsa and Content Manager closed, run `setup.cmd`. For MoTeC, MATLAB or MDF exports, also run `setup.cmd analysis`.
2. Open `Handling Lab.cmd`. In Quick Drive, choose **Handling Lab**, **Flat Test Ground 2 km** and an installed car.
3. Select **Single maneuver → Sine steer**. Under **Maneuver and exports**, set initial speed to **36 km/h**, steering input to **Rotation**, amplitude to **15°**, cycle length to **2 s**, start time to **1 s** and end time to **5 s**. Keep speed control on **Hold speed**.
4. Press **Go**. After the approach and stabilization, the robot commands two complete steering cycles. Hold **F9** to abort.
5. Open `runs` beside the launcher. Check the JSON outcome, entry speed and timing gaps before comparing the trace with a second run.

## What you can test

- Choose among 22 entries covering steering waveforms, cornering, straight-line tests, split grip, path following and input replay. Configure the control method and turn entry within the selected test.
- Enter steering wheel rotation in degrees or a geometric cornering radius in metres. The robot reads wheelbase and steering ratio from the loaded car.
- Repeat a test or queue up to 200 practices with a JSON file. Use the same backend from Python or the command line.
- Keep the compressed `.acbin` recording and export selected formats after the run. The recorder preserves exposed fields by source. Unsupported force or moment components remain unavailable.

## Operating environment

Handling Lab uses stock Content Manager, Custom Shaders Patch (CSP) and a local Python process on Windows. Runs use offline, single-car practice on an interactive desktop. AC still renders a window. The **Small window** option reduces its footprint. The controller uses shared memory and requires no virtual wheel, web server or Adams installation.

The maneuvers are simulation experiments. Vehicle data, assists, tire state, host timing and car-specific limits affect the result. The named test profiles do not certify compliance with a physical test standard.

[GPL version 2 only](LICENSE) · [Attribution and scope](NOTICE.md) · [Building a release](RELEASING.md)
