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

These criteria precede the integration. A failed or unrun gate remains open;
criteria are not weakened to match the implementation.

## Architecture and failure behavior

The local media endpoint is a low-volume synchronous read served through an
async HTTP route. The `path` and `cwd` parameters are untrusted; its only
authorized caller is a local app surface admitted by the existing web guard.
A refused path or unreadable file yields a generic 404 without revealing a
private path. Reads are idempotent; a concurrent file replacement is a distinct
race to review. The path check runs outside the event loop. No new boot work,
configuration field, provider transport, or credential store is introduced.

## Traceability

| Requirement | Implementation | Tests | State |
|---|---|---|---|
| RC-01 | Isolated Git worktree | `git status`, `git worktree list` | In progress |
| RC-02 | Controlled merge (pending) | Impact suite (pending) | Ready |
| RC-03 | Security patch evaluation (pending) | Security suite (pending) | Discovery |
| RC-04 | `platform/open_path.py`, `agent_chat_routes/files.py` | `test_local_media_route.py` | Testing |
| RC-05 | `agent_chat/media.py`, `platform/open_path.py` | `test_local_media_route.py`, `test_chat_link_path.py` | Testing |
| RC-06 | Existing session and handover modules | Session regressions (pending) | Discovery |
| RC-07 | `audit.md` | GitHub and ancestor checks | In progress |
| RC-08 | `test-report.md` (pending) | Local and external gates | Not started |
| RC-09 | `tasks.json`, this folder | Git status and commit records | In progress |
