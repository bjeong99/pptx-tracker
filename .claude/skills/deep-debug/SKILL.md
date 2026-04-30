---
name: deep-debug
description: >
  Systematic root cause investigation for bugs, test failures, errors, and
  unexpected behavior. Use this skill whenever a bug is reported, a test
  fails, an exception is raised, or something is "broken" or "not working" —
  even if the user just says "fix this". This skill enforces a hard stop:
  no fix code is written until the root cause is explicitly confirmed.
  Trigger on: tracebacks, pytest failures, "there's a bug", "getting an
  error", "this is broken", "why is X not working", "fix this bug/test".
---

# Deep Debug

Find the root cause before touching any code. Speculative fixes mask
symptoms without solving the actual problem — and compound the mess.

## Phase 1: Read the Error Carefully

Read the full error message and traceback before doing anything else. Extract:
- Exact error type and message
- File and line where it originated
- Full call stack (what called what)
- Any output logged before the crash

Don't skim. The root cause is often right here.

## Phase 2: Reproduce Consistently

Confirm you can reproduce the issue reliably before investigating further.
Run the failing test or trigger the failing code path. If intermittent,
note conditions that trigger failure vs. success — that variance is a clue.

## Phase 3: Check Recent Changes

If the bug is new, the cause is almost always in recent changes:

```bash
git log --oneline -20
git diff HEAD~5..HEAD
git log --oneline -- <file>   # changes to a specific file
```

If a recent commit introduced the issue, read that diff carefully.

## Phase 4: Trace the Data Flow

If the root cause isn't obvious from the error, add temporary logging at
each component boundary to find where data becomes wrong:

```python
print(f"[DEBUG] Input to <component>: {value!r}")
# ... logic ...
print(f"[DEBUG] Output from <component>: {result!r}")
```

Work from the outside in — start at the top-level entry point, move inward
layer by layer, until you find where the output first diverges from
what's expected. Once you know WHERE, ask WHY.

## Phase 5: Root Cause Diagnosis

Present a structured diagnosis:

```
ROOT CAUSE DIAGNOSIS
====================
Error: <exact error or symptom>
Location: <file:line or component>
Root cause: <one clear sentence — WHY this is happening>

Evidence:
- <specific log output or code that proves this>

Ruled out:
- <plausible theories you investigated and eliminated>
```

"The parser returns None on empty input and the caller doesn't handle it"
is a root cause. "Something is wrong with the parser" is not.

## Phase 6: Hard Stop — Ask Permission

After the diagnosis, stop completely. Ask:

> "Root cause confirmed: [one sentence]. Ready to implement the fix?"

Do not write any fix code until the user explicitly says yes.

## Phase 7: Fix (only after confirmation)

- Fix only what the root cause requires — nothing else
- Don't refactor surrounding code or address unrelated issues
- Re-run the failing test or reproduction case to confirm it passes
- Report the result
