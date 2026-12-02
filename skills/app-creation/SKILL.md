---
name: app-creation
description: "When the user wants an app, a web page, a calculator or another small tool built or changed, or asks you to make something in Lovable, Replit or Vercel, read this before you write any code or open a builder: who will use it decides between a private Atlas page and a hosted app. A report or dashboard to read is canvas."
---

# App Creation

## Decide what to build

- Find out who will use the app, what they need to do with it and what a good result looks like. Start with the smallest version that completes that job end to end.

- Look for an existing app, page or project before building a new one. Extend what the user already has unless it cannot meet the need.

- Choose where the app lives from who will use it and whether it saves data:
  - An Atlas page (`WriteDocument` with an `.html` file, everything inline) opens as a preview beside the chat for the user alone. It can't load anything from the internet, fetch new data or save what's entered.
Atlas can't do this step yet: public pages
  - An Atlas page can be shared as a public link, where every visitor runs it alone.
Atlas can't do this step yet: apps that save data
  - An Atlas app (`artifact.create_web_fullstack`) saves data and can refresh live data, but it runs privately for the user and has no public link.
  - A hosted builder such as Lovable, Replit, Zite or Vercel fits an app that other people must use and that saves what they enter, or one that needs a custom domain, a team or an existing codebase.

- When the request needs both a public link and saved entries, explain the tradeoff and let the user choose before building anything.

## Build it

- For an Atlas page, write its whole code as `WriteDocument`'s content, with scripts, styles, fonts and pictures inside the file. Change it with `WriteDocument` (mode edit). A page that must start saving data, or an app that must be shared, needs a new artifact of the other kind, and saved data does not carry over.

- For a hosted builder, follow its connector docs and keep the project, app or deployment IDs it returns. Make changes in the user's existing project rather than creating a parallel one.

- When implementing a supplied design, inspect the project's components, tokens and assets first. Read the design's structure alongside a screenshot, then translate it into the project's framework and responsive layout system.

- Keep content that comes from data or props dynamic. Use the original assets in their intended positions rather than redrawing them, and never use a screenshot as the implementation.

- Keep implementation details out of the app's own copy unless they help its user decide something.

## Check that it works

- Test the main flow the way its user will, then the empty, loading and error states, the relevant screen sizes and basic accessibility.

- A successful build does not prove the app works. Confirm the result from the running app or the live deployment.

- For a hosted app, check the deployment status and run the main flow on the returned URL with a computerUse Subagent through Task before reporting it live. After an interrupted deployment, check the existing job before starting another.

- When the user reports that an Atlas page misbehaves or asks how it behaves, read its source (copy it with `CopyToCloudComputer`, then `Read`), or open it in the cloud browser to see it run.

## Deliver it

Atlas can't do this step yet: public pages
- Publish a page with `artifact.share` only when the user asks for a public link, and give them the exact URL it returns.

- Tell the user which kind they have, such as a private Atlas app, a public page or a hosted deployment, and whether it is a preview or the published version.

- List anything the user still needs to do, such as connecting an account, adding a domain or approving a publish.

- Publish or deploy a hosted app only when the user asks for it: `RunAppAction` shows the exact change for review before it runs, as the `using-hosted-mcp-engineering` skill says.

## Available connectors

- GitHub (the `using-github` skill) for code, issues and pull requests in a repository the app lives in.

- Figma (the `using-figma` skill) for design context, tokens and assets to implement a supplied design.

- Replit (the `using-hosted-mcp-engineering` skill) for creating, updating and publishing a hosted app from a description.

- Lovable (the `using-hosted-mcp-engineering` skill) for building, editing and deploying a hosted app and reading its code.

- Vercel (the `using-hosted-mcp-engineering` skill) for deployments, build and runtime logs, domains and project settings.

- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills.

- If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has.

- Zite (the `using-zite` skill (missing)) for building and publishing an app with its own database.

- Wix (the `using-hosted-mcp-productivity` skill) for changing or publishing an existing Wix site.

- Webflow (the `using-hosted-mcp-productivity` skill) for a Webflow site.

- Framer (the `using-hosted-mcp-design` skill) for a Framer site.

## Websites

- Use a computerUse Subagent through Task for a builder the user already works in that has no connector here, such as [Squarespace](https://www.squarespace.com/) or [Bubble](https://bubble.io/). Give the task the project name and the exact change, and have it confirm that the change saved or published.

- Use a connected builder's website only for what its connector lacks. Connecting a custom domain in Lovable or Replit is one example when `SearchAppActions` shows no domain operation.

- Airtable (the `using-airtable` skill) and [Glide](https://www.glideapps.com/) can turn the user's existing table or spreadsheet into a simple app for a team.

## Alternatives for better results

- Ask one question when the audience is unclear. Whether the app is only for the user or open to others decides which kind to build.

Atlas can't do this step yet: apps that save data
- Prototype privately as an Atlas app, then move to a hosted builder once the user wants other people to use it.

- A form, a shared spreadsheet or a tracker can meet a simple collection need with less to maintain than an app.

- Improve the app from real use. Ship the core flow, watch where the user gets stuck, then add features.
