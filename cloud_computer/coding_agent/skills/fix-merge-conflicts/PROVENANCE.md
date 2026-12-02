# Where `fix-merge-conflicts` came from

Copied and adapted for Atlas's coding agent (OpenCode, in a coding job's repository on Atlas's cloud computer) from:

- Cursor Team Kit's `fix-merge-conflicts`: https://github.com/cursor/plugins/blob/9580c23696ac8d7abed0c166f2f9918800afb819/cursor-team-kit/skills/fix-merge-conflicts/SKILL.md

## What changed

Added: merge rather than rebase (the Work branch takes no force-push), how to find each side's intent, leaving `.github/workflows/` at the base's version, aborting and saying so when the resolution needs a decision, and committing the merge on the Work branch.

## Licences

### cursor/plugins, cursor-team-kit

MIT License

Copyright (c) 2026 Cursor

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
