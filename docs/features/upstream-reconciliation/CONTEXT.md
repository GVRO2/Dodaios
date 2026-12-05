---
status: In Progress
updated_at: "2026-12-04"
feature_size: XL
---

# Context: fork and upstream reconciliation

The owner wants the fork to retain its account-aware agent sessions, cloud
integration, model controls, and local file behavior while adopting applicable
upstream security and platform changes. This is a sequence of independently
verifiable epics, not a claim that one merge completes the mission.

## Verified starting point

| Reference | SHA or state |
|---|---|
| Fork remote in this checkout | `fork` = `GVRO2/Dodaios` |
| Official remote in this checkout | `origin` = `Dodaios/Dodaios` |
| Fork main | `ed4b0cba5df67259c661f6220f3a6a5107d3f58c` |
| Official main | `9af13183c643538a2e348c9f924f7a27ae488299` |
| Merge base | `231d7adab7a21ba620161b0fa08f33328aecd201` |
| Divergence | Fork 134 commits ahead, 17 behind |
| Shared checkout | `main`, dirty with unrelated chat work; do not edit it |
| Integration checkout | `codex/upstream-reconciliation` in a separate worktree |

The names of the remotes differ from the mission's examples. Every command in
this work uses the verified remote URLs and preserves the shared checkout.

## Trust and operational boundaries

- No paid provider probe, credential change, history rewrite, release, remote
  push, or protected-main merge is part of local validation.
- The local media route must reject network shares before filesystem access,
  keep relative paths inside the selected folder, and refuse active content
  disguised as media. It must retain legitimate image, video and audio previews.
- An upstream commit's presence in history is insufficient evidence that the
  fork's parallel sessions, routes and UI still work.
- A locally passing fake or unit test does not establish account acceptance,
  desktop visual acceptance, cross-platform CI, or release readiness.

## Decisions pending evidence

- Merge all 17 upstream commits in this isolated worktree, then inspect the
  single simulated textual conflict and run impact tests. Revert this plan if
  semantic regressions cannot be repaired without sacrificing fork behavior.
- The local-media file-open race and the upstream OAuth hostname validation
  finding require separate review after the first security checkpoint.
