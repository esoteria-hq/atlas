---
name: social-publishing
description: "When the user wants a post, thread, reply or caption written for X, LinkedIn, Instagram, Facebook or another network, or wants something posted or scheduled, read this before you draft or publish. How past posts performed is social-content-performance."
---

# Social Publishing

## Plan the content

- Identify the account or Page, the audience, the goal of the post and when it should go out. Work from the user's brief, brand voice and existing material.

- For a series or content calendar, set a cadence the user can sustain and vary formats and themes. Place each post at a date and time in the audience's timezone, around launches, holidays and local events in the audience's market.

- Keep claims supported. Quote a private message or another person publicly only with their permission, and use the platform's paid-partnership label when a post is sponsored.

## Create the media and copy

- Choose the format that suits the network and the goal, such as a short vertical video, a carousel, a single image or a text post. Explain the choice briefly when the user has not set one.

Atlas can't do this step yet: generating video
- Start from the user's own photos and videos. Generate images or video with `GenerateImage`, `media.generate_video` or a creative connector, and use another creator's work only with permission.
- When Krea, fal.ai, Runway or HeyGen is switched on for this profile and connected (the `using-hosted-mcp-design` skill), generate through `RunAppAction`; generation can use the user's credits there.

- Adapt each version to its destination. Check aspect ratio and crop, media order, caption length, hashtags, alt text and link behavior against each network's own published limits.

- Confirm that each file is the final asset and that each link reaches the intended page.

## Draft a post or reply

- Ask nothing you can infer. The user's angle is the only thing worth asking about, and only when the item allows more than one.

- Match how they write. With past posts in hand, keep their sentence length, casing, and vocabulary. Without them, write plain and short and say you guessed at the voice.

- Give three drafts in different shapes: the flat statement, the one with a specific number or example, and the question. Each under 280 characters on X unless they asked for a thread.

- A thread gets a first post that stands on its own, then three to six posts of one point each, and a last post with the link. A reply stays under two sentences and adds something the original post did not say.

- Attribute anything you took from someone else's post, with the link. Never claim a number, a customer, or a result the user has not given you. Never write engagement bait, and never write a subtweet about a named person.

## Get approval for the exact post

- Show the user the exact text and media for each destination, with the account, audience and publication time, before anything is published or scheduled. When the user supplied the exact text and media, their request is that check.

- Treat approval as covering only what the user saw. A changed caption, crop, media order, audience or destination needs fresh approval.

- Subagents and routine runs prepare posts and never publish them, so publishing waits for the user's yes. Prefer the platform's own scheduling for a set time.

## Publish and verify

- Follow the connector's publishing sequence. An accepted upload is not a published post, so wait for media processing to finish and read the post back after publication.

- Never retry a publish command automatically. When a result is uncertain, look up the post or schedule first, because the first attempt may have published.

- Track each destination separately when posting to several networks, so recovering one failure cannot duplicate a post that already succeeded.

- Report a draft saved in the app, a scheduled post and a live post as different states. When editing a scheduled post, keep its identity and time unless the user asks to change them.

- Return each public link, or each scheduled time with its timezone, and name any destination that failed and why. Use the `social-content-performance` skill when the user later wants to know how the posts did.

## Available connectors

- Facebook (the `using-facebook` skill (missing)) for personal text posts, comments and replies, and Page drafts, posts and scheduling.

- Instagram (the `using-instagram` skill (missing)) for feed posts, reels, carousels and stories.

- Threads (the `using-threads` skill (missing)) for text and media posts, carousels and replies.

- Canva (the `using-canva` skill) for designing post images and resizing a design for each network.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- Facebook Internal (the `using-facebook-internal` skill (missing)) for personal photo and video posts, Group posts, Page posts with media and Page posting ideas.

- Upload-Post (the `using-upload-post` skill (missing)) for publishing and scheduling one post across several networks, including TikTok, LinkedIn and Pinterest.

- Runway, when switched on for this profile and connected (the `using-hosted-mcp-design` skill), for generating and editing video, product marketing videos and localized ads.

- HeyGen, when switched on for this profile and connected (the `using-hosted-mcp-design` skill), for presenter and avatar videos and translated versions of a video.

- Krea, when switched on for this profile and connected (the `using-hosted-mcp-design` skill), for generating images and video with a choice of models.

- Buffer, Postiz and Zernio, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for drafting, scheduling and publishing posts across the user's connected networks.

## Websites

- Use these with a computerUse Subagent through Task for networks without a connector. Carry the exact approved text, media files and publication time into the task, have it publish only that version and return the live link or scheduled time.

- Hand each network's sign-in to the user with Take over (`RequestTakeOver`) and carry on after Hand back. Attach media from the cloud computer with `AttachFileToElement`.

- [LinkedIn](https://www.linkedin.com/) for personal posts and posts from company Pages the user administers.

- [YouTube Studio](https://studio.youtube.com/) for uploading and scheduling videos.

- [TikTok Studio](https://www.tiktok.com/tiktokstudio/) for uploading and scheduling TikTok videos.

- [Pinterest](https://www.pinterest.com/) for Pins and boards.

- [X](https://x.com/) for posts on X.

- Use the [Facebook](https://www.facebook.com/) site, once the user signs in there.

- Use the [Instagram](https://www.instagram.com/) site, once the user signs in there. Delete a post only after the user confirms that exact post.

## Alternatives for better results

- Post when the account's own audience is most active, using its insights rather than generic best times.

- Repurpose one strong asset across networks with a native edit for each, rather than posting identical copies everywhere.

- Change one thing at a time across posts, such as the opening line, the format or the posting time, so the results show what made the difference.
