# Support workflows

- Triage: search tickets, read the selected ticket and its recent threads, identify customer,
  priority/status and department. Distinguish an internal comment from a customer reply.
- Create: search for the contact first; select a permitted department, set the subject and
  required fields, create one ticket and read back the returned ID.
- Update: verify the current ticket, apply only requested status/priority/assignment changes,
  then read back those fields. Do not guess allowed values or assignee access.
- Reply: inspect the thread and all final recipients, keep EMAIL channel, and prepare the
  exact requested message. Follow Atlas's action card; verify the new thread after execution.
- Internal note: use add_comment with isPublic=false, inspect the final text and verify the
  comment's returned visibility. Do not call a public comment private.
- Permission/refusal: 403 may be a department or agent privilege restriction; a different API
  scope cannot override it. Ask for the right account rather than trying another portal.

Original Atlas guide: the recovered Zoho Desk catalog declared no source skill files.
