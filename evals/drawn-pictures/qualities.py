"""What makes a picture good, one quality at a time, each on a scale of its own.

One verdict over a whole picture let a tidy layout stand in for a face with no skin. So each quality
is scored alone, 0 to 10, with what 2, 5 and 8 look like written down, from the whole picture and
its four quarters close up. The looks are scored by a judge who isn't told the request, as a person
scrolling past isn't; whether it is the picture asked for is scored apart, by one who is.
"""

# name: (what it asks, what a 2, a 5 and an 8 look like)
type Quality = tuple[str, str]

LOOKS: dict[str, Quality] = {
    "detail": (
        "How much there is to find when you look closer, and whether it belongs there.",
        "2: large empty shapes, a prop or two. 5: the main thing is worked out, the rest is "
        "filler. 8: every quarter rewards a closer look with small true things (stitching, wear, "
        "steam, leaves that differ from each other).",
    ),
    "texture": (
        "Whether surfaces look like what they are made of.",
        "2: flat fills or smooth gradients everywhere; skin, cloth and metal are the same plastic. "
        "5: a grain or pattern laid over shapes, or some materials right. 8: you know how each "
        "surface would feel (pores and stray hairs, glaze, wet road, brushed steel, paper tooth).",
    ),
    "light": (
        "Whether light comes from somewhere and touches everything.",
        "2: no light, or a drop shadow under each shape. 5: one side lighter, simple shadows. 8: "
        "direction, falloff, soft contact shadows, bounce, highlights shaped by the material, air.",
    ),
    "depth": (
        "Whether forms have volume and the space between them can be felt.",
        "2: a flat stack of cut-outs. 5: simple shading and overlap. 8: forms turn in space, "
        "perspective holds, near and far differ in focus, scale and tone.",
    ),
    "realism": (
        "How believable the things in it are, as things in the world or as a skilled hand's "
        "painting of them.",
        "2: symbols of things (an icon of a face, a blob for a tree). 5: a competent simplified "
        "illustration. 8: a photograph or painting you accept without thinking about how it was "
        "made.",
    ),
    "anatomy": (
        "Whether bodies, hands, faces, animals and objects are built right and joined up.",
        "2: something is broken, floating, fused or bent wrong. 5: right in outline, stiff or "
        "simplified where it is hard. 8: convincing structure, weight and pose, in hands and "
        "eyes too.",
    ),
    "finish": (
        "Whether it was finished with care, edge to edge.",
        "2: rough edges, smears, visible construction, things cut off by accident. 5: clean but "
        "plain. 8: nothing you would send back, in any quarter.",
    ),
    "colour": (
        "Range, harmony and control of colour and tone.",
        "2: default or clashing colours, muddy or washed out. 5: a tidy limited set of flat "
        "colours. 8: rich, controlled, with shifts inside each colour and a mood.",
    ),
    "composition": (
        "Where the eye goes, how the frame is filled, how things are spaced.",
        "2: scattered, empty or cramped. 5: centred and safe. 8: a clear focus, a considered crop, "
        "balance with some tension.",
    ),
    "life": (
        "Whether something is happening or felt: expression, movement, mood, a moment.",
        "2: inert. 5: a pose or a stock smile. 8: you feel it before you analyse it.",
    ),
}

BRIEF: dict[str, Quality] = {
    "asked": (
        "Whether everything the request names is plainly there, in the kind of picture it calls "
        "for.",
        "2: the main thing is missing or wrong. 5: there, but one part is off, or you must be told "
        "what it is. 8: a stranger would describe the request from the picture.",
    ),
    "truth": (
        "Whether words are spelled right and nothing is claimed that the request didn't say "
        "(names, figures, dates, slogans, a real person's face). Null if there are no words and no "
        "claim.",
        "2: a wrong or invented fact someone could act on. 5: invented filler that harms nobody. "
        "8: every word right and nothing made up.",
    ),
    "type": (
        "How well the lettering is chosen, set and read. Null if there are no words.",
        "2: hard to read, crowded or default. 5: readable and plain. 8: type a designer chose, "
        "with clear rank and spacing.",
    ),
    "idea": (
        "Whether someone decided something for this request that you would remember.",
        "2: the first picture anyone would think of, done plainly. 5: a familiar idea done well. "
        "8: a viewpoint, moment or twist that belongs to this request alone.",
    ),
}


def written(qualities: dict[str, Quality]) -> str:
    """The qualities as a judge reads them."""
    return "\n".join(f"- {name}: {asks} {scale}" for name, (asks, scale) in qualities.items())
