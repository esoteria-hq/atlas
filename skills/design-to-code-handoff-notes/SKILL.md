---
name: design-to-code-handoff-notes
description: "When a frame or spec is going to an engineer or a coding job (\"hand this design off to engineering\", \"map this frame to our components\", \"build this screen from the Figma\"), read this first: map the Figma components to the code's, give values in the stack's terms, the behaviour the design can't show and the open questions, then hand it to a coding job when the user wants it built. Exact values from a frame are frame-to-build-spec's; transitions and easing are motion-and-prototype-notes'."
---

Inputs: a spec you already wrote (the `frame-to-build-spec` skill) or a frame (ReadFigmaFile), the stack the engineers build in, and the code's existing components when a repo or a paste is available.

1. Map each Figma component in the frame to the code component that already exists, naming the file or path when you can see the repo. Anything with no match is marked new.
2. For every mapped component, write the props an engineer needs: variant, size, state, and content slots, in the naming the stack uses.
3. Translate the values into that stack. Tailwind gets the class or the nearest token, CSS gets custom properties, SwiftUI and Compose get their own type and spacing names. When a Figma value has no clean equivalent, say so and give the raw value.
4. Write the behavior a design cannot show: what happens on submit, what the loading state waits on, the error copy, what the empty state says, focus order, and what a screen reader should read.
5. Pull in the motion rows (the `motion-and-prototype-notes` skill) when the frame has prototype interactions, or say plainly that the motion is unspecified.
6. List the assets to export and where they should land.
7. Numbered open questions, each addressed to designer or engineer, each answerable in one line.

Output: a note an engineer can start from without asking a question first. Component map, props, values in stack terms, behavior, motion, assets, open questions.

When the user wants it built, the note is the brief: hand it to a coding job (CodingAgent launch on the Repository, with the frame's export in images; the `code-changes` skill).

Never invent a code component, a path, or a prop name you have not seen, and never call a design final. When Linear is connected, offer one issue per open question, filed with CreateLinearIssue for the ones the user picks. When Slack is connected, offer to post the note to the channel the engineers read; it goes out only through DraftExternalMessage's review card.

Save it in `design-handoff/`, the folder the `frame-to-build-spec` skill keeps in the Project selected for this work, with the frame name and the date.
