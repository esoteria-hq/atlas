# Skills

Skill, UpdateSkill and RunSkillHelper. Moved from `atlas/tools/AGENTS.md`.

`Skill`, `UpdateSkill` and `RunSkillHelper` are general run tools. `Skill` is Grok Bot's
`Skill {name?, query?}`: a `name` loads that skill (its SKILL.md body without the frontmatter, as
Grok Bot's returns it; `file_path`, one of its files, never the import records CHANGES.md,
SOURCE.json or `licenses/`, which it neither lists nor loads), whether the
prompt's Skills section lists it or not; a `query` returns the best ten loadable skills as
`- name: description` lines ending "Call Skill with one of these names to load it." and
loads nothing, ranked as `GetDynamicTools`'s word search ranks tools (`word_ranking`); a name
no skill has gets
the closest ten the same way, except a removed bundled skill's name: the bundled skill whose
`SOURCE.json` lists it under `replaces` is named in the message and leads the list (an older chat,
routine or personal skill may still name `reconciliation`, now `business-finance`). Save requires an
explicit user request, and a lasting change the user asks for in how a kind of work is done is
one; a change for the work at hand alone is not. A lasting change to a built-in brief is its
personal version too, which loads wherever the skill does (`docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md`); Brief notes are retired, and
`UpdateBriefNotes` keeps only list, set_meetings, which meetings get a pre- or post-meeting
brief, and set_crm {on}, whether a write-up brings its Deal update (`brief_notes.updates_crm`, on
until switched off; `brief_execution._crm` tells the write-up run, and a rewrite changes nothing
more; off or on a rewrite the run has no EditCrmRecord and `write_up_crm` refuses its other CRM
changes) (add, edit and remove answer where the change goes now). `UpdateSkill` takes any name and
saves the skill under its valid form
(`management.saved_name`: lowercase, each run of other characters one hyphen, trimmed, cut to 100;
"Daily standup" is `daily-standup`), rewriting SKILL.md's `name`, and its result says in words
what was saved ("Saved the user's daily standup skill.", never an id or the name as code); a name
with no letter or number is refused. Written from a name, description and body, it keeps the other
frontmatter of the skill it writes over (a brief's `sources` among them), as Grok Bot's keeps keys it
doesn't use. `UpdateSkill` removes the user's own
package: a skill they made is gone, and where a built-in or checkout skill has that name, that one
applies again. `UpdateSkill` (`toolsets.SAVES_SKILLS`) work only in the user's own
conversation, their chat or their reply on a card (`RunKind.own_conversation`, by the run's
kind): no other kind, a helper, Compose or work Atlas started, is offered it
(`offered_toolsets.OfferedToolsets`), and its handler refuses it there too; scripts execute in
cloud tasks only, `RunSkillHelper` taking only the file types in `skill_execution.HELPER_RUNTIMES`
(`.py`, `.js`, `.sh`). A connector skill (`skill_guides.connector_skills`, Grok Bot's plugin
skills for a connector) is listed only while its connector is connected; `Skill` reaches it
by name or query either way. `WriteDocument`
and `CheckDocument` use authorized source bytes and disposable native workers: `source` is a
skill template (`skill`, `file_path`) or any file in the file shape (`file_shape.file_bytes`;
`{id}` from calls made before it still names a published file), and an edit publishes a new
file, the user's message file never changing (only a cloud text file can be overwritten, and a
OneDrive Word or PowerPoint Drive file's content replaced by a follow-up, `docs/guides/tools/published-files.md`). Recheck task
ownership/Stop before publication and report each check status honestly. New XLSX header tables
wrap text, size rows, freeze headers, filter the contiguous table before its first blank row,
and turn valid whole HTTP(S) source URLs into hyperlinks; malformed URL text stays as written.
Numeric inputs remain numbers; formulas
require genuine recalculation and expected-cell checks. Prefer this supported path over custom
scripts/package installs when it covers the requested workbook. See
`docs/specs/2026-10-11-atlas-skills-and-file-creation.md`.
