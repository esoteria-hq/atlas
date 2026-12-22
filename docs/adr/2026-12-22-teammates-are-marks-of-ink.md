# Teammates are marks of ink

A teammate was an initial on a disc in one of ten colours, and the user's own words turned that colour
in their chat. In Atlas colour means money, ice for Grow and ember for Save, so ten more colours said
nothing and made those two mean less. Two teammates whose names began alike looked the same.

## Decision

- **Each teammate has a mark**: a figure of ink dots on a pale disc, the material the orb is made of
  (`app/teammates/teammate-marks.ts`). There are ten, told apart by shape down to 16 px. Atlas's own is
  the orb in miniature.
- **The mark turns while they work**, so the rail needs no spinner beside it. With motion off, three
  dots say it.
- **What is stored doesn't change.** `avatar_color` keeps its old ids, each now a mark, so every
  teammate and template kept one of their own. A new teammate starts with a mark nobody wears.
- **The user's words are drawn the same in every chat.**
- The teammate every profile starts with is named **Atlas**; Primary is its role, not its name. One the
  user renamed keeps their name.
