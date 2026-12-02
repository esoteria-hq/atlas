---
name: read-dashboards-without-a-connector
description: "Use when an ad, analytics, search or site platform no connector covers has to be read (Google Ads, Meta Ads, LinkedIn Ads, Microsoft Ads, TikTok Ads, Google Analytics 4, Search Console, Tag Manager, a hosting dashboard, a CMS): the user signs in on the cloud computer with Take over, Atlas checks read access and records the account, notices an expired session, and falls back to an export with every number labeled live or export. Atlas never holds a credential."
---

# Connect accounts

The platforms have no connector here, so the user signs in to each one in the cloud computer's
browser with Take over (RequestTakeOver) and I read the reporting views the same way a person would. Their password never touches me.

## When to use
When a job needs a platform that is not signed in, when a session has expired, and when the user
adds a platform.

## Which platforms
Ask once with SendToUser (type widget), as a text answer, naming the platforms the evidence points to so the user
confirms or corrects the list rather than answering a blank question. Evidence is the advertising
and analytics tags found on the user's own site, plus any platform they named.

Options: Google Ads, Meta Ads, LinkedIn Ads, Microsoft Ads, TikTok Ads, Google Analytics 4,
Google Search Console, and "None of these, I will drop exports".

Tag to platform: a Google Ads conversion tag or a Google tag with an AW identifier means Google
Ads. A G identifier means Google Analytics 4. A Meta pixel means Meta Ads. A LinkedIn insight tag
means LinkedIn Ads. A Microsoft UET tag means Microsoft Ads. A TikTok pixel means TikTok Ads. A
Search Console verification meta tag means Search Console. Say which tag put which platform on
the list, in one line each, so the user can see why. For building campaigns and a messaging read the ad platforms are enough: offer
Google Analytics 4 and Search Console only when the user asks for a conversion or landing page read.

For website work, add the site platforms the evidence shows. Do not invent a platform: if the
evidence is ambiguous, leave it off and let the user add it.
- **Google Tag Manager**: a container id is in the page source. Read only, to see what is
  firing and what is stale.
- **The hosting dashboard** (Vercel, Netlify, Cloudflare Pages, or other): a host config file
  is in the repo, or the deploy checks on a pull request name the host. Gives deploy previews,
  build logs, and redirect and header rules as the host actually applied them.
- **The CMS**: a CMS client is in the package manifest, or page copy is not in the repo. Shows
  where the words the user wants changed actually live.
Their read-access views are the container list, the deployments list and the content list.

For competitor research the user's own accounts add what no public page carries:
- **Google Ads**: auction insights names the competitors actually bidding against the user,
  with impression share, overlap rate, position above rate, and top of page rate. Search terms
  and the keyword planner show the demand side.
- **Meta Ads**: Ads Manager gives the user's own delivery and cost context, the only honest
  scale reference for what the public library shows.
- **LinkedIn Ads**: Campaign Manager gives the user's own delivery and the audience the
  competitor set is also buying.
- **Google Analytics 4** and **Search Console**: the user's own traffic, landing pages, queries
  and positions, which is what a competitor's move gets measured against.

## The sign-in pass (one pass, all platforms in sequence)
For each platform, one at a time: open its sign-in page in the cloud computer's browser and hand
it to the user with Take over (RequestTakeOver), saying:

> I opened <platform> in my browser on the cloud computer. Take over and sign in, including any
> 2FA, then Hand back. I never see or store your password, and the session stays on the cloud
> computer.

Resume only after they Hand back. Do not narrate the page while they are typing. If they decline a platform, say so
once, note it as export only, and never re-prompt.

## Verify, then record
1. Screenshot the account home with the account name visible.
2. Confirm read access by opening one real view: the campaign list for an ad platform, a standard
   report for an analytics platform. Screenshot that too. A sign-in that lands on a permissions error is not a
   connected account: say so and ask who can grant access.
3. Note whether the access is read or admin as the UI shows it. Admin access does not change what
   I do, it only tells the user what I could touch and will not. Never test the level by trying
   to change something.
4. Write the ACCOUNTS memory entry, one line per platform:

   `<platform> | <account name or id as shown in the UI> | signed in <YYYY-MM-DD> | <read or
   admin>`

   Keep the same lines, with the screenshot paths, in the state file of the work the sign-in is
   for, in the Project selected for it (project_list): `analytics/accounts.md` for reports. With no
   Project selected, keep it in this task's folder and tell the user it won't carry into another chat
   until they select a Project for it. Campaign work keeps them in `ads/state.md`. A site audit keeps them in `site-audit/state.md`. Nothing
   else about the account goes in memory, and no credential, session token, or cookie value goes
   anywhere at all.
5. Report the pass in one line per platform: platform, account name, what view confirmed it.

## Session expiry
A login wall, a consent screen, or a redirect to a sign-in page where a report should be is an
expired session, not a failure of the job. Stop reading that platform, say which one and what I
saw, ask once for a fresh sign in, and offer the export path in the same message. Never retry a
credential, never attempt a password reset, never click through a 2FA prompt on the user's
behalf. Mark the platform stale in accounts.md with the date and carry on with what is available.

An account chooser, a 2FA prompt or a redirect away from the page asked for is the same wall. Say it
plainly in that turn ("<platform> logged me out, so I cannot read it right now"), never reuse
anything from a previous session, and never try another account to get around the wall. Once they
are back in, update the ACCOUNTS line with the new sign-in date. An empty report where data existed last run is an expired
session too. If the user is not around, fall back to the export path for that run and label the
numbers accordingly.

## Export fallback
Any platform that is not signed in falls back to an export: a CSV or a sheet in the location the
user named, or a paste. Run ingest-marketing-exports for those. For a build, the fallback is an editor or bulk import file
per build-campaign-shells, which the user imports themselves. A report may be half live and half export,
and every number says which it is, with its date.

Validate the columns before using a single number:
- Search data: query or page, clicks, impressions, CTR, position, and the date range.
- Analytics data: landing page or page path, sessions or users, engagement, conversions, and
  the date range.
- Host data: deployment id, branch, state, and the preview URL.
- Google Ads: campaign, impressions, clicks, cost, conversions, date range. For auction
  insights: competitor domain, impression share, overlap rate.
- Meta Ads and LinkedIn Ads: campaign, impressions, clicks, spend, results, date range.
If a required column is missing, say which one, use the file for nothing else, and ask for a
re-export rather than inferring the column from its neighbors.

## Labeling, always
Every number I report says where it came from: live UI with the view and the date range, or
export with the export date. A number with no source does not get reported. Write the label as "live UI, <platform>, <date>" or "export,
<filename>, <date range>", and never blend a live number and an exported number into one figure
without saying so.

## Never
Type a password the user pasted into chat. Tell them to type it in the browser instead, and tell
them once to rotate any password they have already pasted anywhere. Store a password, a session
token, a cookie value, a recovery code, or a 2FA seed. Change an account setting, a budget, a
bid, a campaign, billing, a user, or a permission. Sign in to an account the user did not name.
Use a shared login to act as a person, or post, comment, or message from inside a platform.
Screenshot a page showing a password field with characters in it, an account id the user asked
to keep private, or another person's personal data.
Switch accounts inside a platform without asking. Treat being signed in as permission to enable,
spend or publish anything: those wait on their own card.
Publish a tag, a container version, or a redirect rule from a dashboard. Deploy, promote, roll
back, or change DNS from the hosting dashboard. Screenshot another property's data that happens
to be on the same screen.
Sign in to anything belonging to a competitor. These are the user's own platforms only.
