# One orb, in the same place on every page

Its place is replaced by [Atlas is the sun](2026-12-25-atlas-is-the-sun.md).

Amends [Atlas talks only through SendToUser](2026-11-02-atlas-talks-only-through-send-to-user.md),
where the orb moving under a reply was the sign of work.

Home, Needs you, a page's Atlas line, a new chat, a reply and Make each drew an orb of their own, in
seven sizes from 18 to 72 px, and two could stand on one page. The user met a decoration that
changed from page to page, not one Atlas that is always there.

## Decision

- The shell draws one orb, 30 px, at the top bar's right end (`app/shell/PageOrb.tsx`); a code
  session's own bar, which replaces the top bar, ends with it too. It stays as the user moves
  between pages, and no page draws another (`tests/brand-places.test.ts`).
- It speaks for the whole app: at work while any chat's turn is, gathering while something is
  stopped on the user, else at rest. Its name says which, and a press opens Search or ask.
- Work inside a page (a reply's Status line, a site's change, a piece being made) is marked by the
  moving dots (`components/working-dots.tsx`), beside its words.
- Screens with no shell around them (signing in, setting up, the plan) keep their own orb, and so
  does the capsule, which floats over other apps.
