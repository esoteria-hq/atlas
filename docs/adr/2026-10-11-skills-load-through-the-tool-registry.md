# Skills load through the tool registry

Atlas discovers metadata first and loads full instructions on demand through the registry,
including authorized selected Project packages. Keep local package validation/state in a leaf
`atlas.skills` module and keep cloud discovery in tools, so the harness cannot turn a skill into
new tools or filesystem authority. Current metadata travels in bounded per-run context while
conversation instructions remain frozen; source-qualified ids resolve ambiguity and full-package
versions protect explicit replacement. Custom helpers execute in the existing cloud sandbox.
