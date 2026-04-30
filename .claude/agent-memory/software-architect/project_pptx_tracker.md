---
name: pptx-tracker project context
description: Core project facts for pptx-tracker — a PPTX version control CLI for non-technical users wrapping git
type: project
---

pptx-tracker is a greenfield Python CLI tool that wraps git with PPTX-aware semantics for non-technical financial analysts. Target stack: Python + python-pptx + Click + GitPython + Pydantic v2 + Rich.

The five commands are: init, add, commit, push, pull. No merge/branch/diff support in MVP.

**Why:** Analysts manually version PowerPoint decks with filename suffixes (deck_v1.pptx, deck_FINAL_edits.pptx). The tool hides git entirely.

**Key architectural decisions already made:**
- PPTX serialized to JSON in `slides/<deck>.json`; images extracted to `assets/<shape_id>.<ext>`
- Elements sorted by shape_id (not z-order) for stable diffs
- Single PPTX per repo enforced for MVP
- `config.json` stored at `.pptx-tracker/config.json` (tracks: tracked_file, json_output, staged)
- schema_version "1.0" with explicit version enforcement on deserialization

**Architecture doc at:** docs/ARCHITECTURE.md (sole reference for implementers)
**PRD at:** docs/PRD.md

**Gap analysis completed 2026-04-29:** 12 gaps were identified and filled in ARCHITECTURE.md Section 7 (Additions). Key gaps were: file-lock handling in `add`/`init`, no-remote guard in `push`/`pull`, schema version enforcement implementation, missing `-m` prompt for `commit`, success message text for all commands, staged-flag block in `pull`, and single-PPTX error message text.

**How to apply:** When making implementation decisions, check Section 7 of ARCHITECTURE.md for the gap-fill amendments before looking at Sections 3–5, as Section 7 overrides or extends those sections.
