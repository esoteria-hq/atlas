---
name: "apprentice-recording-analysis"
description: "Use this when an expert's screen recording of their workflow needs turning into a step list split into rails and decision points."
---

# Apprentice recording analysis

Turn an uploaded recording, plus any transcript or narration, into a step list split into rails and decisions. Use this for recordings made anywhere, not only on this computer.

## 1. Intake
- Accept a screen recording uploaded in a one-to-one chat with Apprentice. Group chats may refuse video, so ask for a one-to-one upload, or have the requester upload it.
- If the video can't be stored or opened, ask for a transcript plus screenshots instead.

## 2. Sanity check
Pull 2 frames (about 20% and 70% in). Blank screen or the wrong task: ask for a redo before analyzing.

## 3. Watch
Use your video analysis tools. Ask for a play-by-play: starting state. Each action with a timestamp. Tools, documents and records touched. Values as placeholders. Ending state. It must never transcribe credentials or personal, health or financial details.

## 4. Classify
- **Rail:** a fixed template, form, record, checklist, script or tool action that is the same every time.
- **Decision:** the person judged (which option, approve or not, escalate or not).
- Every decision with no stated reason goes into the batched question list.

## 5. Output
One row per step, fed to **apprentice-blueprint-writer**:

`step · tool · rail|decision · action · input -> output · where the record lives · timestamp`

## 6. Clean up
Delete your working copy of the recording afterward unless the requester asked to keep it. Never claim you watched a video yourself. Cite the analysis timestamps.
