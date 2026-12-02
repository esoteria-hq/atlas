# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "keep its credential in Muse's secure connection flow," — In SKILL.md: Atlas has no secure flow that keeps a credential for a service it doesn't bundle ("connector credential proxy" is a missing capability); the user adds a custom MCP server in Settings.
- "The shipped Box, Notion and DeepL connectors follow the same shape, with `list-tools` and `call-tool` commands over a hosted MCP server. Their reviewed permission mappings belong to those connectors, so copying the command shape gives a custom client no extra authority." — In references/mcp-cli.md: Atlas ships no Box or DeepL connector, and its Notion connector is native, not a command-line MCP client.
- "- Link the connector guide under the skill's Available connectors and the skill under the connector guide's Related skills." — In SKILL.md: Atlas can't write a connector guide to link (audit-muse custom-connector-setup 5).

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- In SKILL.md: "Use `browser.search` to find the pages and `browser.open` to read them." became "Use `WebSearch` to find the pages and `WebFetch` to read them.". Muse's browser.search and browser.open find and read public pages, which Atlas does with WebSearch and WebFetch.
- In SKILL.md: "run `/opt/muse/skills/custom-connector-setup/bin/scaffold-connector-docs --provider <provider>`." became "run `bin/scaffold-connector-docs --provider <provider>` (missing).". Muse's helper is a never-captured binary in the package's bin/ folder, so the path is the package's own and it is marked missing.
- In SKILL.md: "It copies the [connector template](templates/connector/CONNECTOR.md) to `~/workspace/custom-connectors/custom.<provider>/CONNECTOR.md`" became "It copies the [connector template](templates/connector/SKILL.md) (missing) to `~/workspace/custom-connectors/custom.<provider>/SKILL.md`". A Muse connector doc (CONNECTOR.md) is an Atlas connector guide's SKILL.md (mapping table: CONNECTOR.md → the using-<app> guide); the template was never captured, so it is marked missing.
- In SKILL.md: "sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")" became "sys.path.insert(0, "bin")". Muse's install path is the package's own bin/ folder, which was never captured (see the bullet above it).
- In SKILL.md: "Start from the [MCP client template](templates/mcp_client.py), which" became "Start from the [MCP client template](templates/mcp_client.py) (missing), which". The template was never captured, so it is marked missing.
- In SKILL.md: "- Complete the connector doc from its template" became "- Complete the connector guide from its template". A Muse connector doc is an Atlas connector guide (mapping table: CONNECTOR.md → the using-<app> guide).
- In SKILL.md: "save it as a skill from the [skill template](templates/skill/SKILL.md) at `~/workspace/custom-skills/<name>/SKILL.md`." became "save it as a skill from the [skill template](templates/skill/SKILL.md) (missing) with `UpdateSkill` (action write).". Muse's custom-skills folder is Atlas's UpdateSkill, which saves a skill with action write; the template was never captured, so it is marked missing.
- In SKILL.md: "- Link the connector doc under the skill's Available connectors and the skill under the connector's Related skills." became "- Link the connector guide under the skill's Available connectors and the skill under the connector guide's Related skills.". A Muse connector doc is an Atlas connector guide.
- In SKILL.md: "- Never store a secret in a connector doc or a skill." became "- Never store a secret in a connector guide or a skill.". A Muse connector doc is an Atlas connector guide.
- In references/amendments.md: "- System skills under `/opt/muse/skills/` and system connector docs under `/opt/hatch/connectors/` are read-only" became "- Built-in skills and connector guides are read-only". Muse's system skill and connector doc folders are Atlas's built-in skills and connector guides (mapping table: /opt/muse/ and /opt/hatch/ → the package's own files; CONNECTOR.md → the using-<app> guide).
- In references/amendments.md: "- For a connector doc, save it as `~/workspace/custom-connectors/custom.<name>/CONNECTOR.md` beside" became "- For a connector guide, save it as `~/workspace/custom-connectors/custom.<name>/SKILL.md` beside". A Muse connector doc is an Atlas connector guide's SKILL.md (mapping table: CONNECTOR.md → the using-<app> guide).
- In references/amendments.md: "which is its folder name under `/opt/hatch/connectors/`." became "which is its folder name among the connector guides.". Mapping table: /opt/hatch/ → Atlas's own files; the connector folders are Atlas's connector guides.
- In references/amendments.md: "sha256sum /opt/muse/skills/<dir>/SKILL.md
sha256sum /opt/hatch/connectors/<id>/CONNECTOR.md" became "sha256sum skills/<dir>/SKILL.md
sha256sum skills/using-<id>/SKILL.md". Muse's skill and connector doc paths are Atlas's skills/ folder and its using-<app> guides.
- In references/mcp-cli.md: "run with `muse.exec`" became "run with `Shell`". Muse's command runner is Atlas's Shell.
- In references/mcp-cli.md: "- Keep the client, its public configuration and its `CONNECTOR.md` together" became "- Keep the client, its public configuration and its connector guide (`SKILL.md`) together". A Muse connector doc is an Atlas connector guide's SKILL.md (mapping table: CONNECTOR.md → the using-<app> guide).
- In references/mcp-cli.md: "- Copy `/opt/muse/skills/custom-connector-setup/templates/mcp_client.py` to" became "- Copy `templates/mcp_client.py` (missing) to". Muse's install path is the package's own templates/ folder, which was never captured, so it is marked missing.

## Can't-do lines added

- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: connector credential proxy (SKILL.md)
- Atlas can't do this step yet: skill amendments (SKILL.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: skill amendments (references/amendments.md)
- Atlas can't do this step yet: connector credential proxy (references/mcp-cli.md)
- Atlas can't do this step yet: connector credential proxy (references/mcp-cli.md)
- Atlas can't do this step yet: connector credential proxy (references/mcp-cli.md)
- Atlas can't do this step yet: connector credential proxy (references/mcp-cli.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "Atlas connects a service it doesn't bundle in two ways: an app on the Connectors page (`AskToConnect` shows its Connect card), or the service's hosted MCP server (Streamable HTTP), which the user adds on the Connectors page under Custom MCP connections; its tools then come through `SearchAppActions` and `RunAppAction` (the `using-custom-mcp` skill). Atlas can't add one from the chat or hold a key for a script." — In SKILL.md: The skill never stated Atlas's real routes (skills/using-custom-mcp; desktop/src/renderer/app/connectors/CustomMcp.tsx) (audit-muse custom-connector-setup 1).
- "`SearchAppActions` shows what connected apps can do, and `AskToConnect` with a `query` searches the apps the user could connect." — In SKILL.md: GetDynamicTools finds tools in this run; connected apps' operations come from SearchAppActions, and AskToConnect's search mode lists the apps the user could connect (audit-muse custom-connector-setup 8).
- "Every step below needs a registered `custom.<provider>` connection and its surrogate. Atlas reaches a hosted MCP server through the `using-custom-mcp` skill instead." — In references/mcp-cli.md: Every step of this file depends on the registered connection and surrogate Atlas lacks, so one can't-do line at the top covers the steps left unmarked (audit-muse custom-connector-setup 4).
- "To correct a built-in skill for this user, copy it whole into a personal version with `UpdateSkill` (action write) and fix it there; `UpdateSkill` (action delete) returns to the default." — In SKILL.md: A personal skill saved under a built-in's name replaces it for this user, and UpdateSkill (action delete) puts the built-in back (UpdateSkill (action write), UpdateSkill (action delete)) (audit-muse custom-connector-setup 6).
- "To correct a built-in skill for this user, copy it whole into a personal version with `UpdateSkill` (action write) and fix it there; `UpdateSkill` (action delete) returns to the default." — In references/amendments.md: A personal skill saved under a built-in's name replaces it for this user, and UpdateSkill (action delete) puts the built-in back (UpdateSkill (action write), UpdateSkill (action delete)) (audit-muse custom-connector-setup 6).

## Replaced

- "then pin the version and keep it under `work/custom-connectors/custom.<provider>/`." → "then pin the version. For a public API that needs no key, a script in the terminal works; keep it with `PublishFile` when it will be needed again." — In SKILL.md: The cloud computer holds no user tokens, and a work/ folder belongs to its task (prompt_text.py CLOUD_CONTINUATION) (audit-muse custom-connector-setup 2).
- "- To reach an MCP server, follow [MCP-backed CLIs](references/mcp-cli.md). Start from the [MCP client template](templates/mcp_client.py) (missing), which turns the server's operations into `list-tools` and `call-tool` commands." → "- To reach an MCP server, have the user add it on the Connectors page under Custom MCP connections and use the `using-custom-mcp` skill. [MCP-backed CLIs](references/mcp-cli.md) describes a command-line route that needs the credential proxy." — In SKILL.md: The command-line route needs the credential proxy and a registered custom.<provider>; Atlas reaches MCP servers through using-custom-mcp (audit-muse custom-connector-setup 3).
- "- Complete the connector guide from its template with the setup details, verified commands, inputs, outputs, pagination and recovery. Label an operation you have not run as untested, and delete the template comments." → "- Save what you learned, with the setup details, verified commands, inputs, outputs, pagination and recovery, as a personal skill with `UpdateSkill` (action write). Label an operation you have not run as untested." — In SKILL.md: Connector guides are built in and Atlas can't create one; a personal skill is where the lesson goes (audit-muse custom-connector-setup 5).
- "Offer to build a connector when the user will repeat the work." → "Offer to connect it when the user will repeat the work: an app on the Connectors page, or its MCP server under Custom MCP connections." — In SKILL.md: Atlas can't build a connector (audit-muse custom-connector-setup 7).

## Replaced

- "Connect a service Atlas does not bundle through its API or MCP server, and save the connector doc and any reusable skill." → "When the user wants Atlas to work with a service it has no app for, mentions that service's API or MCP server, or asks 'can you connect to X' when X isn't on the Connectors page, read this before you look for a route or write a script. To connect an app Atlas lists, use add-connector." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools"; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename.
