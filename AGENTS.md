# Running Assetto Corsa

Always use Content Manager for Assetto Corsa runs. Use the project’s robot.cmd launcher or Content Manager itself. If Content Manager is unavailable, report that problem instead of launching the simulator directly or using the stock launcher.

## Full objective handling suite

For a full objective handling study, use the [objective-handling skill](.agents/skills/objective-handling/SKILL.md) and the [standard workflow](OBJECTIVE.md). The Python runner owns the sweep, quality checks, checkpointing, PDF and MDF4 ZIP. Use its offline report command for existing archives. Keep this workflow out of the GUI.

## Planning Python runs

Start with [PROGRAMS.md](PROGRAMS.md). Match the request to an [event ID](API_REFERENCE.md#event-ids) and adapt its entry in [api_examples.json](api_examples.json). Check units and construct every program offline before a sweep. Run practices serially. Report whether the plan was validated or driven, the actual end condition, data quality and saved paths.
