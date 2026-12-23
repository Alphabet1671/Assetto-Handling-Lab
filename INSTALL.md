# Install Handling Lab 0.2.1

## Pick a download

| Download | Use | Installation |
| --- | --- | --- |
| Windows ZIP | Automated tests, telemetry, source, flat ground and optional dashboard | Extract to a writable folder and keep it. Run setup.cmd. |
| Track ZIP | Flat Test Ground 2 km for manual practice | Drag the track ZIP onto Content Manager, review the proposed track and install it. Alternatively extract its content folder into the AC root. |
| Mode ZIP | Manual Handling Lab dashboard for someone who already has the track | Close AC and copy the included extension folder into the AC root. Check for existing files before merging. |

The full ZIP already includes both add-ons. Use **only the track ZIP** for drag-and-drop track installation. The other ZIPs have different destinations. The mode ZIP contains no Windows programs. If you install both manual add-ons this way you do not need Python.

## Requirements

- Original 64-bit Assetto Corsa for Windows, installed through Steam. Use offline single-car practice. This package targets AC 1.16.4. Competizione and EVO have different interfaces.
- [Content Manager](https://acstuff.club/app/) and [Custom Shaders Patch](https://acstuff.club/patch/). In Content Manager, open Settings → Custom Shaders Patch → About & Updates. Install and activate CSP. The tested combination is CM 0.8.2895.40668 and CSP 0.3.1 build 4302. Matching the tested build is recommended. Other versions can change the data layouts or Lua SDK.
- Sign in to Steam, run one ordinary practice **through Content Manager**, then exit the simulator. This creates the personal AC configuration. For automation, set automatic braking and stability control to zero in CM. The example car is the Lotus Elise SC. Keep the car, tires, setup and other assists consistent.
- For automation install [64-bit Python for Windows](https://www.python.org/downloads/windows/) with the launcher or a working python.exe. Python 3.11 and 3.12 were used in development. Setup and recording use only the standard library. No game binaries, third-party drivers, runtime environments or car files are supplied.
- The current Windows account needs write access to this extracted folder, the game's track and app folders and the AC settings under Documents. Use a writable Steam library. No permanent service or registry edits are required.

## Install on Windows

1. Extract the entire Windows ZIP outside the game and outside any previous version. A folder such as **Documents\\Handling Lab** works. Keep the layout intact. Binary assets must be extracted as well.
2. Close the simulator. Double-click **setup.cmd** to install both the flat track and the optional dashboard. To omit the dashboard, use **.\\setup.cmd install** from PowerShell instead. Setup detects Steam libraries, Windows Documents and common Content Manager locations. It checks the SDK and write access before copying game content. It will reuse matching folders without taking ownership. It stops on different content.
3. Restart Content Manager if it was open. Run **.\\setup.cmd doctor --mode** or omit **--mode** for track-only setup. The checks create temporary write probes but do not launch AC.
4. For a manual test choose **Drive → Handling Lab** and **Flat Test Ground 2 km**, then set Optimal grip. The current car remains under your control. For automatic testing, run the commands below from the extracted folder.

```powershell
.\robot.cmd list
.\robot.cmd auto ramp --mu 1
.\robot.cmd auto sine --dashboard
```

A successful automatic run closes its own practice. Check the newest JSON for **outcome = complete**, four matching surface factors, **max_gap_ms** and **test_packets_missed**. See [README.md](README.md) for API examples, batch jobs and channel interpretation.

## Custom paths

Pass the game folder that contains acs.exe, the user folder that contains cfg and the executable path. Supply only overrides you need. The example paths are placeholders.

```powershell
$env:AC_ROBOT_PYTHON = 'D:\Tools\Python312\python.exe'
.\setup.cmd install --mode --game 'D:\SteamLibrary\steamapps\common\assettocorsa' --documents 'D:\My Documents\Assetto Corsa' --cm 'D:\Tools\Content Manager.exe'
```

Paths are saved in **machine.local.json**. The environment variables **AC_GAME_DIR**, **AC_DOCUMENTS** and **AC_CONTENT_MANAGER** take priority when set. Clear stale overrides before running. To keep a Python override across sessions, put the absolute executable path alone without quotes in **python.local** using a plain text editor. Both files stay local.

## Optional analysis tools

Run **.\setup.cmd analysis** once for MDF4, MATLAB, MoTeC LD and Matplotlib. This downloads binary packages into **.mdf-env** inside the extracted project. Use [the analysis guide](PROGRAMS.md) to convert a recorded test. Run **.\.mdf-env\Scripts\python.exe -B -m unittest -q** to include optional format tests.

Run **.\\setup.cmd mdf** with internet access. This creates **.mdf-env** inside the package and downloads asammdf 8.8.35 and dependencies via pip. Python 3.12 x64 was tested for MDF. If a binary wheel is unavailable, choose a compatible Python interpreter for this step. Recording, ZIP reading and CSV export work without it.

## What changes and how to remove it

The installer copies only the bundled track under **content/tracks/flat_test_ground** and optionally the mode under **extension/lua/new-modes/handling-lab**. It records hashes of newly installed files in **install-state.local.json**. The portable program stays where you extracted it. Setup does not modify Content Manager or CSP binaries. Extended track permissions, temporary video settings and both telemetry apps apply during an automated practice. The grip multiplier persists until you change it. Close AC before changing it.

- **Interrupted test** — Close AC, preserve the whole package and run **.\\robot.cmd restore** from that same folder. Do this before another run, upgrade or removal. If a file changed independently, inspect the saved originals and the reported file before reconciling. Never overwrite a live session. If a CSP crash prompt appears, decide yourself whether to send its diagnostic report and dismiss it.
- **Removal** — Close AC and run **.\\setup.cmd uninstall** from the original folder. It removes only matching content that this installer created. Changed files, extra files and reused folders are retained. A changed grip counts as an edit. If desired, reset it to the distributed 1.00 before uninstalling. Manual ZIP installs remain user-managed. Back up results and presets before discarding the portable folder.
- **Upgrade** — Restore any interrupted session first. Keep custom presets and results. Run the previous version's uninstaller, extract the new version separately and repeat setup. Do not combine old and new ownership records.
- **Mode missing** — Confirm the path ends in **new-modes/handling-lab/manifest.ini** with **mode.lua** beside it. Check that CSP is enabled and restart CM. The automated runner also works without the mode if you omit **--dashboard**.
- **No CSP telemetry** — Check that your installed build provides the CSP Lua SDK, Custom AI and the AC Python API. Rerun doctor. If AC fails during startup, check the local CSP and AC logs. A compact window is still required. Leave the Windows desktop available and avoid concurrent tests or heavy workloads.
- **Unrecognized Content Manager** — Use the standard filename **Content Manager.exe** and specify its path explicitly. Launching through the stock launcher is unsupported.
- **Privacy** — Recordings, conversions and metadata can contain player names. Histories, configuration snapshots and crash reports can contain paths or account information. Review any diagnostics you share.
