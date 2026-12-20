# Prepare a task without starting a run

Use an installed CLI and a trusted, clean Git repository with at least one commit. Keep the PatchRondo home outside that repository. Replace the example path. If already registered, select the project instead of initializing again.

```bash
patchrondo init --repo /absolute/path/to/shop
patchrondo projects
patchrondo new --title "CSV export" --description "Export the order list to CSV" --accept "Exactly one header row" --accept "[manual] Check non-ASCII names in a spreadsheet"
patchrondo list
```

Creating the task adds a branch and worktree. It leaves the task ready. Replace the sample ID below with the one printed by `new`.

```bash
patchrondo status T-a1b2c3d4e5f6
patchrondo criteria T-a1b2c3d4e5f6
```

You should see a code criterion and a manual check. Decide what evidence would demonstrate each one. An example file containing accented names would help a person verify the second criterion.

Stop here while [live calls are blocked](../STATUS.md). The dashboard's **Start task** also requests execution. Use the CLI path above for preparation only.
