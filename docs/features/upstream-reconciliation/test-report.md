# Validation ledger

Updated 2026-12-04. Results below are local evidence only.

| Gate | Result | Evidence and limits |
|---|---|---|
| Focused local-media and path unit tests | 34 passed, 1 skipped | Existing project virtual environment; symlink creation unavailable for the skipped host case |
| Ruff on changed Python files | Passed | No findings |
| Git diff whitespace check | Passed | Line-ending warnings only |
| Independent security review | P1 open, P2 fixes pending re-review | Filesystem validation-to-open swap remains; no local-media acceptance |
| Full Python and frontend suites | Not run | Pending controlled upstream integration |
| Static PR gates | Not run | Pending integration and targeted fixes |
| Desktop visual acceptance | Not run | Branch has not been previewed in the Dev app |
| Account and paid-provider acceptance | Not run | No paid call authorized |
| Cross-platform CI | Not run | Local Windows execution only |

The first pytest attempt was blocked by access denial in the default host
temporary directory. Subsequent focused runs used a temp root inside the
isolated worktree. This is an environment workaround, not a passing gate.

## Current security findings

| ID | Severity | State | Evidence |
|---|---|---|---|
| SEC-01 | P1 | In progress | Network-share and reparse path checks added before resolution; route tests cover representative forms |
| SEC-02 | P1 | In progress | Same opened handle now supplies header and bytes; validation-to-open path replacement still needs independent review |
| SEC-03 | P1 | In progress | Renamed active content fails bounded media signature checks |
| SEC-04 | P1 | Open | Official OAuth URL validation may accept a non-public DNS result; inspect after upstream merge |
| SEC-05 | P2 | Fixed locally | Response closes the opened file in a finally block, including send failure |
| SEC-06 | P2 | Fixed locally | Oversized byte ranges return 416 instead of an integer conversion error |

No credential value was copied into this report.
