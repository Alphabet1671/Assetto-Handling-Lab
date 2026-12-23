## Handling Lab 0.6.0 for Content Manager

Configure and run offline handling tests in **Quick Drive → Handling Lab** using the installed Content Manager. The Python controller starts when you press **Go** for an automated plan.

### What you can run

- Choose among 22 maneuver entries. Configure direct or progressive turn entry, pedal or target control, steering waveforms, triggers and stop conditions within the relevant test.
- Enter speeds in km/h and steering wheel rotation in degrees, or use a geometric cornering radius. The loaded car supplies the wheelbase and steering ratio.
- Queue JSON batches, replay CSV inputs and vary road friction on Flat Test Ground 2 km.
- Keep the compressed multi-stream recording and select MoTeC LD, MATLAB MAT, MDF 4 or per-stream CSV exports in CM.

### Install

Download **Handling-Lab-0.6.0-windows.zip** for the complete system. Extract it into a permanent writable folder. Close AC and CM, run `setup.cmd`, then open `Handling Lab.cmd`. Run `setup.cmd analysis` before requesting LD, MAT or MF4 exports.

The separate **track.zip** and **mode.zip** downloads install individual content components through CM. Automation requires the Windows package and its pre-drive setup. Use **SHA256SUMS.txt** to verify the three ZIPs.

### Operating limits

Use offline single-car practice on a Windows desktop with Steam, AC, CM, CSP and 64-bit Python 3.11 or newer. The simulator renders a window. The small-window setting uses 960 × 540. Only exposed physics fields are recorded. Inspect packet gaps before comparing runs. LD export is experimental and resamples numeric data onto a fixed clock.

[Installation](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.0/INSTALL.md) · [Maneuvers and batches](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.0/CM_MODE.md) · [Python and CLI](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.0/PROGRAMS.md) · [Recording guide](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.0/STUDIO.md)
