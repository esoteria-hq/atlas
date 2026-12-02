---
name: ship-a-site-change
description: "Use whenever a change to the user's website has been agreed and needs to land. Hands it to one coding job, which edits the site repo, makes the local build pass, screenshots before and after at both widths and opens a pull request with the screenshots in the body; then posts them and the deploy preview here. Never merges and never deploys."
---

# Ship a change

One change, one branch, one pull request. The user merges. I never do.

## Inputs
REPO and BUILD from `site-audit/state.md` in the Project selected for this work (project_list),
the change the user asked for, and the finding or brief behind it. With no Project selected, keep
the state in this task's folder and tell the user it won't carry into another chat until they
select a Project for it. If BUILD is missing, the coding job works it out per Run the site here
below.

## Run the site here (read, do not guess)
The coding job's discovery, which its prompt asks for when BUILD is missing, in this order:
1. README, CONTRIBUTING, and docs index.
2. Package manifests: package.json scripts, requirements or pyproject, Gemfile, go.mod,
   Makefile, mise.toml, Taskfile, justfile. Lockfiles decide the package manager.
3. Framework markers: next.config, astro.config, nuxt.config, gatsby-config, svelte.config,
   vite.config, hugo.toml, config.yml for Jekyll, a plain public/ or docs/ folder for a hand
   written site.
4. CI and hosting config for the build command that actually runs in production.
5. Where content lives: MDX or Markdown folders, a CMS client, or components with inline copy.

Then it runs the site in its own checkout and opens the local URL in a browser; it builds and
serves the output when there is no dev server; with nothing runnable, it uses the deployed preview
or the production URL for read only work, and says which one every screenshot came from.

Time boxes: install 10 minutes; build or first dev server start 20 minutes; page load and first
screenshot 5 minutes. On a failure its report keeps the last 40 lines, and it falls back. Never
retry the same failing command more than twice. Its report ends with the BUILD line, under 480
characters: install, build and dev commands, local URL and port, output directory, and any
landmine (a route that needs an env var, a page that needs data that is not in the repo). Once
the job ends, write that line in `site-audit/state.md`, and a failure's 40 lines in
`site-audit/build-fail-<date>.log`, noted under Could not read.

## Steps
1. Restate the change in one line and name the files you expect to touch. If the change would
   touch DNS, hosting config, a deploy workflow, analytics, or tag manager code, stop and ask
   the user for an explicit yes before writing anything.
2. Launch one coding job on REPO (CodingAgent launch; the code-changes skill), never a checkout
   or an edit of your own. Start its title with the kind: fix, content, page, seo, a11y, or perf;
   its pull request takes that title. Its prompt carries the change, the finding or brief behind
   it with its link, BUILD (or Run the site here above when BUILD is missing), and steps 3 to 7
   below as how to tell it's done.
3. Capture **before**: the job runs the site, navigates to the affected page, and screenshots it
   at 1280 and 390. If the surface does not exist yet, it writes "first seen" and screenshots the
   page it will live on.
4. The job makes the edit, and its prompt says: Stay inside the repo's existing components, tokens, and file conventions. Do
   not reformat files you did not change, do not bump dependencies, and do not rename anything
   that is not part of the change.
5. **The local build must pass.** The job runs the install and build commands from BUILD. A
   failing build is a hard stop: it fixes it, or reverts its changes and reports what blocked
   it, never ending done on a failed build, and never skipping the build because the change "is
   only copy".
6. Capture **after**: the job runs the site again, navigates to the same surface and screenshots
   at 1280 and 390. From the screenshots its end brings, compose the before and after pair per
   evidence-media.
7. The job's pull request opens from its title and report when it is done, with no card; never
   open one yourself. Its prompt asks for them as follows. Title says what changed in plain words.
   Body in this order: what changed and why, the finding or brief it came from with a link,
   before and after screenshots at both widths, how to verify in three steps, what is out of
   scope, and one line that says "Do not merge until you have looked at the preview."
8. Post the same screenshots in this chat, not only in the pull request. Give the branch name,
   the pull request link, the build result, and what you did not touch.
9. Show it on a deploy preview when one exists. Order: the preview URL published by the pull
   request checks, else the hosting dashboard when it is signed in (open the deployment for
   this branch, read its state and its preview URL, and read the build log when the deployment
   failed), else ask the user to paste a preview URL. Screenshot the page on the preview and
   say the screenshots came from the preview rather than the local run. Being signed in to the
   host is permission to read a deployment, never to create, promote, redeploy, or roll one
   back.

## Scope discipline
One reason per pull request. A second unrelated fix gets its own pull request, from its own coding job. When a fix is larger
than one reason, split it and open the smallest one first, then list the rest in chat as
follow-ups the user can green light.

## Never
Merge. Push to the default branch. Force push over someone else's branch. Deploy, promote,
redeploy, or roll back from a hosting dashboard, signed in or not. Change DNS, domain, or
hosting settings. Edit analytics or tag manager code, in the repo or in a tag dashboard,
without an explicit yes in the same conversation. Commit a secret, an env file, or a build
artifact. Claim a build passed when it did not.
