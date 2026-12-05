---
name: pending-checklist
description: >-
  Workflow for automatically recording missed, deferred, blocked, or unverified
  tasks in the local gitignored CHECKLIST.md file so nothing requested or
  noticed during a session gets forgotten. Use whenever wrapping up work,
  identifying a gap/missed execution step, hitting an external/manual check, or
  when asked what remains to be fixed.
---

# Auto-Maintained Local Checklist (`CHECKLIST.md`)

## Purpose
Keep a single local, **gitignored** running checklist in `CHECKLIST.md` at the repository root so any AI tool or developer can immediately see what still needs to be executed, fixed, or verified.

## Strict `.gitignore` Rule
- `CHECKLIST.md` **must remain in `.gitignore`** so it stays local and is never committed or pushed to GitHub.
- Always commit updates to `AGENTS.md` and `.agents/skills/` (which are tracked), never `CHECKLIST.md`.

## When AI Assistants Must Update `CHECKLIST.md` Automatically
Automatically add or update entries in `CHECKLIST.md` (without waiting to be asked) whenever:
1. **A user request or sub-task could not be executed cleanly** (e.g., blocked by missing credentials, offline device, or belonging to another repo outside the active workspace).
2. **A follow-up code/ops step was missed or intentionally deferred** (e.g., running a `.sql` script against live DB via `db_pipeline.py run-sql`, syncing MongoDB after SQL account edits, updating CI secrets, or running a platform-specific Android Gradle/device test).
3. **A fix needs post-deploy or on-device confirmation** (e.g., GitHub Actions CD status, Render deploy health, phone APK install/notification check).
4. **An item from `CHECKLIST.md` is fixed and verified** — move or mark it `- [x]` with brief proof (command output, commit SHA, or date) instead of leaving stale open items behind.

## Entry Format & Hygiene
- Keep entries grouped cleanly under headings:
  - `## Pending / Yet to Fix`
  - `## Manual / Device / CI Checks`
  - `## Recently Completed (Verified)`
- Write each checkbox clearly with area tag, what needs doing, why it's pending, and the relevant file path:
  ```markdown
  - [ ] **[Area]** Concise action needed (`path/to/file`). *(Why missed/blocked + exact verification/fix step.)*
  ```
- **No duplicates:** Update an existing bullet rather than appending duplicates for the same issue.
- **Keep completed history brief:** Keep only recent/relevant `[x]` items and prune old resolved entries periodically.
- **Startup / "what's left?" check:** Whenever the user asks what remains to fix or check, read `CHECKLIST.md` alongside running live checks (`git status`, tests, `db_pipeline.py status`) and keep `CHECKLIST.md` up to date with any newly discovered gaps.
