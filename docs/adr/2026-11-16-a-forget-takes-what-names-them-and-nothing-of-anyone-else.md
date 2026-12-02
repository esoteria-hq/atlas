# A forget takes what names them, and nothing of anyone else

Status: accepted (2026-11-16).

Forgetting a page took every line holding its path, handles and names, each as whole words.
That left lines it should have taken and took lines it should have kept. The Rolodex audit of
2026-11-16 (`.scratch/rolodex-audit-2026-11-16/issues/05-what-a-forget-leaves-behind.md` and
`06-what-a-forget-takes-too-much-of-or-lets-back.md`) reproduced both. A link written
`../people/tom-reed.md`, or an index.md entry, kept the page's path. A name split by a line
break, two spaces or a no-break space stayed. A company's domains were never looked for. A page
named `sales` (an address alone, sales@acme.io) took "VP Sales" from Priya's page and five lines
of RULES.md, so `upgrade_rules` stopped updating the rules. Forgetting one Tom Reed renamed
another Tom Reed's page `forgotten`.

Now `rolodex_forget.forget` takes:

- every link to a forgotten page, with or without `.md`, from any folder;
- its names with any spacing between their words, across a line break too (each line the name
  spans goes);
- a company's domains, alone or in a link to a page on them, but not inside an email address
  (that line is about a person at the company, not the company);
- not a name that only repeats one of the page's handles or the part before its `@`: it names no
  one, and the handle itself is taken anyway;
- in a kept page that goes by one of the forgotten names, or a line linking such a page, not the
  name: that is someone else of the same name, told apart by a handle, as
  `docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md` tells them apart;
- in RULES.md, never a line Atlas ships (`first_rules`): those are Atlas's own words about no one.

A page holding nothing forgotten keeps its text and version. Before, every forget dumped every
page's top block again, so every page's version changed.

The trade-off: a line about the forgotten person that names them only by a name a namesake shares
and also links the namesake's page stays. Atlas can't tell which of the two it means, and taking
it would take the user's words about someone they kept.

## Considered options

- **Take no one-word name.** Rejected: a person known by one name ("Al") is still named by it,
  and the user asked for every line about them to go.
- **Match one-word names by their case.** Rejected: "Sales" in "VP Sales" has the same case, and
  RULES.md's own lines held the word.
- **Keep the namesake's page, but take its lines elsewhere that name them.** That is what this
  does, except a line that links the namesake.
