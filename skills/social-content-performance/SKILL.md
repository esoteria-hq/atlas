---
name: social-content-performance
description: "When the user asks how their posts are doing, which posts worked best, how a launch landed on Instagram, LinkedIn, X, YouTube or another network, or what to post next, read this before you pull any numbers. Writing or posting content is social-publishing."
---

# Social Content Performance

## Scope the question

- Identify the network, the account and what the user wants to learn, such as which posts reached the most people, how a launch landed or what to post next. Settle the reporting period and timezone before fetching anything.

- Analyze only accounts the user manages. Take the account from the connector's own account list, ask which one to use when several fit, and stop when a named account is not returned rather than substituting another.

- Comparisons with competitors, peers or industry norms are a separate question; public figures cannot fill a gap in the user's private metrics.

## Gather the evidence

- Retrieve the posts in scope with their publication times and permalinks, then the metrics the question needs. Use the connector's metric definitions and display names rather than labels from memory.

- Keep each metric at the level it was returned. Account totals do not describe one post, daily reach does not add up to unique people across a period, and a missing value is unknown rather than zero.

- Keep reach, impressions, views, engagement and conversions distinct, each with its own denominator. Separate organic from paid results and keep follower and non-follower breakdowns when they are returned.

- Use only the account's own data as evidence about its performance. Web results, social search, outside benchmarks and remembered figures do not count.

## Find what actually worked

- Compare like with like, matching format, post age, period and audience basis. Note when a post had paid support or reached an unusual audience.

- Review the complete eligible set before calling a post the best, ranking posts or computing an average. One strong post is an example, not a formula.

- Separate how often a format was used from how well it performed. Do not infer causes, audience intent, sensitive traits or algorithm behavior from a correlation.

## Recommend the next step

- Lead with the answer and support each finding with the values compared. Follow [Presenting social results](references/presenting-results.md) for the format, post labels, links and scope statement.

- Tie one or two next experiments to the user's objective, with what to measure and when to look again. Promise no outcome.

- When a requested metric does not exist at the requested level, say so and offer the nearest available measure without presenting it as the same thing.

- Report consent, account-linking and eligibility errors as they are. Do not retry a policy denial or work around it with another tool.

- Analysis does not authorize publishing or changing a campaign. Use the `social-publishing` skill or the `advertising-campaigns` skill when the user wants to act on the findings.

## Available connectors

- Instagram (the `using-instagram` skill (missing)) for the user's posts with likes and comments, account insights and metric definitions.

- Facebook (the `using-facebook` skill (missing)) for managed Page insights, Page post metrics and the reactions and comments on personal posts.

- Threads (the `using-threads` skill (missing)) for the user's posts, post insights, top posts and account insights.

- YouTube, TikTok, LinkedIn and X public reads (`ReadYouTubeItem`, `ListTikTokVideos`, `ListLinkedInCompanyPosts`, `ListXUserPosts`) give the public views, likes and comments on the user's own posts; reach, impressions and follower splits need the network's analytics site.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- Upload-Post (the `using-upload-post` skill (missing)) for post and platform analytics across the networks connected to Upload-Post.

- vidIQ (the `using-vidiq` skill (missing)) for YouTube channel, video and subscriber analytics.

- Buffer and Postiz, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for the performance of posts published through them.

## Websites

- Open a network's own analytics with a computerUse Subagent through Task when no connector covers that network, measure or period. Give the task the exact account, period and timezone, and have it return each figure with its metric name and any export it produced.

- [YouTube Studio](https://studio.youtube.com/) for YouTube channel and video analytics.

- [TikTok Studio](https://www.tiktok.com/tiktokstudio/) for TikTok account and post analytics.

- [LinkedIn](https://www.linkedin.com/) for the analytics of company Pages the user administers.

- [Pinterest Analytics](https://analytics.pinterest.com/) for Pin and board performance.

## Alternatives for better results

- Join content results to business outcomes with the user's own website, lead or sales records when they share access. Without that evidence, report engagement as engagement rather than business impact.

- Compare each post with the account's own baseline for the same format rather than with industry averages.

- Offer a follow-up review with `UpdateRoutine` with action "create" when results need time to mature, such as a video's views over its first week.
