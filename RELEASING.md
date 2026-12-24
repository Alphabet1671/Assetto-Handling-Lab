# Build and publish Handling Lab

The release contains three Windows-compatible ZIPs built by [build_release.py](build_release.py) from an explicit file list. The ground comes from the committed `assets/flat_test_ground` files. A build does not need a game installation or recordings.

## Prepare a version

1. Set the same numeric version in [setup_harness.py](setup_harness.py) and [the mode manifest](cm-mode/manifest.ini). Name the Git tag with a leading `v`.
2. If menu logic changed, run `python -B cm_config.py` to regenerate the shipped settings. Review the resulting diff and run the menu tests.
3. Replace the release notes with the current version's installation, features and limitations. Use tag-specific links because GitHub also displays the file as the release body.
4. Keep machine configuration, recordings, recovery files, dependencies and generated ZIPs outside the commit. Review the public file list, legal notices and packaged examples.

## Check a clean checkout

Use 64-bit Windows Python 3.11 or later. Run the following in Command Prompt.

```bat
python -B -m unittest -v test_distribution test_cm_mode test_studio test_programs test_api_docs test_exports.StartupTests
python -B build_release.py
```

The documentation tests construct every catalog entry, exercise the Python snippets with a simulated run result and check the local links in the guides. They never launch a practice.

The builder reopens each archive, checks its members and rejects machine-local paths. It expects the stock ground to have a 1.0 surface factor. Use `python -B build_release.py --rebuild-track` with Pillow for a temporary generator build. To exercise the optional scientific exporters on a configured development machine, run `setup.cmd analysis` and then `.mdf-env\Scripts\python.exe -B -m unittest discover -v`.

The Windows workflow also downloads the pinned LD writer, verifies its digest and tests a synthetic recording. For a converter release, open an actual export in i2 and check the duration and channel map. A binary parser alone cannot verify whether the file appears in i2's browser.

In Git Bash, run `cd dist && sha256sum --check SHA256SUMS.txt`. Inspect the **windows** archive for the controller, guides, mode and track. The **mode** and **track** archives use AC-relative install paths and include the license and notice. For a live smoke test, use Content Manager's Handling Lab mode and inspect the recorded outcome and timing.

## Publish

Push the reviewed commit to `main`. Wait for **Publish Handling Lab** to pass on that commit. Tag the same commit with the matching version and push the tag. The [workflow](https://github.com/Alphabet1671/Assetto-Handling-Lab/actions/workflows/release.yml) checks the source revision, runs the tests, rebuilds all archives and validates their checksums. Only a version tag creates the GitHub release.

Verify that the published release points to the intended commit. Download the three assets and `SHA256SUMS.txt` from the release, check the hashes again and verify that the Windows ZIP opens. Keep published tags immutable.
