# Amend a system skill or connector doc

- To correct a built-in skill for this user, copy it whole into a personal version with `UpdateSkill` (action write) and fix it there; `UpdateSkill` (action delete) returns to the default.

Atlas can't do this step yet: skill amendments
- Built-in skills and connector guides are read-only and replaced on every deployment. To correct one, or to add a link back from it, write a separate custom file that names the base and the exact revision you reviewed.

## Write the amendment

Atlas can't do this step yet: skill amendments
- Give the amendment its own name. A file that reuses a system name is ignored.

Atlas can't do this step yet: skill amendments
- For a skill, save it as `work/custom-skills/<name>/SKILL.md` beside its `skill.yaml`. In `skill.yaml`, set `amends.skill` to the base skill's `name` from its own `skill.yaml`, such as `flight_booking`, not its folder name.

Atlas can't do this step yet: skill amendments
- For a connector guide, save it as `work/custom-connectors/custom.<name>/SKILL.md` beside a `connector.yaml` whose `id` matches the folder. In `connector.yaml`, set `amends.connector` to the base connector's ID, which is its folder name among the connector guides.

Atlas can't do this step yet: skill amendments
- The `amends` block in the descriptor takes exactly two keys, the base and `reviewed_revision`. A skill amendment and a connector amendment look like this:

```yaml
amends:
  skill: flight_booking
  reviewed_revision: <64-character SHA-256 of the base file>
```

```yaml
amends:
  connector: google_sheets
  reviewed_revision: <64-character SHA-256 of the base file>
```

Atlas can't do this step yet: skill amendments
- Compute `reviewed_revision` from the exact base file you read:

```text
sha256sum skills/<dir>/SKILL.md
sha256sum skills/using-<id>/SKILL.md
```

- Write only the correction and when it applies. The base still supplies everything else, so do not copy it.

## Keep it current

Atlas can't do this step yet: skill amendments
- Atlas lists an amendment beside its base and marks it when the base has changed since your review. Read the new base, check whether the correction still applies, then update `reviewed_revision` or retire the amendment.

Atlas can't do this step yet: skill amendments
- Retire an amendment once the base includes the fix. Delete its folder, or set `skill_improvement.status: retired` in its descriptor when the self-improvement review manages it.
