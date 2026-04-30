---
name: pptx-tracker MVP decisions
description: Core product decisions made during requirements discovery for the pptx-tracker MVP
type: project
---

pptx-tracker is a CLI tool that brings git-style version control to PowerPoint (PPTX) files for non-technical users (analysts and consultants at financial firms).

**MVP commands in scope:** `init`, `add`, `commit`, `push`, `pull`

**Key design decisions:**
- Intermediate format is JSON, never edited by users — purely a Git-friendly snapshot
- Canonical source of truth is the PPTX file; users always edit in PowerPoint
- Fidelity scope for MVP: text boxes and images within slides only
- Unsupported elements (anything beyond text boxes/images) cause an error and block commit
- Pull mirrors native git behavior: blocks with an error if local PPTX has uncommitted changes
- Remote target is GitHub
- Merge conflicts are out of scope for MVP (parked as known open question)
- `add` + `commit` two-step is required; `commit` alone does not auto-stage (mirrors native git staging model)
- Error message for `commit` without prior `add`: "Nothing staged for commit. Run `pptx-tracker add <file.pptx>` first to stage your changes, then run `commit` again."
- PRD is complete as of 2026-04-29; ready for engineering handoff
- Tech stack not yet decided

**Why:** Non-technical users need version control for PPTX without learning git or touching JSON. The tool abstracts git entirely behind PPTX-aware commands.

**How to apply:** Scope decisions and architecture suggestions should always center on the non-technical solo user persona. Complexity that would require the user to touch JSON, understand git internals, or resolve merge conflicts manually is out of scope for MVP.
