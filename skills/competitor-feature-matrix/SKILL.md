---
name: competitor-feature-matrix
description: "Use on demand or in the pulse when enabled. Features by competitor from the dossiers, with cells changed since last pulse highlighted."
---

# Feature matrix

The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it.

1. Collect the feature inventories from every competitor teardown and changelog, plus the baseline's features.
2. Normalize feature names across competitors (same capability, different marketing names) and keep a mapping note.
3. Build the table: rows are features, columns are us plus each competitor, cells are yes / no / partial / paid-tier / unknown, each with a date last verified.
4. Mark cells that changed since the last matrix.
5. Write to dossiers/_matrix.md. Summarize changed cells in chat. (No spreadsheet plugin required; if the user wants a sheet later, export CSV from the dossier.)
