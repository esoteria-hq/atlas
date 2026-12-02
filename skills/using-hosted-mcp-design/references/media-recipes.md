# Media recipes for fal and Higgsfield

Images, edits, memes, looping avatars, and short videos through the fal or Higgsfield connection (references/fal-ai.md, references/higgsfield.md). Generation uses the user's credits there: say so, and ask before a run that spends more than they expect. Open asks get 2 or 3 parallel variants.

## fal

Find the endpoint and its inputs with SearchAppActions before calling it. Defaults:
- Images and edits: fal-ai/nano-banana-pro and fal-ai/nano-banana-pro/edit.
- Exact text, posters, UI copy: openai/gpt-image-2 and openai/gpt-image-2/edit, run on fal.
- Photoreal or a strong style: the newest Flux on fal.
- Motion: the newest Kling or Seedance image-to-video.
- Voice, voice clone, lip-sync: search by task.

Files sent to fal or Higgsfield become public links, so never upload private data.

## Higgsfield

Defaults: higgsfield-ai/soul/v2/standard for stills, bytedance/seedance-2.0/image-to-video for motion (image_url, end_image_url, generate_audio false for loops).

## Images

Product shots and UI art start from real screenshots as references. Characters, comics, and meme remakes: name the layout and reuse the same references for consistent characters. Mangled text: rerun the edit with the exact text in quotes, then GPT Image 2 edit on fal, then rebuild the text yourself over the image as an .html page made with `WriteDocument`, and say so.

## Loops and avatars

1. Square still, subject centered with margin, plain background.
2. Image-to-video from the still (also the end frame where the model allows), 5 seconds, a small idle motion (blink, bob, sway), no camera move.
3. Make it seamless and export mp4, gif and webp at 512 px with ffmpeg in the terminal, and say when one is too big.
4. Send the gif and webp.

## Video

Remakes and restyles: Seedance or Kling video-to-video, one shot at a time, with a shot list in the Project selected for this work when longer. Voiceover: text-to-speech on fal, then join it to the video with ffmpeg. Join shots with ffmpeg and check the result before sending it.
