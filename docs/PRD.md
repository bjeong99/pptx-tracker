# pptx-tracker MVP — Product Requirements Document

## Problem Statement

Analysts and consultants at financial firms version their PowerPoint decks manually — saving files as `deck_v1.pptx`, `deck_v2_FINAL.pptx`, `deck_v2_FINAL_brian_edits.pptx`. There is no reliable way to snapshot progress, recover a prior state, or push a deck to a shared remote so a colleague can pull the latest version.

These users are non-technical. They will never learn git, and they should not have to. pptx-tracker is a CLI tool that wraps git with PPTX-aware semantics: the user runs familiar-sounding commands (`commit`, `push`, `pull`) and the tool handles serialization, git operations, and PPTX reconstruction transparently.

**Target user:** Solo analyst or consultant at a financial firm. Comfortable with PowerPoint. Not comfortable with git, JSON, or version control concepts beyond "save a snapshot" and "get the latest version."

---

## Goals and Success Metrics

- A non-technical user can snapshot a PPTX, push it to GitHub, and pull it back with zero knowledge of git.
- Round-trip fidelity: a PPTX committed and then pulled back is visually identical to the original for all supported element types (text boxes, images).
- The user is never exposed to JSON or git internals under normal operation.
- Error messages are plain English, not git error output.

**Measurable signals (directional for MVP):**
- Round-trip fidelity test passes for text boxes and images across a representative sample of decks.
- All five commands (`init`, `add`, `commit`, `push`, `pull`) complete end-to-end without requiring the user to run any git command directly.

---

## Scope

### In Scope (MVP)
- `init`, `add`, `commit`, `push`, `pull` commands
- Supported elements: text boxes and images within slides only
- Block commit when unsupported elements are detected
- Block pull when local PPTX has uncommitted changes (mirrors native git behavior)
- Plain-English error messages for all blocking conditions
- Push/pull target: GitHub

### Out of Scope (MVP)
- Merge / conflict resolution (two users editing the same deck concurrently)
- Diff visualization (showing what changed between commits)
- Branch support
- Tables, charts, SmartArt, animations, speaker notes, themes, master slides
- GUI or web interface
- Remotes other than GitHub

---

## User Stories

- As an analyst, I want to run `pptx-tracker init my-deck.pptx` so that my deck is under version control from the start without touching git.
- As an analyst, I want to run `pptx-tracker add my-deck.pptx` to stage my changes before committing.
- As an analyst, I want to run `pptx-tracker commit -m "Q3 draft"` so that my current PPTX state is snapshotted with a label I can recognize later.
- As an analyst, I want to run `pptx-tracker push` so that my latest committed deck is available on GitHub.
- As an analyst, I want to run `pptx-tracker pull` so that I get the latest committed version as a working PPTX file I can open in PowerPoint.
- As an analyst, I want to see a clear error in plain English when my deck contains unsupported elements, so I understand why my commit was blocked.
- As an analyst, I want the tool to block my pull and tell me to commit first when I have local edits, so I do not accidentally lose my work.

---

## User Workflows

### Happy path: first-time setup
1. User has `my-deck.pptx` on disk.
2. User runs `pptx-tracker init my-deck.pptx`.
3. Tool creates a git repo, serializes the PPTX to JSON, and makes an initial commit.
4. User sees a plain-English confirmation.

### Happy path: commit a change
1. User edits `my-deck.pptx` in PowerPoint and saves it.
2. User runs `pptx-tracker add my-deck.pptx`.
3. User runs `pptx-tracker commit -m "added Q3 slide"`.
4. Tool serializes `my-deck.pptx` to JSON and runs the underlying git commit.
5. User sees a plain-English confirmation with the commit message.

### Happy path: push to GitHub
1. User runs `pptx-tracker push`.
2. Tool runs the underlying git push to the configured GitHub remote.
3. User sees a plain-English confirmation.

### Happy path: pull from GitHub
1. User runs `pptx-tracker pull`.
2. Tool detects no uncommitted local changes.
3. Tool fetches from GitHub, updates the JSON, reconstructs `my-deck.pptx` from the new JSON.
4. User sees a plain-English confirmation. They open `my-deck.pptx` in PowerPoint and see the latest version.

### Error path: commit with unsupported elements
1. User runs `pptx-tracker commit -m "updated"`.
2. Tool parses the PPTX and finds an unsupported element (e.g., a chart).
3. Tool blocks the commit with:
   > "Your deck contains elements that pptx-tracker doesn't support yet (e.g., charts on Slide 3). Remove or replace them before committing."
4. No git commit is made.

### Error path: pull with uncommitted local changes
1. User has edited `my-deck.pptx` since the last commit and not yet run `add`/`commit`.
2. User runs `pptx-tracker pull`.
3. Tool detects that the local PPTX has been modified since the last commit.
4. Tool blocks the pull with:
   > "You have uncommitted changes to my-deck.pptx. Commit them first before pulling."
5. No pull or PPTX overwrite occurs.

### Error path: commit without add
1. User runs `pptx-tracker commit -m "updated"` without running `add` first.
2. Tool blocks with:
   > "Nothing to commit. Run `pptx-tracker add my-deck.pptx` first to stage your changes."

### Edge: `init` with no PPTX path
1. User runs `pptx-tracker init` with no argument.
2. Tool creates a git repo and exits. No initial commit is made.

---

## Command Specifications

| Command | Behavior |
|---|---|
| `pptx-tracker init [path/to/file.pptx]` | Creates a git repo. If PPTX path provided, serializes to JSON and makes initial commit. |
| `pptx-tracker add <file.pptx>` | Stages the PPTX. Required before `commit`. Runs unsupported element check as early warning. |
| `pptx-tracker commit -m "<message>"` | Verifies staged, checks file not locked, re-validates elements, serializes PPTX to JSON, runs git commit. |
| `pptx-tracker push` | Wraps `git push` to GitHub. Translates auth/rejection errors to plain English. |
| `pptx-tracker pull` | Checks for uncommitted local changes, fetches from GitHub, reconstructs PPTX from updated JSON. |

---

## Key Constraints

- Git must be installed on the user's machine. The tool wraps git; it does not re-implement it.
- GitHub authentication must be pre-configured (SSH key or personal access token). The tool does not manage auth for MVP.
- PPTX file must be closed in PowerPoint when running `commit` or `pull`. Tool detects file lock and surfaces a clear error.
- Single PPTX per repo enforced for MVP.
- The PPTX is the canonical file — users only ever edit in PowerPoint. The JSON is a derived artifact, never edited by users.

---

## Open Questions and Known Gaps

| Question | Status |
|---|---|
| Merge / conflict resolution | **Parked** — out of scope for MVP. Hard blocker for multi-user use in v2. |
| Round-trip fidelity ceiling | **TBD** — run fidelity tests on real financial decks early; don't rely on synthetic test files. |
| Exhaustive unsupported element list | **For implementation team** — enumerate all PPTX shape types and confirm detection logic. |
| Windows vs. macOS file locking | **For implementation team** — Windows locking behavior is more aggressive; test explicitly. |
| Tech stack | **Not yet decided** — Python + `python-pptx` is the natural fit. |
| GitHub auth UX for non-technical users | **Watch-out** — setting up SSH keys is non-trivial for this persona; error messages must link to GitHub docs. |

---

## Risks and Watch-outs

1. **Round-trip fidelity is make-or-break.** If a committed deck does not look identical after a pull, users will not trust the tool. Test against real financial decks (dense text formatting, embedded logos, cropped screenshots) before calling any milestone done.

2. **Base64 images make JSON diffs enormous.** A single high-res screenshot can add megabytes to the JSON. Every commit looks like a full file replacement in `git diff`. Acceptable for MVP; address with external image storage in v2.

3. **Unsupported element detection must be exhaustive.** Use an allowlist of known-safe types. If in doubt, block — silent data loss destroys trust.

4. **GitHub auth is friction for non-technical users.** When auth fails, the error message must be clear and link directly to GitHub's documentation.

5. **Push rejection can happen even in solo use.** If the user edits on two machines without syncing, the second push will be rejected by GitHub. The tool must surface this clearly and tell the user to pull first — even though it cannot resolve the conflict for them.

6. **`add` + `commit` two-step may confuse non-technical users.** The error message when `commit` is run without a prior `add` must be instructional, not terse.
