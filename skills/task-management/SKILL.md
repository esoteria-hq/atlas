---
name: task-management
description: "When the user mentions their to-do list or tasks in Todoist, Asana, Linear, Jira, Google Tasks or another task app, or asks to add, update, finish or review tasks, read this before you create or change any. A reminder at a set time is writing-routines."
---

# Task Management

## Keep the user's list separate from yours

- `TodoWrite` is your own checklist for the work in front of you. Never put the user's tasks there or read it as their list.

- The user's tasks live in their task app. Use the one they already use, and check its connection before saying a task does not exist.

- Without a task app, Atlas can still carry a commitment for the user, such as a follow-up, or a lasting aim, as an Open item (`UpdateOpenItems`) with its check-again time, and a reminder at a set time with `UpdateRoutine` with action "create". A simple personal list can live in Apple Notes (`MacWriteNotes` (action create)) or the user's notes app.

## Capture a clear task

- Search for an existing task before creating one, so each commitment has one record.

- Title the task with its next concrete action, such as "Email Dana the signed lease". Link or note its source, such as the email, message or meeting it came from.

- Keep a project separate from its tasks, and a recurring routine separate from one-off work. Split a task only when its parts can be done separately or one unblocks another.

## Set dates, owners and priority

- Use a due date only for a real deadline, and a start or scheduled date for planned work. Keep the user's timezone, and check that a recurrence lands on the days they meant.

- Some apps store only a date. Do not promise a time of day or an alert the app cannot give.

- Assign a task only to someone in the workspace who owns it, and ask when responsibility is undecided. Use high priority sparingly, so urgent work still stands out.

## Update and close

- Read the current task before changing it, and keep unrelated labels, watchers, links and description text. Expect comments, mentions and reassignments to notify other people.

- Mark a task complete only when its result is achieved. Otherwise record what remains and what blocks it.

- Check the saved result. After an uncertain write, read the task before retrying, because the first attempt may have succeeded.

## Review the workload

- For a review, start with overdue and due-soon work, then blocked tasks and anything without a next step.

- Suggest dropping, deferring, delegating or combining work that no longer serves the goal. Confirm before changing many tasks at once.

## Available connectors

- Todoist (the `using-todoist` skill) for personal tasks, projects, labels, filters and reminders.

- Asana (the `using-asana` skill) for team projects with owners, due dates, dependencies and comments.

- Linear (the `using-linear` skill) for software issues, cycles, priorities and projects.

- Google Tasks (the `using-google` skill, through `SearchGoogleMethods`) for simple date-based lists in the user's Google account, when `SearchGoogleMethods` finds its methods.

- Microsoft To Do (the `using-microsoft` skill, through `SearchMicrosoftMethods`) for tasks in a Microsoft account.

- Jira (the `using-atlassian` skill) for a team's issues.

- Notion (the `using-notion` skill) to read task databases kept in a Notion workspace.

Atlas can't do this step yet: Notion database rows and properties
- Add a task to a Notion database and set its Status, Owner or Due.

- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills.

- If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has.

- Remember The Milk (the `using-remember-the-milk` skill (missing)) for tasks, lists, tags and location reminders in a Pro account.

## Websites

- Use a computerUse Subagent through Task for a task app without a connector, signed in to the user's account. Give it the list or project, the exact task wording, dates and assignee, and have it report the saved task.

- [Trello](https://trello.com/) for an existing board, or Trello (the `using-hosted-mcp-productivity` skill) when it is switched on and connected.

- [TickTick](https://ticktick.com/) for the user's TickTick lists.

- [iCloud Reminders](https://www.icloud.com/reminders/) for Apple Reminders lists.

- On the user's Mac, read Apple Reminders with `Shell` (with the Mac's machineId); changing them still needs the website.

- [Asana](https://app.asana.com/) only to open task attachments, which the Asana connector cannot read.

## Alternatives for better results

- Block time on the calendar for an important task whose due date keeps slipping, with the `scheduling` skill.

- Update teammates in a comment on the task itself rather than a separate message, so the history stays in one place.

- When moving tasks between apps, use the target app's import, then spot-check dates, recurrence and assignees.
