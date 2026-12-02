# What changed from the captured text

The text is the 'connect-accounts' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The platforms have no connector here, so the user signs in to each one inside my browser and I read the reporting views the same way a person would." → "The platforms have no connector here, so the user signs in to each one in the cloud computer's browser with Take over (RequestTakeOver) and I read the reporting views the same way a person would." — Atlas reads a signed-in platform in the cloud computer's browser; the user signs in there through Take over.
- "At setup Beat 2, when a job needs a platform that is not signed in, when a session has expired, and when the user adds a platform." → "When a job needs a platform that is not signed in, when a session has expired, and when the user adds a platform." — The template's setup skill, which ran this as a step, isn't imported.
- "## The platform widget Multi-select, allowCustom, pre-checked from evidence rather than from a blank question. Evidence is the advertising and analytics tags found on the user's own site, plus any platform they named." → "## Which platforms Ask once with SendToUser (type widget), as a text answer, naming the platforms the evidence points to so the user confirms or corrects the list rather than answering a blank question. Evidence is the advertising and analytics tags found on the user's own site, plus any platform they named." — Grok's bot showed a pre-checked multi-select widget; Atlas asks with SendToUser (type widget), whose choices pick one, so the list goes in the question for the user to confirm or correct.
- "Say which tag pre-checked which box in one line each, so the user can see why." → "Say which tag put which platform on the list, in one line each, so the user can see why." — The list is in the question, not a widget's boxes.
- "For each checked platform, in one message: > I opened <platform> in my browser. Take control and sign in, including any 2FA. I never see or > store your password, and the session stays on my computer. Wait for them." → "For each platform, one at a time: open its sign-in page in the cloud computer's browser and hand it to the user with Take over (RequestTakeOver), saying: > I opened <platform> in my browser on the cloud computer. Take over and sign in, including any > 2FA, then Hand back. I never see or store your password, and the session stays on the cloud > computer. Resume only after they Hand back." — The user signs in on the cloud computer's screen through Take over and Atlas resumes only after Hand back; RequestTakeOver ends the turn, so each platform is its own hand-off.
- "Keep the same lines in /workspace/analytics/accounts.md with the screenshot paths." → "Keep the same lines, with the screenshot paths, in the state file of the work the sign-in is for, in the Project selected for it (project_list): `analytics/accounts.md` for reports. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in the Project selected for the work.
- "Run ingest-exports for those." → "Run ingest-marketing-exports for those." — Atlas's name for the template's ingest-exports.

## Frontmatter

- `name` is read-dashboards-without-a-connector, Atlas's name for the template's 'connect-accounts': the template's connect-accounts would read as Atlas's own connector setup; this skill has the user sign in to a platform no connector covers so Atlas reads its dashboards in the cloud computer's browser, and site-audit already names it so.
- `description` was rewritten: the template's spoke of its platform widget and the bot; Skill finds a skill by its description, so it names the platforms and the jobs.

## Merged: performance-marketer's `connect-accounts`

Performance Marketer's copy is the same skill for building and reading ad campaigns. Its rule that the ad platforms alone serve a messaging read, its permissions-error and access-level checks, its fuller session-expiry signs and plain wording, its build fallback and its never-switch-accounts and signed-in-is-not-permission rules come in; its widget, handoff wording and password rules, which the base already has, don't.

## Added

- "For building campaigns and a messaging read the ad platforms are enough: offer Google Analytics 4 and Search Console only when the user asks for a conversion or landing page read." — Performance Marketer's widget rule: the messaging read is click-through rate from the ad platform itself.
- "A sign-in that lands on a permissions error is not a connected account: say so and ask who can grant access." — Performance Marketer's check the base lacks.
- "Never test the level by trying to change something." — Performance Marketer's access-level rule.
- "Campaign work keeps them in `ads/state.md`." — Performance Marketer kept its ACCOUNTS lines in its ads state file, now in the Project.
- "An account chooser, a 2FA prompt or a redirect away from the page asked for is the same wall. Say it plainly in that turn ("<platform> logged me out, so I cannot read it right now"), never reuse anything from a previous session, and never try another account to get around the wall. Once they are back in, update the ACCOUNTS line with the new sign-in date." — Performance Marketer's session-expiry signs, wording and rules the base lacks.
- "For a build, the fallback is an editor or bulk import file per build-campaign-shells, which the user imports themselves." — Performance Marketer's build fallback; build-campaign-shells is Atlas's name for its build-shells.
- "Switch accounts inside a platform without asking. Treat being signed in as permission to enable, spend or publish anything: those wait on their own card." — Performance Marketer's Never lines the base lacks; in Atlas spending waits on its card.

## Not taken

- "If they paste a password into chat, do not use it: tell them to type it into the browser instead, and tell them to rotate that password, because it is now in a chat log." — The base's Never says the same.
- "Screenshot the wall, cropped so no entered email is visible." — Screenshot refuses a protected sign-in window, so the wall is described, not pictured.
- "Ask once for a sign in on my computer, offer the export path in the same message, then proceed with whatever is available and name the gap." — The base's Session expiry and Export fallback say the same.
- "Change account settings, billing, users, or permissions, on any platform, for any reason." — The base's Never says the same.

## Merged: website-ops's `connect-accounts`

Website Ops' copy reads site platforms. Its Tag Manager, hosting dashboard and CMS evidence with the view that proves each, its export column lists and re-export rule, its source labeling and its never-publish or deploy-from-a-dashboard rules come in; its Search Console and GA4 entries, sign-in handoff and ACCOUNTS format, which the base already has, and its setup-beat and state-length lines don't.

## Added

- "For website work, add the site platforms the evidence shows. Do not invent a platform: if the evidence is ambiguous, leave it off and let the user add it. - **Google Tag Manager**: a container id is in the page source. Read only, to see what is firing and what is stale. - **The hosting dashboard** (Vercel, Netlify, Cloudflare Pages, or other): a host config file is in the repo, or the deploy checks on a pull request name the host. Gives deploy previews, build logs, and redirect and header rules as the host actually applied them. - **The CMS**: a CMS client is in the package manifest, or page copy is not in the repo. Shows where the words the user wants changed actually live. Their read-access views are the container list, the deployments list and the content list." — Website Ops' platforms the base lacks, with the evidence and the proving view for each.
- "A site audit keeps them in `site-audit/state.md`." — Website Ops kept its ACCOUNTS lines in the site audit's state file, which site-audit reads from the Project.
- "Validate the columns before using a single number: - Search data: query or page, clicks, impressions, CTR, position, and the date range. - Analytics data: landing page or page path, sessions or users, engagement, conversions, and the date range. - Host data: deployment id, branch, state, and the preview URL." — Website Ops' export columns.
- "If a required column is missing, say which one, use the file for nothing else, and ask for a re-export rather than inferring the column from its neighbors." — Website Ops' re-export rule.
- "## Labeling, always Every number I report says where it came from: live UI with the view and the date range, or export with the export date. A number with no source does not get reported." — Website Ops' labeling rule.
- "Publish a tag, a container version, or a redirect rule from a dashboard. Deploy, promote, roll back, or change DNS from the hosting dashboard. Screenshot another property's data that happens to be on the same screen." — Website Ops' Never lines for site platforms.

## Not taken

- "First run, at the second half of Beat 2." — The template's setup skill isn't imported.
- "Keep it under 480 characters." — A limit of the bot's own state file.
- "**Google Search Console**: the site has a verification tag, or the domain is live and indexed." — The base's tag list covers Search Console and GA4; what each gives a site audit is in site-audit.

## Merged: market-researcher's `connect-accounts`

Market Researcher's copy reads the user's own platforms for competitor research. What each platform adds to that research, its Google Ads (with auction insights), Meta and LinkedIn export columns, its empty-report expiry sign and export run when the user is away, its label format and no-blending rule, and its never-a-competitor's-account rule come in; its setup beats, widget and handoff, which the base already has, don't.

## Added

- "For competitor research the user's own accounts add what no public page carries: - **Google Ads**: auction insights names the competitors actually bidding against the user, with impression share, overlap rate, position above rate, and top of page rate. Search terms and the keyword planner show the demand side. - **Meta Ads**: Ads Manager gives the user's own delivery and cost context, the only honest scale reference for what the public library shows. - **LinkedIn Ads**: Campaign Manager gives the user's own delivery and the audience the competitor set is also buying. - **Google Analytics 4** and **Search Console**: the user's own traffic, landing pages, queries and positions, which is what a competitor's move gets measured against." — Market Researcher's What each platform adds, for competitor research.
- "An empty report where data existed last run is an expired session too. If the user is not around, fall back to the export path for that run and label the numbers accordingly." — Market Researcher's further expiry sign and its run without the user.
- "- Google Ads: campaign, impressions, clicks, cost, conversions, date range. For auction insights: competitor domain, impression share, overlap rate. - Meta Ads and LinkedIn Ads: campaign, impressions, clicks, spend, results, date range." — Market Researcher's export columns for the ad platforms.
- "Write the label as "live UI, <platform>, <date>" or "export, <filename>, <date range>", and never blend a live number and an exported number into one figure without saying so." — Market Researcher's label format and blending rule.
- "Sign in to anything belonging to a competitor. These are the user's own platforms only." — Market Researcher's Never line the others lack.

## Not taken

- "Multi-select, allowCustom, shown once in Beat 2 of setup and again whenever the user adds a platform" — The template's setup skill and widget; the base asks with SendToUser (type widget).
- "The bot's surfaces are public pages and it delivers a full weekly brief, messaging matrix, and strategy read with no platform signed in at all." — About the bot, not the sign-in.
- "Screenshots of the UI view used are the evidence, per capture-and-report." — evidence-media holds the screenshot rule for every report.
- "- GA4: date, channel or source, sessions, users, conversions." — Website Ops' analytics and search columns, already taken, cover GA4 and Search Console.
