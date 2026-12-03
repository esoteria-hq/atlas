# Atlas runtime skills

These are product instructions loaded by Atlas, separate from coding-agent skills in `.claude/skills/`.
Bundled PDF, DOCX, XLSX, PPTX and text packages ship in the wheel and server release.
`frontend-design` (Anthropic's, Apache-2.0, see its SOURCE.json) guides the look of any web page,
HTML report, dashboard or other frontend Atlas builds for the user.

Personal packages live in `$ATLAS_HOME/skills/<name>/SKILL.md` (`~/.atlas/skills` by default).
Ask Atlas in chat to inspect, save, reset or change a reusable workflow. Packages and Projects
remain internal; there is no Skills page. The existing skill importer preserves complete
personal replacement and version checks. Personal files survive bundled updates.

A package needs YAML frontmatter with nonempty `name` and `description`. The description is the
one line the model picks a skill from, so a bundled skill's says when to load it, in the words a
user asks with, and before which step ("When the user mentions their calendar, a meeting,
their availability … read this before you act"), not only what the skill does; where a sibling skill overlaps, it says which is for what. `evals/skill_picking`
measures how often a chat loads the right skill. Optional
`requires_tools` lists existing Atlas tools (a tool's old name, `atlas.tool_names`, still counts
as the tool in a personal skill); a bundled skill names every tool, there and in its words, by
its name now, as `scripts/rewrite_skill_tool_names.py` writes it and
`tests/skills/test_skill_tool_names.py` checks. `packages` lists Python pip requirements used only
when running a Python helper, inside a task-local venv. Unknown metadata is retained as data;
it cannot add tools. Supported helper entrypoints are `scripts/*.py`, `.js` and `.sh`.
References, scripts, templates and assets are loaded on demand and are not independent skills.

Explicit `skills.external_dirs` in profile config adds local read-only roots (maximum 16).
Selected cloud Projects and authorized checkouts discover `skills/`, `.atlas/skills/` and
`.agents/skills/`. They are refreshed for each run and cached only for desktop inspection;
cache presence never authorizes another task. Project precedence applies within the selected
scope, then personal, then bundled. Ambiguous names require their source-qualified id.
Disable applies across future loads, including ongoing conversations. Removing a bundled or
Project package disables it; Atlas never deletes its source files.

Limits: 256 packages looked for in each personal or project root (bundled skills are never
bounded), 256 files/folders per package, 512 KiB per member and 8 MiB total (base64 imports fit
the existing 16 MiB socket limit). No count limits what the prompt lists: its Skills section is
held to 2% of the model's context window, built-in skills always listed (Template skills' and
connector skills' descriptions cut first when it is over, each cut keeping its "Use when…"
sentence where it can, with a line under the list saying descriptions were cut), and `Skill`
loads any skill by name.
Traversal, symlinks, malformed frontmatter and stale replacement versions are refused.
Version checks cover supporting assets as well as SKILL.md. Helpers execute only in the cloud
sandbox; listing/loading a package never installs dependencies or executes scripts.

Helper assets transfer through bounded task file writes, with SHA-256 checks before execution; they are never embedded in shell command arguments. Invalid selected Project packages remain visible with the reason they cannot load. Converted/inspected documents report an unavailable content comparison when expected source content has not been compared.

UTF-8 frontmatter supports LF and Windows CRLF line endings; imports retain original bytes.

## Imported skills

A package whose `SOURCE.json` names a source with origin `built-in`, `plugin` or `template` is an
imported skill: its text came from another skill library, with only tool, product and path names
changed to Atlas's, by the mapping table in `tests/skills/import_rules.json`. The source lists the
package files it fed (`files`). A step Atlas can't do yet gains the line "Atlas can't do this
step yet: <capability>", from that file's fixed capability list, and never names something on its
`capabilities_atlas_has` list, which gives Atlas's route instead; a link to a skill or file Atlas
lacks ends "(missing)"; and two copies of one skill (`one_copy`: `routines` and
`writing-routines`) never ship together. `tests/skills/test_imported_skills.py` and
`test_fit_pass_checks.py` enforce all of it. A later import adds its names to the table (with
`english` for plain English a name collides with) and a capability only when a step needs one. An
imported file whose Python code block ruff would reformat is excluded in `pyproject.toml`, so the
code stays as it came.

A replacing package's `SOURCE.json` lists the skills it replaced under `replaces`, and `Skill`
asked for one of them says which skill replaced it and lists that skill first.

The site guides `site-<site>` are written for a main agent that sends a browser Subagent a Task.
Atlas's browser Subagent follows the snippet. Use `RunBrowserCode` for its page scripts when
available, and the guarded page reads for the fallback. A script stops at a send so the normal
browser approval check can handle it.

### Plugin skills

A vendor's skills for a connector Atlas has come in as that connector's **connector skills**:

- The package is named `<app>-<skill>`, the app being the connector's id with hyphens, unless the
  vendor's name for the skill already starts with the app's (Slack's `slack-api` stays
  `slack-api`; its `block-kit` is `slack-block-kit`).
- `SOURCE.json` names the origin `plugin`, the `plugin` id, the vendor's own name for the
  `skill`, the upstream link and every source file with its `sha256`. Every file of the vendor's
  folder is copied (SKILL.md, references, assets, scripts) and nothing else; Markdown (`.md` and
  `.mdc` rule files) takes the text edits, every other file stays byte-identical.
- An open licence is named in `licence`, and `THIRD_PARTY_NOTICES.md` names the vendor's
  repository with its licence text.
- A step whose script needs a token or key, or a signed-in CLI, stays as it came: the user's
  secrets reach every command as `$NAME` (asked with `RequestSecret`), and any CLI stays signed
  in (docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md). A step needing
  a vendor MCP tool Atlas can't call, or a runtime `RunSkillHelper` doesn't run, gains a can't-do
  line (the missing feature, or "helpers RunSkillHelper doesn't run").
- A vendor MCP tool maps to how Atlas reaches that vendor, as its `using-<app>` guide says: its
  own tools (SearchNotion, SearchSlack and the rest) or `RunAppAction`/`CallDynamicTool`.

To add one: copy each skill to `skills/<app>-<skill>/` with its SOURCE.json; edit the Markdown by
the rules, adding its vendor's names to `tests/skills/import_rules.json` (and a capability only
when a step needs one); add the package names under the connector in `_CONNECTOR_SKILLS`
(`atlas/tools/skill_guides.py`); and run the import tests. `tests/skills/plugin_skills.json` lists
every skill of each built connector's plugin with its files and hashes; the import tests check
each is imported as its connector's connector skill with exactly those files.

### Template skills

**Template skills** come from bot templates: the skill, never its bot, memory or routines.

- `SOURCE.json` names the origin `template`, the `template`, the template's own name for the skill
  (`skill`), its `category` and every template it appeared in (`appearances`).
- The prompt lists a Template skill on its own line like any bundled skill, and an over-budget
  list cuts its description first (`skill_guides.cut_first`).
- State the template's bot kept in its own folder lives in a file in the Project selected for the
  work.
- A helper a template wrote as a code block inside a skill moves into the package's `scripts/`
  byte for byte, listed in `SOURCE.json` `files` with its sha256, and its steps run it with
  `RunSkillHelper`.
- A template skill merged into another package arrives as a section or a `references/` file, and
  the receiving package's `SOURCE.json` gains a source for it marked `merged`, naming the files it
  fed. That source makes the import checks apply to those files, even in a package of Atlas's
  own.

`tests/skills/template_skills.json` holds the decided outcome of every template skill in scope:
imported under a name, merged, waiting for a capability, or left out.

## Business workflows and provider usage

Every built-in connector has an Atlas-authored `using-<provider>` guide and supporting
`references/workflows.md`; provider underscores become hyphens in guide names.
`using-connected-apps` supplies shared account, permission, pagination and verification rules.
`using-custom-mcp` covers selected hosted servers. Operation discovery links only usable,
unambiguous effective guides.
The prompt lists a connector guide only while the user has its connector connected
(`atlas/tools/skill_guides.py`, `connector_guides`): a provider's guide with any connection to it,
`using-sales-apis` with any app the shared app tools reach, and a `using-hosted-mcp-<category>`
guide with a hosted MCP server of that category. The table lives in code, not in the packages,
because campaigns pin a guide's bytes. A connect or disconnect mid-chat arrives in the "skills
changed" note. Every guide still loads by name and through a tool result's `usage_guide`.
A connector skill ("Plugin skills", above) is listed the same way, from the table beside it
(`connector_skills`). `using-connected-apps` is listed once any app is connected and
`using-custom-mcp` once an MCP server is (a catalog one included, since it covers hosted MCP tools
too); Atlas's own service guides are listed whenever their tools are offered. Skills stay internal and load through the same registry in chat,
helpers, Compose and routines; they do not install a CLI or expand the connected account's grants.
See [current connector guidance](../docs/specs/2026-10-26-current-connector-guidance.md).

The bundled library includes 28 curated sales, marketing, legal, finance, data, customer-service
and operations packages adapted from the pinned upstream sources in each SOURCE.json. Applicable
licenses accompany each package. Only authored Atlas references and explicitly reviewed helper
assets ship; upstream CLI/MCP installations, raw supporting trees and provider defaults do not.

Two packages are Atlas's own writing, each SOURCE.json citing what every claim rests on:
`about-atlas` answers what Atlas is, can do and how it works, and `payment-check` checks each
invoice for a duplicate, an earlier payment and a look-alike sender before Atlas recommends paying
it, ending it in pay, hold and reconcile, or hold for possible fraud.

Using-provider packages explain the supported connectors' prerequisites and results.
They are guidance; exact live schemas, enabled operations, selected accounts and execution guards
remain authoritative. API and MCP apps use the same apps_api_search/apps_api_call interface.
Native Apollo, Clay, Instantly, HubSpot, Salesforce and Pipedrive share the same discovery route.
Their guides and using-sales-apis explain the broader catalogue, exact action review and actual
account permissions. Convenience tools retain their narrower workflow semantics. See
[connected sales API coverage](../docs/specs/2026-10-16-connected-sales-api-capabilities.md).

A connected tool can perform several operations or return several results. Preserve each result's
evidence, leave missing requirements outstanding and honor the user's provider/account choice.
SaveAppProspects retains observed connected-app results without an Apollo-only identity or a CRM.
Email presence never establishes verification. Stacked work uses the user's vendor credits with
no Atlas dollar quote. Atlas's own service (Stackless: Atlas's lookups and Atlas mailboxes on a
Sales quote) is a Profile's only where the server and the Profile are set up for it, so these
packages say it runs only where it is offered for this user, and the prompt says whether it is.
Four using-guides explain it (`using-sales-quotes`, `using-atlas-lookups`,
`using-business-address`, `using-atlas-mailboxes`); each lists its tools in `requires_tools`, so
it loads only there.

`using-atlas-lookups` also covers every pinned Blitz operation exposed through concrete
data partner tools: complete search filters, waterfall, job postings, profile/reverse
enrichment, domain resolution, employee distributions and free service utilities. Discovery
returns the same guide with each operation. Paid job searches and enrichment use their own
quote lines; `ReadPartnerResult` reads complete retained results without another charge.

See [the implementation behavior](../docs/specs/2026-10-13-atlas-stacked-business-workflows.md).
