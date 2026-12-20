# Fork ideas: implementation status

Last reviewed: 2026-12-20, against `main` at `ebecdc19fe`.

This is the working checklist for the fork ideas catalogued in the owner's local
`l.md`. That report is an audit snapshot, not a current implementation tracker.
**Merged** means the cited PR is in `main` and covers the stated idea; it does
not claim a live-device or release acceptance test. **Partial** means some
parts are present and the remaining parts are listed. **Review** means the
specific feature has no sufficient landing evidence yet; inspect the current
implementation before coding or marking it absent. A checked component means
source or merge evidence was found, not that hardware or external services
were tested.

## Lots 1–10

| Lot | Status | Landing evidence |
| --- | --- | --- |
| 1 | Merged | PR #56: Society busy retry, Wake-on-LAN, API-key autofill guard |
| 2 | Merged | PR #59: local semantic wiki, exact identifier recall, expiry review |
| 3 | Merged | PR #61: IDE Git workflow, type diagnostics, path guards, bundle freshness |
| 4 | Merged | PR #62: model modes, paid fallback guard, warm ACP pool, fan-out, skill ledger |
| 5 | Merged | PR #63: chat topics, final-only view, global STOP, attachment grounding |
| 6 | Merged | PR #60: echo latency, accented wake names, telephony cleanup, local clock, sentence TTS |
| 7 | Merged | PR #64: faster computer-use launch, stop card, passkeys, shader pets |
| 8 (8.1–8.5) | Merged | PR #67: worker authorization, administrative edge guard, credential/path/parser guards, Windows restart, OpenRouter privacy/fallback |
| 9 (9.1–9.5) | Merged | PR #65: task dependencies, capacity checkpoints, prompt cache stability, bounded meetings, durable Society delivery |
| 10 (10.1–10.4) | Merged | PR #66: STOP tickets, false-save guard, chat UX, operations supervisor |

## Lots 11–14, by idea

| Idea | Status | Present in `main` | Next check or remaining work |
| --- | --- | --- | --- |
| 11.1 Phone companion | Partial | PR #69: paired mobile chat. PR #85: read-only reminders and monthly spend. | Audit resumable file transfers and remote model/brain switching, including permission boundaries. |
| 11.2 Push and timed approval | Merged | PR #69: presence-aware Web Push and timed approve-always. | Live phone delivery was not established by the merge evidence. |
| 11.3 Mobile voice and responsive shell | Partial | `mobile_routes.py` exposes voice notes and WAV speech; `mobile/app.ts` records and plays them. | Audit the responsive drawer, iOS input sizing and two-step restart on a phone. |
| 12.1 Local TTS choices | Partial | PR #68: user-installed Piper voices. PR #84: Kokoro. `voice_engine/tts/pocket.py` contains a Pocket engine. | Audit Pocket selection in the app and Piper colour/DSP controls; Kokoro model playback was not tested locally. |
| 12.2 Live call voice and looks | Review | The upstream call card is present. | Check app-voice output, orb-only view and Sentinel Ring separately; no landing evidence for this full idea. |
| 12.3 Capture and language ergonomics | Partial | Existing hold-to-talk and microphone selection; `search_web.py` uses key-free Open-Meteo weather. | Audit mic cancel cleanup, STT preview/final, dual-language subtitles and multi-command speech queue. |
| 13.1 Navigation oracle | Review | No merged fork PR is recorded for this idea. | Compare the current computer-use engine with upstream #1690 before porting. |
| 13.2 Browser and desktop safeguards | Review | `cu/engine.py` contains a page-injection warning. | Audit outline sanitization, Windows black-frame recovery, browser profiles and media/window controls individually. |
| 13.3 Voice fast route and local model readiness | Partial | PR #83: direct Git status and workspace-list voice routes. | Audit actual-generation readiness, RAM guard and compact local-model prompts. |
| 14.1 Command center and work ledger | Merged | PR #70; command center and `ops/work_ledger.py` are in `main`. | Live workflow acceptance remains separate from merge status. |
| 14.2 Controlled memory and import | Merged | PR #70; project memory sync and import are in `main`. | Live external-vault acceptance remains separate from merge status. |
| 14.3 Providers, CI and extras | Partial | PRs #70, #71, #74 and #89: provider/gateway work, backtesting and extra language catalogs including Japanese. | Audit each remaining optional item, especially Canvas LMS and a distinct `pt-PT` catalog; no complete Canvas landing evidence. |

### Remaining fork-idea checks

- [ ] 11.1: assess resumable transfers and remote model switching, including
  device permissions and recovery after interruption.
- [ ] 11.3: verify the mobile voice flow and responsive shell on a real phone;
  implement any missing drawer, input sizing or restart confirmation behavior.
- [ ] 12.1: establish Pocket availability in the app and audit Piper DSP;
  validate Kokoro playback with an installed model.
- [ ] 12.2: audit and, where missing, add app-voice live calls, orb-only mode and
  Sentinel Ring without replacing the fork's voice stack.
- [ ] 12.3: audit mic cleanup and STT stages; add separate subtitle language
  selection and a multi-command speech queue where missing.
- [ ] 13.1: compare navigation oracle behavior with upstream #1690 and port
  only the missing computer-use contracts.
- [ ] 13.2: audit page-outline injection handling, black-frame recovery,
  browser profiles and media/window controls before selecting ports.
- [ ] 13.3: verify generation-based local-model readiness, memory budgeting
  and prompt size; implement gaps supported by a reproducible case.
- [ ] 14.3: decide the optional Canvas LMS and `pt-PT` scope separately;
  validate any external account integration before marking it complete.

## Separate upstream reconciliation

These are not part of the 26 numbered ideas above. Track them independently
from the fork audit so an upstream merge commit is not mistaken for an imported
feature. `docs/upstream-sync.md` records the held-back files and tests.

- [ ] Responsiveness changes from upstream #2599/#2581: reconcile the chat
  store and its fork-only pagination/move behavior; protect history integrity.
- [ ] Prompt rail from upstream #2523: reconcile timeline dependencies and
  check the browser behavior.
- [ ] Canopy runtime: source is in the tree, but there is no mounted product
  surface while its external installer is unavailable.

## Next audit order

1. Close the small, independently checkable gaps in 11.3, 12.1 and 12.3.
2. Audit 13.3's local-model readiness and 13.1/13.2 against the current
   computer-use implementation.
3. Design the permission and data contracts for 11.1's remaining controls.
4. Reconcile the upstream prompt rail and chat-store responsiveness in
   separate branches, with focused history and browser checks.

Update a row only with a merged PR, a cited source check, or a concrete
runtime observation. Split a partial row when its subfeatures need separate
implementation or acceptance work.
