# Releasing Handling Lab

## Distribution

The [release page](https://github.com/Alphabet1671/Assetto-Handling-Lab/releases) provides the Windows package, two standalone add-ons and SHA-256 checksums. The source for each version is available under the matching Git tag.

Build from a clean checkout. The Windows archive includes both add-ons, the track generator, the example matrix and the tests. Keep private paths, sessions, local settings and recordings out of commits and releases.

The launcher remains Content Manager. Its [mode discovery code](https://github.com/gro-ove/actools/blob/master/AcManager.Tools/Data/NewRaceModeData.cs) scans the CSP new-modes directory for a Lua implementation and manifest. Its [custom-mode launcher](https://github.com/gro-ove/actools/blob/master/AcManager/Pages/Drive/QuickDrive_Custom.xaml.cs) supports practice and track restrictions. The [race properties](https://github.com/gro-ove/actools/blob/master/AcManager.Tools/GameProperties/NewModeDetails.cs) select the mode for an automated dashboard run. Its [content scanner](https://github.com/gro-ove/actools/blob/master/AcManager.Tools/ContentInstallation/ContentScanner.cs) recognizes a complete AC track. The project requires no fork of Content Manager.

**Manual path** — CM selects the practice mode and the Lua dashboard reads the car. No Windows process is started by the Lua mode. **Automated path** — Python requests practice through CM, waits for advancing telemetry, then uses [CSP Custom AI](https://cup.acstuff.club/docs/csp/other-things/custom-ai) for control. The optional dashboard reads the same car. The external runner owns startup, data recording, batch execution, recovery and shutdown.

## Build

1. Set VERSION in setup_harness.py and update cm-mode/manifest.ini. Review the compatibility notes and setup examples. Each archive includes the repository's GPL v2 license and NOTICE.md.
2. From a clean release tree run **python -B build_release.py**. It uses bundled assets. To regenerate the square and artwork from source, use **python -B build_release.py --rebuild-track** with Pillow including FreeType and the Windows Arial fonts. A raw development checkout without bundled assets can first run **python -B build_ground.py**. Do not build from a live session's track directory.
3. Under **dist**, review the three versioned ZIPs and **SHA256SUMS.txt**. The build accepts only explicit public files, checks ZIP integrity, normalizes CMD line endings, and rejects local user paths. Hashes verify content equality. They are not publisher signatures.
4. Extract the full ZIP to a different writable folder with spaces. Test setup, repeated setup, doctor, a live automatic practice through CM, restoration, uninstallation and preservation of earlier content. Run **python -B -m unittest -v** with AC closed after setup. Test the dashboard in CM, including a manual drive. Verify each target CSP version on a clean Windows machine before advertising support. Check that the track-only archive imports through CM. Test the separate mode by folder copy.
5. Check the GitHub Actions results on main. Once the release is ready for publication, push a tag matching the version, for example **v0.2.1**. The release job verifies the tag, runs offline tests, builds the packages and publishes the three ZIPs and checksums. Confirm that each download matches its published hash. For support ask for versions, the command used and redacted error text.

## Release notes for 0.2.1

- Adams/Car-style event API and CSV playback. See [program limits and units](PROGRAMS.md) before comparing test results.
- Transposed ACbin v2 storage. Read v1 and v2, export compressed MDF4, MATLAB MAT and experimental MoTeC LD. Test the LD in a licensed i2 installation before promising i2 compatibility.

- Nine test presets with speed and yaw feedback, prescribed steering and pedal inputs, adjustable surface factor and an example batch.
- A 2 km square track with a center start, a 960 × 540 automatic profile, optional on-screen measurements and manual practice mode.
- Native AC, Python, Lua and CSP capture with source clocks, loss counts and CSV or optional MDF4 export.
- Tested development environment includes AC 1.16.4, Content Manager 0.8.2895.40668, CSP 0.3.1 build 4302 and the Lotus Elise SC. Windows scheduling can produce missed frames. Intermittent CSP startup failures have been observed. Locked desktops, renderer-free operation, unattended online driving and fixed-step synchronization are unsupported.
- The manual mode does not run the full driving robot. A future GUI for configuring batches should invoke the same external Python API. Avoid adding an always-on network listener or modifying launcher binaries.
