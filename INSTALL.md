# Install Handling Lab on Windows

Use the **windows.zip** asset from the [latest release](https://github.com/Alphabet1671/Assetto-Handling-Lab/releases/latest) for automation. It contains the track, the custom driving mode, the controller and the setup scripts. The separate **track.zip** and **mode.zip** assets are for Content Manager content installation. Dragging those ZIPs into CM installs content only. Automatic runs also need the local Python files and the pre-drive command.

## Prepare the simulator

- Use 64-bit Windows, Steam, Assetto Corsa and **Content Manager.exe**. Install CSP through Content Manager. The tested combination is AC 1.16.4, CM 0.8.2895.40668 and CSP 0.3.1 build 4302.
- Start a normal offline practice through CM once to initialize the saved settings. Exit the simulator and close CM completely.
- Install 64-bit Python 3.11 or newer with the Python launcher. The controller uses the standard library. The optional analysis environment needs pip, venv and compatible package wheels.
- Your account needs write access to the extracted folder, the AC content and app directories and the Assetto Corsa configuration folder in Documents.

## Connect the mode to the controller

1. Extract the **entire** Windows ZIP. Keep the extracted folder in a permanent location such as `D:\HandlingLab`. Avoid shell characters such as `&`, `%` and `!` in the path.
2. Double-click `setup.cmd`. This runs `setup.cmd install --auto`. It checks the installed SDKs, installs or verifies both content folders, saves detected paths and connects CM's pre-drive command to `cm_start.cmd`.
3. For automatic LD, MAT and MF4 exports, open Command Prompt in this folder and run `setup.cmd analysis`. This installs analysis packages and a pinned copy of [ldparser](https://github.com/gotzl/ldparser) in the local `.mdf-env` folder. Setup checks the writer's SHA-256 digest before installation. Recording and CSV export work without this step.
4. Run `setup.cmd doctor --mode` to check the content and paths. Open `Handling Lab.cmd` or run `robot.cmd gui` and follow the [first test](README.md#try-a-sine-steer). The doctor check itself does not launch a practice.

### Specify paths manually

If detection fails, run the following in Command Prompt from the extracted folder. Replace the three paths with your own. The Documents path must contain the game's `cfg` directory.

```bat
setup.cmd install --auto --game "D:\SteamLibrary\steamapps\common\assettocorsa" --documents "%USERPROFILE%\Documents\Assetto Corsa" --cm "D:\Tools\Content Manager.exe"
```

The installer stores these paths in `machine.local.json`. Environment variables `AC_GAME_DIR`, `AC_DOCUMENTS` and `AC_CONTENT_MANAGER` override them. To pick a specific Python interpreter, put its full executable path on the first line of `python.local` without quotes, or set `AC_ROBOT_PYTHON`.

### What setup changes

| Location | Purpose |
| --- | --- |
| `content/tracks/flat_test_ground` under AC | Flat Test Ground 2 km and the starting surface factor |
| `extension/lua/new-modes/handling-lab` under AC | Quick Drive settings, mode script and manifest |
| `%LOCALAPPDATA%\AcTools Content Manager\Values.data` | CM pre-drive command. Setup keeps a first backup alongside it as `Values.before-handling-lab.data`. |
| `install-state.local.json` beside setup | Hashes of files installed by this copy, used for updates and removal |

To install only the ground, use `setup.cmd install`. To add the mode without changing CM preferences, use `setup.cmd install --mode`. An existing unrelated pre-drive command stops automatic configuration. See [pre-drive conflicts](CM_MODE.md#pre-drive-conflicts).

## Update or remove

**Upgrading from 0.6.0 for MoTeC i2?** Run `setup.cmd analysis` again after updating the Windows package, even if your previous installation already has an analysis environment. The mode ZIP alone cannot update the Python converter. You can [re-export an existing recording](STUDIO.md#re-export-an-older-recording) without driving again.

Close AC and CM. For an in-place update, back up the existing folder, then copy the new Windows package contents into that folder. Keep the local state files and recordings. Rerun `setup.cmd install --auto` and check the selected maneuver and units before pressing Go. Setup can update an unchanged mode that it previously installed. It leaves conflicting content in place. Back up and resolve any reported differences before retrying.

To remove the integration, run `setup.cmd uninstall` from the folder that installed it. This removes its own pre-drive command and unchanged content it owns. Pre-existing content, modified folders, recordings and external programs are preserved. Uninstall before moving the folder so CM does not retain a command pointing to the old location.

If setup reports an unfinished session, follow the [recovery steps](STUDIO.md#recover-an-interrupted-run) first.
