# What changed

This package is Atlas's own pptx skill, with ebr-value-deck-builder's `pptx-compat` merged in
(`.scratch/template-skills/spec.md`, Merges) as the section "A deck a script made" (first called "A deck a helper made"): the round-trip
and reopen check after any script-made deck, as decided. SOURCE.json's entry marked `merged` names
the template, its creator and the file it fed.

## Deleted

Nothing was deleted.

## Added

- "A deck made with python-pptx can render correctly in LibreOffice and still trigger PowerPoint's repair dialog or fail to import into Google Slides. Run this on every deck a script made before handing it over:" — the "Why this exists" paragraph, cut to its cause and its rule; WriteDocument's own decks don't need it.
- "A deck WriteDocument made needs none of this: its result is its check. This section is only for a deck made by a python-pptx script run on the cloud computer (a skill's helper through RunSkillHelper, or your own script with Shell). Without a cloud computer there is no terminal and no such deck: make the deck with WriteDocument instead, and never write a test deck to find out." — "Helper" is Atlas's word for a Subagent, so a knowledgeWork Subagent read "every deck a helper made" as its own, tried a terminal it didn't have and wrote three probe decks (2026-11-03 verification, issue 63). The section now says which decks it covers and what to do with no cloud computer.
- "1. Round-trip: convert the saved file through LibreOffice headless to pptx again (`soffice --headless --convert-to pptx --outdir <dir> <file>`) with Shell on the cloud computer. Use the converted file as the deliverable." — step 2; LibreOffice and python-pptx are on the cloud computer (infra/cloud-computer/provision.sh).
- "2. Verify: reopen the converted file with python-pptx and check the slide count, that every slide has its title, and that images and charts are still present. Check the first and last slide with CheckDocument." — step 3; "Render the first and last slide to PNG and look at them" becomes CheckDocument, which renders a made file and looks at its pages.
- "3. If the customer uses Google Slides, say in the delivery note that the file imports via File, Import slides, and that charts arrive as images if native chart import fails." — step 4, as captured.
- "4. Deliver the converted pptx, and a PDF export from the same LibreOffice run when the user asked for one." — step 5, "the owner" as the user.
- "Never deliver the pre-round-trip file. If LibreOffice is unavailable, say so plainly and deliver the raw pptx with a warning about PowerPoint's repair dialog rather than silently skipping the step. Keep the brand fonts; substitute only when a font is missing on the machine and say which one was swapped." — the Rules, "the fonts from the brand kit" as the brand fonts.

## Not taken

- "1. Generate the deck with python-pptx as usual and save it." — this skill already says how a helper makes a deck.
