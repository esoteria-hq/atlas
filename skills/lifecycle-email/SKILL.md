---
name: lifecycle-email
description: "When the user wants to email, text or send a newsletter to their customers or subscribers, such as a promotion, an announcement or a win-back, or to see how that send did, read this before you choose recipients or write it. Cold messages to new prospects are cold-outreach."
---

# Customer Outreach

## Choose the audience and channel

- Establish the business account, the outcome the user wants and who should receive the message. A CRM segment, an email list and an automation trigger can each contain different people, so check the actual recipients.

- Choose the channel for the message and the audience. A newsletter or campaign suits a large opted-in list, a text suits a short time-sensitive note to people who agreed to texts, and a few personal emails from the user's mailbox often work better for a small group.

- Select recipients from the business's own records. Do not infer sensitive traits such as health, religion or finances to target people.

## Respect consent and opt-outs

- Send marketing email and texts only to people who opted in, or who have a relationship with the business that the user can point to. List membership alone is not consent.

- Exclude unsubscribed, suppressed and bounced contacts in every tool you use, including when an audience moves between platforms.

- Make every marketing message identify the business honestly, use a subject line that matches the content and keep the platform's unsubscribe link or STOP reply handling in place.

- Send texts at reasonable hours in each recipient's timezone.

- Check with the user before contacting anyone whose consent is unclear. Rules differ by country and channel, for example CAN-SPAM and TCPA in the US and GDPR in Europe, so use the platform's consent and compliance settings rather than working around them.

## Write the message

- Focus on what the recipient needs, use claims the business can support and give one clear next step.

- Check every personalization field against real data and set a sensible fallback for missing values. Verify the links, the sender name and address, and where replies will go.

- Preview the message or send a test to the user when the platform supports it.

## Get approval and send

- Show the user the final audience with its size, the exact content, the sender and the send time with its timezone. A campaign or any send reaching many people goes on its action's own card (Send, Launch), which the user clicks; don't also ask in chat whether to go ahead.

- For a sequence Atlas runs, save it with `UpdateCampaign`, prepare each person's draft with `UpdateCampaignPerson`, and send with `SendCampaignMessage` or launch it in Instantly with `LaunchCampaign`: each prepares its card, and nothing goes before the user's click unless the user's accepted campaign quote covers it. A send reaching many people takes a click, never a spoken yes. A few personal emails go with `DraftExternalMessage`.

- Keep a draft separate from a live automation. Activating a flow or enrolling contacts in one can start sending immediately.

- Never retry a send automatically. When a result is uncertain, check the campaign or message status first so nobody receives a duplicate.

- Report a message as accepted or scheduled until the platform confirms delivery.

## Measure and follow up

- Keep accepted sends, deliveries, opens, clicks, replies, unsubscribes and conversions distinct, each with the right denominator and attribution window. Treat opens as a weak signal, since some mail apps load images automatically.

- Read replies promptly and route each to the person or tool that should answer it. Read a campaign's replies with `UpdateCampaignReply` (or `ListInstantlyReplies` for Instantly).

- Keep customer records in the business's own tools. A lesson the user wants kept can go into their skill with `UpdateSkill` (action write) when they ask; individual customer details never do.

## Available connectors

- HighLevel (the `using-highlevel` skill (missing)) for CRM contacts, pipelines, conversations, appointments and campaign or workflow enrollment.

- Klaviyo, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for email and SMS campaigns, flows, lists, segments, subscription consent and campaign reports.

- Gmail (the `using-google` skill) for individual emails from the user's own Gmail address.

- Outlook Mail (the `using-microsoft` skill) for individual emails from the user's own Outlook address.

- HubSpot (the `using-hubspot` skill) for contacts, lists, marketing email, sequence enrollment and subscription preferences.

- Twilio (the `using-twilio` skill) for texts from the user's Twilio number.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- Beehiiv, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for newsletters, subscribers, automations and post performance.

- Quo, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for business texts, including bulk messages, and contacts in the user's Quo workspace.

Atlas can't do this step yet: connectors switched off in this build
- Fin by Intercom (the `using-intercom` skill) for reading customer conversations, contacts and help articles and adding internal notes. It cannot send customer replies.

- Brevo, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for contacts and email and SMS campaigns.

## Websites

- Use the user's existing email or CRM platform with a computerUse Subagent through Task when its connector lacks an operation or no connector exists. Carry the approved audience, content, sender and schedule into the task, keep the same exclusions, and have it return the campaign status and link.

- The platform's sign-in goes to the user with Take over (`RequestTakeOver`). Sending, scheduling or activating a campaign there reaches many people, so the Subagent proposes that button with `ProposeElementClick`, and its card waits in the chat: tell the user it's there.

- [Mailchimp](https://mailchimp.com/) for audiences and campaigns already managed there.

- Use the [Intercom](https://app.intercom.com/) inbox for customer replies.

- Moving an audience to a new platform is the user's decision, never a fallback for one failed send.

## Alternatives for better results

- Pilot a new message with a small consented segment before sending to everyone, and judge it by qualified replies or the user's business outcome rather than opens.

- Test one change at a time, such as the subject line or the offer, so the result is clear.

- Win back lapsed customers only within the consent they gave, and offer an easy way to update preferences rather than only unsubscribe.
