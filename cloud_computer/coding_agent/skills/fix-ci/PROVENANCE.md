# Where `fix-ci` came from

Copied and adapted for Atlas's coding agent (OpenCode, in a coding job's repository on Atlas's cloud computer) from:

- Cursor Team Kit's `fix-ci`: https://github.com/cursor/plugins/blob/9580c23696ac8d7abed0c166f2f9918800afb819/cursor-team-kit/skills/fix-ci/SKILL.md
- Cursor Team Kit's `loop-on-ci`: https://github.com/cursor/plugins/blob/9580c23696ac8d7abed0c166f2f9918800afb819/cursor-team-kit/skills/loop-on-ci/SKILL.md

## What changed

The two skills are joined. The failing checks come first from the job's prompt (Atlas reads them on GitHub), and `gh` only when it is signed in on the machine, read only; the failure is reproduced from the workflow's own command; `gh pr checks --watch` is replaced by Atlas watching the checks after a push and telling the coding agent in a follow-up; added: never change `.github/workflows/`, never loosen a test, never force-push.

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
