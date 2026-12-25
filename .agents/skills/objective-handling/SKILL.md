---
name: objective-handling
description: Plan, drive, resume or replot the full Assetto Corsa objective handling benchmark for selected cars. Use for the multi-speed steady-turn, step-steer and steering frequency-response suite. For a single maneuver use PROGRAMS.md.
---

# Objective handling

Work from the Handling Lab root on Windows. Start with [PROGRAMS.md](../../../PROGRAMS.md). Use [OBJECTIVE.md](../../../OBJECTIVE.md) for the protocol, quality rules or recovery. Use the runner as supplied. The GUI is independent.

1. Resolve the requested cars to installed folder IDs under the game's `content/cars`. Preserve request order in the 2 by 2 grid. Check each UI name when variants could be confused. Ask only about unresolved choices.
2. Use the existing setup. If the objective dependencies are missing, run `.\setup.cmd objective` once. The executable below is `.\.mdf-env\Scripts\python.exe`.
3. For a plan, run `python -B -m objective plan ID1 ID2` with that executable, substituting the selected IDs. Report nominal counts as offline estimates. Stop there for planning or review requests.
4. For an authorized live study choose a fresh directory under `runs`. Run `python -B -u -m objective run ID1 ID2 --out runs\study-name` once. It validates the plan internally, checks Content Manager and drives serially. Allow hours. Monitor the same process to completion. Do not open a second simulator, use the stock launcher, invent missing points, tune inputs by hand or generate extra exports.
5. On interruption, inspect the last error. Respect F9 and PAUSE. Resume when the user requests it with the identical command and folder. Never clear recovery files to force another launch. If the ZIP already exists, use the report command.
6. For a report-only request run `python -B -m objective report runs\study-name\Raw_MDF4.zip` with the same executable. No AC launch is needed. Supply `--pdf` to keep another revision.

Lead with the PDF and link the raw ZIP. Distinguish a live study from an offline rebuild. Give the actual end conditions, coverage, timing gaps, exclusions and any blocker from the runner. Keep the ZIP and machine paths out of Git.
