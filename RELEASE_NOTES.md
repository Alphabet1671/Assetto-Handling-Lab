## Handling Lab 0.6.1 · MoTeC i2 export fix

This release fixes an LD header issue that caused i2 to show an empty folder even when recordings were present. The converter now uses a pinned [ldparser](https://github.com/gotzl/ldparser/tree/57935b7d7b15cce2532a593afba66728dc0927fe) writer and includes the writer revision in the channel map.

**Verified in MoTeC i2 Pro 1.1.6.904.** All 14 regenerated logs appeared in the log browser. The 12.4-second braking-in-turn recording opened with 2,084 channels in the exported file at 100 Hz. Across all 14 files, the channel records and sample bytes matched the previous exports.

### Upgrade

1. Download **Handling-Lab-0.6.1-windows.zip** and close AC and Content Manager.
2. Back up the existing installation, then extract the updated package contents into it. Keep the local state files and recordings.
3. Run `setup.cmd`, then **run `setup.cmd analysis` again** to install the verified LD writer. Setup downloads it separately from GitHub.
4. For an older log, copy the original `.acbin` to an empty folder and export that copy. The converter preserves existing files.

The separate track and mode ZIPs are content-only downloads. To get the converter fix, use the Windows package. The release includes **SHA256SUMS.txt** for all three ZIPs.

[Installation](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.1/INSTALL.md) · [Re-export instructions](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.1/STUDIO.md#re-export-an-older-recording) · [Python and CLI](https://github.com/Alphabet1671/Assetto-Handling-Lab/blob/v0.6.1/PROGRAMS.md)
