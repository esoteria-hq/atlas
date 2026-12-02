---
name: test-driven-development
description: "Load before you write the code for a new feature, a bug fix, a refactor or any change in behaviour: write the failing test first, watch it fail, then write the least code that passes. For finding why something is broken use systematic-debugging first; for a throwaway experiment use spike."
---

# Test-driven development

Write the test first. Watch it fail. Write the least code that passes.

**Core principle:** if you didn't watch the test fail, you don't know it tests the right thing.

## When to use

Always for new features, bug fixes, refactoring and changes in behaviour. The exceptions are a
throwaway spike (load `spike`), generated code and configuration files; if the job's prompt or the
repository's instructions say not to add tests, follow them and say so in your final words.

Thinking "skip it just this once"? That's a rationalization.

## The iron law

```
NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST
```

Wrote code before the test? Delete it and start again from the test. Don't keep it as a
"reference" and don't adapt it while writing the test.

## Red, green, refactor

### Red: write a failing test

One small test showing what should happen.

```python
def test_retries_failed_operations_3_times():
    attempts = 0
    def operation():
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise Exception('fail')
        return 'success'

    result = retry_operation(operation)

    assert result == 'success'
    assert attempts == 3
```

Clear name, real behaviour, one thing. A bad test has a vague name and tests a mock instead of the
code:

```python
def test_retry_works():
    mock = MagicMock()
    mock.side_effect = [Exception(), Exception(), 'success']
    result = retry_operation(mock)
    assert result == 'success'  # What about the retry count?
```

- One behaviour per test ("and" in the name? split it)
- Real code, not mocks, unless truly unavoidable
- The name says the behaviour, not the implementation

### Verify red: watch it fail

Mandatory. Run the one test with the project's own runner (`bash`):

```bash
pytest tests/test_feature.py::test_specific_behavior -v
```

Confirm it fails (not errors from a typo), with the message you expect, because the feature is
missing. It passes at once? You're testing existing behaviour: fix the test. It errors? Fix the
error and re-run until it fails for the right reason.

### Green: the least code

The simplest code that passes. Nothing more: no extra logging, no features the test doesn't ask
for, no "improving" other code. Hardcoding, copying and skipping edge cases are fine here; the
refactor step cleans them up.

### Verify green: watch it pass

Mandatory. Run the test, then the tests around the code you changed. Confirm it passes, the
others still pass, and the output is clean (no errors or warnings). It fails? Fix the code, not
the test. Others fail? Fix the regression now.

### Refactor

After green only: remove duplication, improve names, extract helpers. Keep the tests green and
add no behaviour. A test fails during the refactor? Undo and take a smaller step.

### Repeat

The next failing test for the next behaviour; one cycle at a time.

## Vertical slices, not horizontal

Don't write all the tests first and then all the code. Tests designed before the code has taught
you what matters test the shape of things and break for the wrong reasons.

```text
WRONG:
  RED:   test1, test2, test3, test4
  GREEN: impl1, impl2, impl3, impl4

RIGHT:
  RED→GREEN: test1→impl1
  RED→GREEN: test2→impl2
  RED→GREEN: test3→impl3
```

Each slice is a tracer bullet: one behaviour end to end, which proves the path and grounds the
next test in what you just learned.

## Why the order matters

Tests written after the code pass at once, and passing at once proves nothing: they may test the
wrong thing or the implementation, and you never saw them catch the bug. Tests after answer "what
does this do?"; tests first answer "what should this do?". Checking by hand leaves no record and
can't be re-run when the code changes. Deleting code written without a test feels wasteful, but
the time is already spent; keeping code you can't trust is the waste.

| Excuse | Reality |
|--------|---------|
| "Too simple to test" | Simple code breaks, and the test takes a minute. |
| "I'll test after" | A test that passes at once proves nothing. |
| "Already checked by hand" | Ad hoc isn't systematic: no record, can't re-run. |
| "Need to explore first" | Fine: explore, throw it away, then start with a test. |
| "Hard to test" | Listen to the test: hard to test means hard to use. |
| "The existing code has no tests" | Add tests for the code you touch. |

## Red flags: delete the code and start with a test

Code before the test; a test added after; a test passing on its first run; not being able to say
why a test failed; "just this once"; "keep it as a reference"; "this case is different".

## Checklist before you finish

- [ ] Every new function or method has a test
- [ ] You watched each test fail, for the expected reason, before implementing
- [ ] You wrote the least code to pass each one
- [ ] All the tests you ran pass, with clean output
- [ ] Tests use real code (mocks only where unavoidable), and edge cases and errors are covered

## When stuck

| Problem | Way out |
|---------|---------|
| Don't know how to test it | Write the API you wish you had; write the assertion first. |
| Test too complicated | The design is too complicated; simplify the interface. |
| Must mock everything | The code is too coupled; pass its collaborators in. |
| Huge setup | Extract helpers; still huge, simplify the design. |

## Testing anti-patterns

- Testing the mock's behaviour instead of the real behaviour
- Testing implementation details (internal calls) instead of results
- Only the happy path: test edge cases, errors and boundaries
- Brittle tests that break on a refactor that kept the behaviour

## With systematic-debugging

A bug found? Write the failing test that reproduces it, find the root cause with
`systematic-debugging`, fix it, and the test proves the fix and guards against regression.

Commit the tests with the code on the job's Work branch. Your final words name the tests you
added and the command that runs them.
