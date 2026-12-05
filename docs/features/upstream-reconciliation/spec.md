---
status: In Progress
updated_at: "2026-12-04"
feature_size: XL
---

# Specification: fork and upstream reconciliation

## Requirements and acceptance criteria

| ID | Requirement | Acceptance evidence |
|---|---|---|
| RC-01 | Preserve the shared main checkout and all unrelated changes. | Its branch, HEAD and status are unchanged after integration. |
| RC-02 | Reconcile the current upstream history without dropping fork features. | Merge base and remaining divergence recorded; agent session, cloud and model regression tests pass. |
| RC-03 | Adopt applicable upstream security fixes. | Each security area has a code location, negative test and review result. |
| RC-04 | Reject local-media network paths before filesystem access. | Tests cover path and cwd UNC forms without contacting a share. |
| RC-05 | Keep relative media within its selected folder and validate format. | Tests cover traversal, escaped link, active content, valid media and origin guard. |
| RC-06 | Preserve provider/account native sessions and incremental replay. | Persistence, switch, return, crash and concurrent-turn tests pass. |
| RC-07 | Track each relevant upstream and fork PR accurately. | PR matrix distinguishes merged code, branch-only code and independent equivalents. |
| RC-08 | Mark account, desktop and platform acceptance separately. | Test report gives local, CI, visual and paid-account gates distinct states. |
| RC-09 | Leave a reproducible maintenance trail. | Tracker lists SHA, commands, changed files, findings and next action. |
| RC-10 | Keep raw media previews inside their originating session folder. | Forged `cwd`, absent session and absolute outside-path tests yield 404; valid relative media still plays. |
| RC-11 | Archive only the file held by a safe local handle. | A directory swap before open cannot publish an outside file; scoped prose scans stay inside the workspace. |

These criteria precede the integration. A failed or unrun gate remains open;
criteria are not weakened to match the implementation.

## Architecture and failure behavior

The local media endpoint is a low-volume synchronous read served through an
async HTTP route. The `path` and `cwd` parameters are untrusted; its only
authorized caller is a local app surface admitted by the existing web guard.
A refused path or unreadable file yields a generic 404 without revealing a
private path. Reads are idempotent; a no-follow file open binds the format check
and response to one handle. The path open runs outside the event loop. No new boot work,
configuration field, provider transport, or credential store is introduced.

## Traceability

| Requirement | Implementation | Tests | State |
|---|---|---|---|
| RC-01 | Isolated Git worktree | `git status`, `git worktree list` | In progress |
| RC-02 | Controlled merge in isolated worktree | Merge `e67e2afd3` committed; draft PR GVRO2/Dodaios#4 open; CI pending | In progress |
| RC-03 | Official security changes, `core/http_guard.py`, `marketplace/auth/oauth_dcr.py` | Security and OAuth suite: 49 passed, 1 skipped | Testing |
| RC-04 | `platform/open_path.py`, `platform/local_media_file.py`, `agent_chat_routes/files.py` | Focused media/path suite: 58 passed, 3 skipped | Testing |
| RC-05 | `agent_chat/media.py`, `platform/open_path.py` | Focused media/path suite: 58 passed, 3 skipped | Testing |
| RC-06 | Existing session and handover modules | Session regressions (pending) | Discovery |
| RC-07 | `audit.md` | GitHub and ancestor checks | In progress |
| RC-08 | `test-report.md` | Local and external gates | In progress |
| RC-09 | `tasks.json`, this folder | Git status and commit records | In progress |
| RC-10 | `agent_chat_routes/files.py`, frontend media session context | Route suite 87 passed; ChatMarkdown 74 passed incl. forged-session regressions | Testing |
| RC-11 | `agent_chat/media.py`, `platform/local_media_file.py` | `test_media.py` directory-swap and scope tests | Testing |
