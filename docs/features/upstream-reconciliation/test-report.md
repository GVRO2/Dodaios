# Validation ledger

Updated 2026-12-04. These are local results from the isolated integration
worktree. A passing fake does not establish real account or desktop acceptance.

| Gate | Result | Evidence and limits |
|---|---|---|
| Pre-merge media/path tests | 34 passed, 1 skipped | Baseline for security patch; host symlink privilege absent |
| Post-merge security, media, account and fallback suite | 124 passed, 3 skipped | Selected Python suite only |
| Cloud runner fake-driven tests | 15 passed | Fixture blocks loading the owner's live account and paid stream |
| OAuth/core security suite | 49 passed, 1 skipped | Fake DNS and HTTP transport; no live OAuth flow |
| Latest media/path/OAuth focused suite | 58 passed, 3 skipped | Project virtual environment; Windows symlink creation unavailable |
| Session-bound media, archive and OAuth suite | 136 passed, 5 skipped | Includes forged folder, outside path and archive swap tests; some symlink cases skipped on Windows |
| Ruff on changed Python files | Passed | No findings in selected files |
| Frontend `npm ci` | Completed before dependency patch | 794 packages; re-install from corrected lockfile pending |
| Frontend `npm audit` | 0 advisories from corrected lockfile | Three narrow overrides; installed dependency re-check pending |
| Frontend `npm run build` | Passed | TypeScript and Vite succeeded; published bundle verified to contain the session-bound local-media check |
| Focused renderer tests | 74 passed | ChatMarkdown suite after forged-session regression tests; `tsc -b` clean |
| Full renderer suite | 9,552 passed, 7 failed | All seven sit in files this branch does not touch and read as environmental: CRLF fixture comparisons, a timezone-sensitive due label, host browser detection and a canvas-less jsdom path |
| Static PR gates | Failed | `silent-exceptions`, `function-size`, `broad-except`, `file-size`, `shell-bash32` failed in initial run |
| Desktop visual acceptance | Not run | Branch was not loaded in the Dev app; no PR is available for preview |
| Account and paid-provider acceptance | Not run | No paid call authorized |
| Cross-platform CI | Not run | Local Windows execution only |

The first Pytest attempt hit access denial in the host temporary directory.
Later runs used a worktree-local test temp root. A repeat using global Python
failed at collection because that interpreter lacks `httpx`; the 58-passing
run used the project's virtual environment.

## Static gate findings

`python scripts/ci/run_gates.py --pr` passed workflow policy, private keys,
repo junk, dist consistency, brand logos, design references, agent instructions,
CLI coverage, danger metadata, install methods, dead switches, async routes,
type ignores, source tests, frontend escaping, duplicates, layers, package
interfaces, WebGL, plugin auth, reference docs, docs privacy and public docs.
Privacy, no-new-German and history gates skipped without a base reference.

The repeat of `--only silent-exceptions,function-size,broad-except,file-size` still failed:
three new silent-exception locations, fourteen new function-size violations,
nine grown function-size violations, four grown file-size violations and one
new broad-exception handler. Attribution check after the merge commit
(e67e2afd3): every file these findings name is byte-identical to fork main
(fc4d99a8d), and the merge touches only `check_boot_budget.py` under
`scripts/ci/`. All listed gate failures therefore pre-date this integration
on the fork's own main; the merge and the media-hardening patch add none.
The `shell-bash32` failure remains an environment limitation (no Bash 3.2 on
this Windows host). The baseline has not been raised.

## Current security findings

| ID | Severity | State | Evidence |
|---|---|---|---|
| SEC-01 | P1 | Testing | Lexical share checks and no-follow component open reject UNC, mapped drives and reparse paths; cross-platform test and re-review needed |
| SEC-02 | P1 | Testing | Same opened handle supplies signature and body; first independent re-review found no remaining route open race |
| SEC-03 | P1 | Testing | Bounded signatures reject active content renamed as media; representative negative tests pass |
| SEC-04 | P1 | Partially fixed | OAuth DCR applies public DNS guard and disables environment proxies in three requests; DNS rebinding and real provider acceptance remain |
| SEC-05 | P2 | Testing | Response closes the handle on streaming end and client cancellation; selected tests pass |
| SEC-06 | P2 | Testing | Oversized byte ranges yield 416; selected tests pass |
| SEC-07 | P2 | Open | Safe symlink aliases to local files are rejected; compatibility assessment needed |
| SEC-08 | P1 | Testing | Local preview now requires a persisted session and confines absolute and relative paths to its recorded folder; forged-folder and outside-path tests pass; independent re-review pending |
| SEC-09 | P1 | Testing | Artifact archiving and prose scans use a no-follow opener; directory-swap regression test is skipped where Windows symlink creation is unavailable; independent re-review pending |
| SEC-10 | P2 | Testing | Bare audio/video failures retain the download link; renderer test passes |
| SEC-11 | P1 | Testing | Locked frontend packages changed only for three advisories; npm audit reports zero after lockfile regeneration; installed package verification pending |
| SEC-12 | P1 | Testing | A `/local-media` address written into message text is drawn or followed only when its `session_id` is the session on screen; forged and session-less regressions pass, independent re-review pending |

No credential value was copied into this report. A broader secret/history audit,
installed dependency verification and complete PR gate resolution remain open.
