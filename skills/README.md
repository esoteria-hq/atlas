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
user asks with, and before which step, as Grok Bot's built-in skills' do ("When the user mentions
their calendar, a meeting, their availability … read this before you act"), not only what the
skill does; where a sibling skill overlaps, it says which is for what. `evals/skill_picking`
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

## Skills imported from Grok Bot and Muse

A package whose `SOURCE.json` names a source with origin `grok-bot`, `grok-plugin`, `grok-template` or `muse` copies that
product's text as captured (`.scratch/skills-upgrade/spec.md`, "Copying rules"). The source
lists the package files it fed (`files`), the PR, path and capture, and that the text is a
proprietary capture with no licence grant. Only names change, by the mapping table in
`tests/skills/import_rules.json`; a deleted line is quoted in `CHANGES.md` with why
(`- "<removed text>" — <why>`), an added Atlas line under `## Added` (`- "<added text>" —
<why>`; an unquoted bullet there notes a structural addition such as the frontmatter) and a
replaced passage under `## Replaced` (`- "<old>" → "<new>" — <why>`); a step Atlas can't do yet
gains the line "Atlas can't do this step yet: <capability>", from that file's fixed capability
list, and never names something on its `capabilities_atlas_has` list, which gives Atlas's route
instead; a link to a skill or file Atlas lacks ends "(missing)"; and two copies of one skill
(`one_copy`: `routines` and `writing-routines`) never ship together.
`tests/skills/test_imported_skills.py` and `test_fit_pass_checks.py` enforce all of it. The
checks can't see an addition CHANGES.md doesn't record: the captured text isn't in the repo
(SOURCE.json holds only its git blob, which a shallow CI checkout lacks), and a rename by the
table can't be told from an addition, since an `atlas` entry describes the route rather than
giving the literal replacement. A later import adds its names to the table (with `english` for plain English a name
collides with) and a capability only when a step needs one. The first batch is Grok's
add-connector, no-connector-fallback, sign-in, in-chat-forms, routines, skill-authoring,
learn-from-demonstration, canvas, unblock-research and vault, plus `using-github`'s
`references/reviews.md` from Grok's source-control. Grok's code-changes and the rest of
source-control follow for coding jobs (`.scratch/coding-agents/spec.md`): Cursor's cloud agent is
a coding job (`CodingAgent`), GitHub is the one provider, Cursor's Origin, Projects and worker
pools are left out, and source-control points at `using-github`'s reviews.md, so those rules ship
once. Grok's deck workflow came later as `slides`
(the main agent's: outline, template, storyboard, groups, fix, finish) and `slides-executor`
(`subagent_only`, the knowledgeWork Subagent's procedure for each phase), with WriteDocument's
slide layouts, tables, charts and speaker notes in place of Grok's office kit; `pptx` stays the
skill for WriteDocument's deck shape. Muse's work skills follow: documents,
email-management, task-management, messaging, knowledge-organization, wide-research,
file-hosting, form-design, app-creation, custom-connector-setup, translation and forget, each
with every captured GUIDE and reference file in Muse's layout (`documents/pdf/GUIDE.md`); a link
between a package's files is package-relative, as `Skill`'s `file_path` takes it. Atlas's
`docx`, `pdf`, `xlsx`, `pptx` and `text` stay beside `documents`, whose format links point at
them. An imported file whose Python code block ruff would reformat is excluded in
`pyproject.toml`, so the captured code stays as it was.

Grok's skills are brought up to date from a newer capture the same way. On 19 Nov 2026 every
Grok Bot skill whose text had changed was re-copied from Grok Bot 1.2.3's served skills
(PR #166, `updates-2026-11-19/live/skills-all/`), and its 11 new site guides came in: Delta,
American, Alaska, JetBlue, Frontier, Air Canada, Allegiant, Marriott, Booking.com, Redfin and
Zillow. A refresh merges three texts: the capture SOURCE.json names, Atlas's copy and the new
capture. SOURCE.json then names the new capture, and CHANGES.md describes the package against it,
dropping any entry for text Grok removed itself; a short section may say what changed in Atlas
since the last copy. Atlas's chat sends every browser step to a computerUse Subagent and pastes the
matching Dispatch snippet of a site guide into its prompt as written, as Grok Bot does
(`atlas/harness/delegating_prompt.py`), so a guide keeps Grok's dispatch wording (the subagent,
the Task text, MessageSubagent, StopSubagent) as captured, and page scripts run with RunBrowserCode. Grok's site guides now end each job with
short ground rules (stop at a sign-in, 2FA, captcha or payment and hand it back to the agent that
sent you); its rules for tabs and network errors moved into its browser helper's prompt, and
Atlas's computerUse prompt has them (`atlas/harness/subagent_type_text.py`), so the guides take
the short ground rules as captured. Grok's Microsoft Teams and shopping-connectors skills stay
out: Atlas has neither connection.

Muse's travel, home, money, health and media skills come in the same way: trip-planning,
flight-tracking, trip-transport, event-tickets, place-discovery, marketplaces, financial-planning,
mortgage-comparison, home-search, style-tryon, fitness-tracking, health-review, workout-planning,
generate-podcast (Muse's `generate_podcast`; a skill name takes no underscore), spoken-audio,
music-discovery, media-library and image-search. A Muse connector link names Atlas's
`using-<app>` guide where there is one and is otherwise marked missing. Muse's goal and tracking
monitoring runs on Atlas's routines and Open items; maps, text-to-speech, image generation, health
connectors, music playback, the photo library and image search are marked as steps Atlas can't do
yet.

Muse's selling and finance skills replace Atlas's own: business-finance replaces reconciliation and
invoice-collections, advertising-campaigns replaces paid-marketing, social-publishing replaces
social-content, and Muse's customer-outreach takes the name `lifecycle-email`, whose text it
replaces, so the campaign-pinned `cold-outreach`'s pointer still resolves.
social-content-performance, store-operations and smb-product-shots come in beside them. A replacing package's `SOURCE.json`
lists the removed names under `replaces`, and `Skill` asked for one of them says which skill
replaced it and lists that skill first.

Grok's 33 site playbooks are the site guides `site-<site>` (air-canada, airbnb, alaska,
allegiant, american-airlines, bestbuy, booking, costco, craigslist, delta, doordash, ebay, etsy,
expedia, facebook-marketplace, fedex, frontier, google-flights, instacart, jetblue, linkedin, luma,
marriott, opentable, realtor, redfin, resy, southwest, target, united, ups, usps, zillow). Grok wrote them for a main
agent that sends a browser subagent a Task. Atlas's browser subagent follows the snippet.
Use `RunBrowserCode` for its page scripts when available, and the guarded page reads for the
fallback. A script stops at a send so the normal browser approval check can handle it.

## Grok plugin skills

Grok Bot's plugin skills for a connector Atlas has come in as that connector's **connector
skills** (`.scratch/skills-upgrade/spec.md`, Addendum 2026-10-29), from the plugin capture in
PR #166 (`.scratch/grokbot-architecture/skills/plugin-skills/`: `manifest.json` and two zips). The
same copying rules apply, with these on top:

- The package is named `<app>-<skill>`, the app being the connector's id with hyphens, unless the
  plugin's name for the skill already starts with the app's (Slack's `slack-api` stays `slack-api`;
  its `block-kit` is `slack-block-kit`).
- `SOURCE.json` names the origin `grok-plugin`, the `plugin` id, the plugin's own name for the
  `skill`, the capture's zip and folder, the upstream link and every captured file with its
  `sha256` from the manifest. Every file of the captured folder is copied (SKILL.md, references,
  assets, scripts) and nothing else; Markdown (`.md`, and Cursor's `.mdc` rule files) takes the
  text edits, every other file stays byte-identical to the capture.
- A licence the capture holds for the plugin (a licence file or a frontmatter `license`) is named
  in `licence` with `licence_from`, and `THIRD_PARTY_NOTICES.md` names the plugin; otherwise the
  package is a proprietary capture with no licence grant.
- A step whose script needs a token or key, or a signed-in CLI, stays as captured: the user's
  secrets reach every command as `$NAME` (asked with `RequestSecret`), and any CLI stays signed
  in (docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md). A step needing
  a vendor MCP tool Atlas can't call, or a runtime `RunSkillHelper` doesn't run, gains a can't-do line
  (the missing feature, or "helpers RunSkillHelper doesn't run").
- A vendor MCP tool maps to how Atlas reaches that vendor, as its `using-<app>` guide says: its
  own tools (SearchNotion, SearchSlack and the rest) or `RunAppAction`/`CallDynamicTool`.

`tests/skills/test_imported_skills.py` checks all of it, and that every plugin package is a
connector skill of a connector Atlas has. To add a plugin: extract its folder from the capture into
a new empty directory, never running anything in it; copy each skill to `skills/<app>-<skill>/`
with its SOURCE.json; edit the Markdown by the rules, adding its vendor's names to
`tests/skills/import_rules.json` (and a capability only when a step needs one); write each
CHANGES.md; add the package names under the connector in `_CONNECTOR_SKILLS`
(`atlas/tools/skill_guides.py`); and run the import tests.

The first batch is Notion's 14 (plugin `404-notion-workspace`: create-database-row, create-page,
create-task, database-query, find, knowledge-capture, meeting-intelligence,
research-documentation, search, spec-to-implementation, tasks-build, tasks-explain-diff,
tasks-plan, tasks-setup) and Slack's 8 (plugin `674-slack`: slack-api, block-kit, slack-cli,
create-slack-app, slack-docs, slack-messaging, slack-search, test-slack-app). Neither plugin ships
a script or a licence in the capture.

The second batch is Glean's 20 (`734-glean` and `58732520-glean-dev-docs`), Mailgun's 15
(`53566285-mailgun-cursor`), Figma's 14 (`657-figma`), Ramp's 14 (`32766883-ramp`), Stripe's 10
(`408-stripe`) and Firecrawl's 10 (`789-firecrawl`). Glean's `search`, `read_document` and
`employee_search` become the Glean connector's search, get_documents and find_people on
RunAppAction; its other tools, Figma's MCP tools and Mailgun's Validate, Inspect and account
tools carry their own can't-do lines, and the Ramp, Firecrawl and Stripe CLIs carry "CLI sign-ins
on the cloud computer". Figma's eight `scripts/*.js` are Plugin API code for Figma's `use_figma`,
not helpers. Ramp's capture holds an MIT licence (`THIRD_PARTY_NOTICES.md`); the rest hold none. A
captured text file over the skill scan's 65,536 characters would block its whole package, so it
stays out, listed under `not_copied` in SOURCE.json with its sha256 and its links marked
(missing): only figma-use's Plugin API typings (`references/plugin-api-standalone.d.ts`).
The third batch is every other plugin of a built connector: 105 skills from 24 plugins (ActiveCampaign 6, AgentMail 9, Airtable 8, Apify 5,
Apollo 4, Atlassian 13 from `717-atlassian`, `6391-forge-skills` and
`49981383-atlassian-twg-cli`, Bright Data 6, Canva 6, ClickUp 3, Dataverse 8, Dropbox 6, Exa 3,
FullEnrich 9, Google 4 from its Drive, Docs, Sheets and Slides plugins, Link 2, Mercury 4, Miro 1,
monday.com 7, X 1). ActiveCampaign, Airtable, Dataverse and FullEnrich are MIT and three Forge
skills Apache-2.0 (THIRD_PARTY_NOTICES.md). The only scripts are Atlassian's: `jql_builder.py`
(stdlib, runs under `RunSkillHelper`) and the Forge skills' helpers, which need a signed-in `forge` CLI.

`tests/skills/grok_plugin_skills.json` lists every skill of each built connector's plugin with its
captured files and hashes, from the capture's manifest; the import tests check each is imported as
its connector's connector skill with exactly those files (a file left out under `not_copied`
still by its hash), so no skill of a built connector's plugin goes missing.

## Template skills

Skills from the bot templates of Grok Bot's marketplace come in as **Template skills**
(`.scratch/template-skills/spec.md`): the skill, never its bot, memory or routines (but two routines, below). The 90
templates are captured in `.scratch/template-skills/capture/`.

- A package is built from the capture and a fit file listing every edit, by
  `.scratch/template-skills/import_template_skill.py`; the fit files are in
  `.scratch/template-skills/fits/`.
- `SOURCE.json` names the origin `grok-template`, the `template`, its `share_id` and `creator`, the
  template's own name for the skill (`skill`), its `category` and every template it appeared in
  (`appearances`). It came with no PR, so it names none.
- The name is the template's in kebab-case, unless that name only makes sense inside its bot.
- The prompt lists a Template skill on its own line like any bundled skill; its category is only
  its `SOURCE.json`'s record of where the marketplace filed it.
- State the template's bot kept in its own folder lives in a file in the Project selected for the
  work.
- A helper a template wrote as a code block inside a skill moves into the package's `scripts/`
  byte for byte (fit `scripts`), listed in `SOURCE.json` `files` with its sha256, and its steps
  run it with `RunSkillHelper`: startup-qa-bot's `qa.py` is product-walk's `scripts/qa.py`, run
  through Atlas's `scripts/qa.sh`, which keeps its state in one folder of the cloud computer.
- A template skill merged into another package arrives as a section or a `references/` file, and
  the receiving package's `SOURCE.json` gains a source for it marked `merged`, naming the files it
  fed; `CHANGES.md` lists what was taken and what was dropped. A skill split between two packages
  is recorded in each, and its manifest entry's `into` lists both. That source makes the import
  checks apply to those files, even in a package of Atlas's own.
- Nine of Atlas's skills gave way to Template skills, each successor's `SOURCE.json` naming the one
  it replaces: edit-a-draft (copy-editing), draft-for-a-channel (copywriting),
  page-audit-and-refresh-plan (seo), keyword-and-question-research (content-strategy), site-audit
  (conversion-optimization), weekly-competitor-brief (competitive-research), launch-plan
  (launch-planning) and office-ops-ledger (operations). lead-qualification keeps its name, since
  campaigns pin it and select it by name, with leadsworth's "Score and qualify leads" as its text.
- The Engineering and Product bots' skills came in with coding jobs
  (`.scratch/coding-agents/issues/15-grok-bot-s-engineering-and-product-bot-skills.md`), Cursor's
  cloud agent read as a coding job: engineering-playbook; engineering-loop-setup,
  decompose-into-coding-jobs, chase-coding-work, pr-attribution and engineering-digest (Engineering
  Lead); software-engineering-router, triage-and-reproduce, smallest-code-change,
  babysit-a-pull-request, test-before-merge and monitor-in-production (the SWE bot);
  enterprise-ac-fail-gate (QA bot); proto-codebase and proto-build; design-to-code-handoff-notes
  and motion-and-prototype-notes (figma bro); and enterprise-binding-prd-cut (PM bot). Their
  category is Engineering where the marketplace filed the template there. Two routines came as
  well, each source saying it is a routine: the Nightly Audit Engineer's is the skill
  nightly-code-audit, and QA bot's post-merge check is a section merged into
  enterprise-ac-fail-gate.

`tests/skills/grok_template_skills.json` holds the decided outcome of every one of the 446 captured
skills in scope: imported under a name, merged, waiting for a capability, or left out. The import
tests hold the bundled skills to it for each ticket that has landed.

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
A connector skill ("Grok plugin skills", above) is listed the same way, from the table beside it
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
