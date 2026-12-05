# Fork and upstream audit

## Verified Git state

Checked on 2026-12-04 after fetching both remotes. The owner fork main is
ed4b0cba5df67259c661f6220f3a6a5107d3f58c; official main is
9af13183c643538a2e348c9f924f7a27ae488299; their merge base is
231d7adab7a21ba620161b0fa08f33328aecd201. The fork has 134 exclusive
commits and lacks 17 official commits. Cherry marking found no patch-equivalent
commit among those sides. The direct tip comparison spans 573 paths. These
counts describe history, not functional completeness.

The shared checkout is dirty and remains on main. All edits are in the
codex/upstream-reconciliation worktree based on fork/main. The remotes are named
fork (owner repository) and origin (official repository), opposite the
mission's example names.

## Pull request matrix

Status and ancestry were checked with the GitHub CLI and fetched refs. A head
present in history does not prove that every proposed behavior is active.

| Official PR | State | Head or merge SHA | Fork main | Integration decision |
|---|---|---|---|---|
| [2277](https://github.com/Dodaios/Dodaios/pull/2277) | Open | b82af80 | Head present | Repair three media review findings locally; do not treat open PR as accepted |
| [2239](https://github.com/Dodaios/Dodaios/pull/2239) | Open | f16886e | Branch only | Review executable recovery against current runtime |
| [2219](https://github.com/Dodaios/Dodaios/pull/2219) | Open | f56e4d7 | Branch only | Rework ownership and atomic mirrors before import |
| [2215](https://github.com/Dodaios/Dodaios/pull/2215) | Open, conflicting | 2679498 | Branch only | Redesign credential and lease handling before import |
| [2213](https://github.com/Dodaios/Dodaios/pull/2213) | Open | 2443592 | Branch only | Compare existing path opener |
| [2204](https://github.com/Dodaios/Dodaios/pull/2204) | Open | a20a8ef | Branch only | Review model display after shared capabilities |
| [2115](https://github.com/Dodaios/Dodaios/pull/2115) | Open, conflicting | 219d125 | Branch only | Compare runner version handling |
| [2048](https://github.com/Dodaios/Dodaios/pull/2048) | Open, conflicting | 10df1fa | Branch only | Compare existing history continuity |
| [2116](https://github.com/Dodaios/Dodaios/pull/2116) | Closed, unmerged | 360b20d | Head present | Retain only behavior absent from official implementation |
| [2097](https://github.com/Dodaios/Dodaios/pull/2097) | Closed, unmerged | b4f800e | Head present | Compare cloud residual with independently merged local runtime |
| [2058](https://github.com/Dodaios/Dodaios/pull/2058) | Merged | 25c6c28 | Ancestor | Verify behavior, no reimport |
| [2135](https://github.com/Dodaios/Dodaios/pull/2135) | Merged | 171c0acf | Ancestor | Independent implementation; preserve fork-only behavior |
| [2273](https://github.com/Dodaios/Dodaios/pull/2273) | Merged | 947d65c | Ancestor | Integrate with account-aware sessions, no duplicate handover |
| [2268](https://github.com/Dodaios/Dodaios/pull/2268) | Merged | f68f1e352 | Absent | Merge with official main, inspect security residuals |
| [2281](https://github.com/Dodaios/Dodaios/pull/2281) | Merged | 7dde563 | Absent | Merge and validate browser isolation |
| [2294](https://github.com/Dodaios/Dodaios/pull/2294) | Merged | e47f327 | Absent | Merge and validate desktop provisioning |
| [2286](https://github.com/Dodaios/Dodaios/pull/2286) | Merged | bd00636 | Absent | Merge and validate cloud event contract |
| [2278](https://github.com/Dodaios/Dodaios/pull/2278) | Merged | 586774f | Absent | Merge and validate terminal environment |
| [2288](https://github.com/Dodaios/Dodaios/pull/2288) | Merged | 437db35 | Absent | Merge and validate research capacity |
| [2276](https://github.com/Dodaios/Dodaios/pull/2276) | Merged | 492b6b4 | Absent | Merge and validate background task limits |
| [2284](https://github.com/Dodaios/Dodaios/pull/2284) | Merged | b717a9d | Absent | Merge and validate handover UI |
| [2283](https://github.com/Dodaios/Dodaios/pull/2283) | Merged | 31b0954 | Absent | Merge and validate call integration |
| [2291](https://github.com/Dodaios/Dodaios/pull/2291) | Merged | 7821db2 | Absent | Merge and validate captions |
| [2287](https://github.com/Dodaios/Dodaios/pull/2287) | Merged | 7afd10c | Absent | Merge and validate session cleanup |
| [2293](https://github.com/Dodaios/Dodaios/pull/2293) | Merged | 8608fd0 | Absent | Merge and validate telemetry dependencies |

Owner fork PRs [1](https://github.com/GVRO2/Dodaios/pull/1),
[2](https://github.com/GVRO2/Dodaios/pull/2), and
[3](https://github.com/GVRO2/Dodaios/pull/3) are merged. Their session and
connector behavior needs regression coverage after integration.

## Feature evidence and disposition

| ID | Area | Fork state | Official state | Code and history evidence | Risk and acceptance |
|---|---|---|---|---|---|
| F01 | Account-aware parallel sessions | Implemented, regression pending | Implemented differently | Fork b44b36dd, agent_chat/thread_handoff.py and account_connectors.py; official PR 2273 | Preserve session per provider/account and incremental cursor through switch, return and restart tests |
| F02 | Structured handover | Partially integrated with F01 | Implemented | PR 2273 is an ancestor; UI evolution PR 2284 absent | Avoid duplicate context and cross-account transfer in tests |
| F03 | Local media preview | Broken security boundary | Branch-only | PR 2277 head present; agent_chat_routes/files.py and platform/open_path.py | UNC, escaped links, format and same-handle checks; independent security review |
| F04 | Security fixes | Partially implemented | Implemented | Official PR 2268 absent; core/http_guard.py already exists | Merge, audit changed trust boundaries and negative tests |
| F05 | Cloud and desktop evolution | Unverified | Implemented | Official PRs 2278, 2281, 2286, 2294 absent | Contract, platform and desktop validation separately |
| F06 | Shared MCP hub | Not implemented on main | Branch-only | PR 2215 open with credential, lease and cleanup findings | Security design and fake-driven lifecycle tests before integration |
| F07 | Shared skills hub | Not implemented on main | Branch-only | PR 2219 open with importer and mirror findings | Ownership, atomic update and reconciliation tests before integration |
| F08 | Model fallback and cost controls | Implemented, regression pending | Implemented differently | Fork 6e3292f1 and related quota/cost commits | No unexpected provider or billing-domain transfer; fake tests |
| F09 | Continuous project research | Unverified | Implemented | Official PR 2288 absent | Merge, isolate background capacity, validate approval gates |

This is a first-pass matrix. Detailed per-runner integration, PR review state,
code locations and acceptance remain open in the tracker; no row claims final
product acceptance from ancestry alone.
