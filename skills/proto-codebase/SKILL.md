---
name: proto-codebase
description: "When the user wants Atlas to learn their app before prototyping in it (\"learn our codebase\", \"map our components and screens\"), after a repository change, or when the UI map is over 14 days old or a prototype build trips on it, read this: it reads the repository and the running app into a short UI map that every brief starts from. Building the prototype is proto-build's."
---

# proto-codebase

Builds `ui-map.md` in the Project selected for this work, where every brief, mock, and review starts. Rebuild when the map is over 14 days old. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.

## Read the repo

With the GitHub connection (the `source-control` skill's reads, without a checkout), in order: README and docs, package manifests, framework config, the component folder, theme and tokens (tailwind config, CSS variables), icons, routes or pages, feature flags, and CI or hosting config for PR previews. No GitHub tools: CodingAgent launch on the Repository with "Read this repo, change nothing, commit nothing, and reply with a UI map" plus the list below, then save its report (the last line of CodingAgent dump).

## Write the map

Under 3,000 characters, one line each:
- Stack and how it runs (dev command, port).
- Components: the 10 to 20 most used, with paths.
- Tokens: colors, type scale, spacing, radius, dark mode.
- Screens: the main routes.
- Hiding a prototype: flag system, dev route, or env var.
- PR previews: where they show up.
- Copy style: tone and casing from real strings.

## See the app

With an app URL, open it in the cloud computer's browser, take a Screenshot of each main screen (publish false), and copy the files to `screens/` in that Project. Logins there are the user's, so never sign out or switch accounts without asking. Not signed in: follow the `sign-in` skill (a Vault login with FillVaultLogin, else RequestTakeOver: "Take control and sign in. I never see your password.") Never capture credentials or real customer data.

After a refresh, say what changed.
