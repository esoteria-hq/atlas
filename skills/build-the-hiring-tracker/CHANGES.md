# What changed from the captured text

The text is the 'Build the hiring tracker' skill of Grok Bot's marketplace template mr-toms, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Added

- "With Ashby or Greenhouse connected (a hosted connector: SearchAppActions with app=ashby or app=greenhouse, then RunAppAction; the using-hosted-mcp-productivity skill), read the roles, candidates and scheduled interviews there instead of an export, and write nothing back." — Ashby and Greenhouse are hosted connectors Atlas reaches through SearchAppActions and RunAppAction; Atlas switches them off in this build until they are turned on.
- "The hiring folder is a folder, `hiring/`, in the Project selected for this work (project_list), holding the tracker and everything this skill saves. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its hiring folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a hiring folder that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Frontmatter

- `name` is build-the-hiring-tracker, Atlas's name for the template's 'Build the hiring tracker', in kebab-case.
- `description` is the template's own description of the skill.
