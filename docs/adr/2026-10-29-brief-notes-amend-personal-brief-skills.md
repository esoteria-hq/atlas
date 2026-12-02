# Brief notes amend personal brief skills

Superseded by `2026-11-04-a-lasting-change-is-the-users-own-skill.md`: a lasting change is the
user's own version of the skill, which loads wherever the skill does; brief notes are retired and
the ones kept move into that version. Which meetings get a brief stays a switch.

`docs/adr/2026-10-12-personal-brief-skills-replace-the-default.md` chose one complete personal
package over preference overlays. In practice every small ask ("add the weather to my morning
brief") forked the whole skill, so the user stopped getting Atlas's later improvements to it. A
lasting change to a built-in brief is now a Brief note: the brief keeps running on Atlas's skill
(or the user's personal package, which still replaces it completely), and its notes follow the
skill in the run's instructions with a line saying they win, even over the layout.

Notes change content only. The run's tools still come from the skill's `sources` alone, so a
note can never widen what a brief may read or do. Which meetings get a pre- or post-meeting
brief is a switch checked in code before the run is admitted, not a note, so a meeting left out
costs no model call. Notes are saved only at the user's word in their own conversation, and the
user sees, edits and forgets them on What Atlas knows.
