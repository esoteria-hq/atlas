---
name: spike
description: "Load when the job asks to try out an idea before building it for real (\"see if X works\", \"prototype\", \"is this possible\", \"compare A and B\", \"spike this\"): small throwaway experiments, each ending in a verdict. Not for production work; for that use test-driven-development."
---

# Spike

A spike feels out an idea before the real build: whether it is feasible, which approach to take,
what unknowns no amount of reading will answer. Spikes are disposable by design; once they have
answered their question, they have done their job.

## When not to use it

- The answer is knowable from the docs or the code: read, don't build.
- The work is the production path: build it properly (`test-driven-development`).
- The idea is already proven: go straight to the build.

## The method

```
decompose  →  research  →  build  →  verdict
   ↑__________________________________________↓
                  iterate on findings
```

### 1. Decompose

Break the idea into **two to five independent feasibility questions**, one spike each, framed as
Given/When/Then:

| # | Spike | Proves (Given/When/Then) | Risk |
|---|-------|--------------------------|------|
| 001 | websocket-streaming | Given a WS connection, when the server streams tokens, then the client gets chunks within 100 ms | High |
| 002a | pdf-parse-pdfjs | Given a multi-page PDF, when parsed with pdfjs, then structured text comes out | Medium |
| 002b | pdf-parse-camelot | Given a multi-page PDF, when parsed with camelot, then structured text comes out | Medium |

A **standard** spike is one approach to one question; a **comparison** is one question, several
approaches (one number, letters `a`, `b`, `c`). A good question is specific with an observable
result; a bad one is too broad, has nothing to observe, or is just "read the docs about X".

**Order by risk:** the spike most likely to kill the idea runs first.

Skip decomposing only when the job names exactly one thing to spike.

### 2. Align

Nobody is watching the job, so don't wait: run the spikes in risk order, and put the table in
your final words so a follow-up can drop, reorder or reframe them.

### 3. Research, per spike, before building

1. **Brief it** in two or three sentences: what it is, why it matters, the key risk.
2. **List the competing approaches** when there is a real choice (tool or library, pros, cons,
   maintained or abandoned).
3. **Pick one** and say why; if two are credible, build quick variants within the spike.
4. **Skip research** for pure logic with no outside dependency.

Read docs with `webfetch`; check what is installed with the package manager (`pip show`,
`npm ls`); for a library without docs, read its `README.md` and `examples/`.

### 4. Build

One folder per spike, standalone, under `spikes/` at the repository's root:

```
spikes/
├── 001-websocket-streaming/
│   ├── README.md
│   └── main.py
├── 002a-pdf-parse-pdfjs/
│   ├── README.md
│   └── parse.js
└── 002b-pdf-parse-camelot/
    ├── README.md
    └── parse.py
```

**Make it something that can be run and seen,** not a log line saying "it works". In order of
preference: a CLI that takes input and prints observable output; a small HTML page; a small web
server with one endpoint; a test whose assertions say what was proven.

**Depth over speed.** Never declare "it works" after one happy-path run. Try edge cases and
follow surprises; the verdict is only as good as the investigation.

**Avoid,** unless the spike is about them: package setup, bundlers, Docker, env files, config
systems. Hardcode everything; it's a spike.

When two comparison spikes each need real work, you may build them side by side with the `task`
tool, one subagent per approach, each returning its own verdict; you write the head-to-head.

### 5. Verdict

Each spike's `README.md` ends with:

```markdown
## Verdict: VALIDATED | PARTIAL | INVALIDATED

### What worked
### What didn't
### Surprises
### Recommendation for the real build
```

**VALIDATED:** the question was answered yes, with evidence. **PARTIAL:** it works under
constraints X, Y and Z, written down. **INVALIDATED:** it doesn't work, for this reason; that is a
successful spike too.

## Comparison spikes

Build them back to back, then compare head to head:

```markdown
## Head-to-head: pdfjs vs camelot

| Dimension | pdfjs (002a) | camelot (002b) |
|-----------|--------------|----------------|
| Extraction quality | structured | tables only |
| Setup | npm install | pip + ghostscript |
| 100-page PDF | 3 s | 18 s |

**Winner:** pdfjs for this use. Camelot if tables come first later.
```

## What to spike next

If spikes already exist and the job asks what to try next, look for integration risks (two
proven spikes touching one resource, tested apart), unproven hand-offs between spikes, gaps in the
idea, and other approaches for PARTIAL or INVALIDATED ones. Propose two to four as
Given/When/Then.

## Finishing

Commit the `spikes/` folders on the job's Work branch, apart from any production code, unless the
job says to keep them out. Spike code is throwaway: never move it into the product as it is. Your
final words give the table, each verdict and the recommendation for the real build.
