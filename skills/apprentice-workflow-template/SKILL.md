---
name: "apprentice-workflow-template"
description: "Use this when Apprentice starts a new workflow capture and needs the blank build-ready workflow doc (rails, decision points, capture checklist, bot-per-step split) and its mapping to Grok Bot SKILL.md drafts."
---

# Apprentice workflow template

Copy this blank doc once per workflow. Fill every field from cited sources; write OPEN where unknown, never guess. Keep customer, client and people names out; use roles and placeholders.

~~~markdown
# Workflow: <verb-noun, e.g. "Approve vendor contract", "Resolve billing ticket">
Status: DRAFT | REVIEWED | SIGNED OFF    Version: <n>    Updated: <date>
Owner team: <role>    Sign-off owner: <role> (signed: <y/n, date>)
Build note: the rails below are fixed. The builder wires the bot to use them and must not change them.

## 1. Trigger
- Starts when: <request / event / schedule / incoming document>
- Volume: <~N per week>    Does not start when: <exclusions>

## 2. Capture checklist
### 2a. Systems and tools touched
| System or tool (role) | Used for | Read / write | Owner team |
|---|---|---|---|
| <system of record> | <look up the case> | read | <role> |
### 2b. Where records and inputs live
| Record / input | Location (system, folder, form, inbox) | Always present? | Sensitive? |
|---|---|---|---|
### 2c. Required connections
| Connection | Type (MCP connector / API / plugin / manual) | Exists today? | Notes |
|---|---|---|---|
### 2d. Auth needs
| System | Auth method | Identity (user / shared account / bot identity) | Scope needed | Who grants |
|---|---|---|---|---|

## 3. Rails (fixed; do not change)
| Rail | Kind (template / form / approved clause / checklist / script / tool action / API) | Location | Input -> Output | Used at step |
|---|---|---|---|---|

## 4. Steps
| # | Action | Rail or Decision | System or tool | Connector / API / skill | Done when | Source |
|---|---|---|---|---|---|---|
| 1 | <verb + object> | Rail: <name> | <tool> | <connector or OPEN> | <check> | <doc / ticket / mm:ss> |

## 5. Decision points (where the bot drives)
| At step | Situation | Rule (if -> then / else) | Rails it uses | Confidence threshold | Who decides today |
|---|---|---|---|---|---|

## 6. Exceptions
| Exception | How it shows up | Rail that handles it | Bot action | Escalate? |
|---|---|---|---|---|

## 7. Escalation to a human
- When: <unsure; no rule matches; any write outside the allowed list>
- To: <role / queue> via <channel>    Response within: <time>
- Handover packet: <the case, steps taken, evidence>

## 8. Bot-per-step split
| Bot | Owns steps | Why separate (permissions / cadence / risk) | Connectors it needs |
|---|---|---|---|
| <intake bot> | 1-3 | read-only | <inbox, system of record> |
| <action bot> | 4-7 | holds write steps, gated | <system of record> |

## 9. Target time
- Today: <median / worst>    Target: <goal>    Biggest delay: <step and why>

## 10. Sign-off
- Reviewed by: <expert role, date>    Approved by: <owner role, date>
- OPEN items: <none allowed at SIGNED OFF>

## Flow
```mermaid
flowchart TD
  T[Trigger] --> R1[Rail: pull the record]
  R1 --> D1{Decision: which rule applies?}
  D1 -- clear --> R2[Rail: fill the approved template]
  D1 -- unsure --> H[Escalate to human]
  R2 --> R3[Rail: file in system of record]
```
~~~

**Mapping to a Grok Bot SKILL.md** (one per bot in §8):

| Template section | SKILL.md part |
|---|---|
| Name + Trigger | frontmatter `name`, `description` ("Use when <trigger>") |
| 2a-2d Capture checklist | "Needs" block: connectors, APIs, auth, read vs write |
| 3 Rails | "Use exactly these; never change them" list |
| 4 Steps | numbered procedure |
| 5 Decision points | if/then rules with confidence thresholds |
| 6 Exceptions | "When X, use <rail>; don't improvise" |
| 7 Escalation | "Stop and ask <role> when…" + confirm-before-write gates |
| 8 Bot split | which bot gets which SKILL.md |
| 9-10 Time, sign-off | success criterion; version note (a change needs a new sign-off) |
