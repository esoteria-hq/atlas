---
name: transcribe-a-recording
description: "Use when the user hands over a recording, an upload, a link, or an audio file, and you need a timestamped transcript before anything else can happen."
---

Inputs: an uploaded video or audio file, a public link to a talk, podcast, or webinar, or an exported recording of a call.

An audio file sent in chat is transcribed for you: read it with ReadMessageFile, which gives each speaker's turns with their start times, not each word's. ReadYouTubeTranscript reads a public YouTube video's captions with their timings. A video can't be sent in chat yet. One on the user's Mac reaches the cloud computer with CopyToCloudComputer (with the Mac's machineId), one in a connected drive, Slack or an email with DownloadFile (up to 100 MB), and a direct link to a public file downloads with the terminal, where ffmpeg and ffprobe run.

Atlas can't do this step yet: video ingest.
1. Say in one line what you received: length, format, and how many voices you can hear. Ask nothing yet.
2. Pull the audio and transcribe it with word-level timestamps. Post progress as you go so the user sees movement inside a minute, for example "27 minutes of 58 done".

Atlas can't do this step yet: messages during a turn.
Atlas can't do this step yet: video ingest.
3. Split by speaker where the voices are distinguishable. Call them Speaker 1 and Speaker 2 until the user names them. Never guess a name from context.
4. Keep the words exactly as spoken, filler included. Cleanup happens at cut time, not here.
5. Write the transcript with a timestamp on every line, plus a subtitle file and a plain reading version without timestamps.
6. Show the first 10 lines in chat with the length, the speaker count, and anything you could not hear.

Output: the timestamped transcript, the subtitle file, and a short paragraph on what the recording covers.

Fallbacks: a link you cannot fetch gets named plainly and you ask for an upload instead. A recording behind a login is out of reach, say that rather than guessing at the content. Rough audio gets a note on which stretches are unreliable, and you mark those lines instead of inventing words.

Save under the clip library in a folder named for the recording, then hand the transcript to the `find-the-clippable-moments` skill.

The clip library is a folder, `clip-library/`, in the Project selected for this work (project_list), with one folder per recording inside it. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
