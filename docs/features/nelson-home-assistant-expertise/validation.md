---
title: Nelson Home Assistant expertise validation
status: implemented-local-with-external-gate
updated_at: 2026-12-12
---

# Validation record

This record concerns the SDD and bundled Nelson skill only. No Home Assistant service was called; no physical device, hardware behavior, reboot or production installation was validated.

## Completed local checks

| Check | Result | Scope |
| --- | --- | --- |
| `pytest` on skill bootstrap, instruction standard, builtin skills and native Home Assistant tool | 409 passed, 1 dependency deprecation warning, exit 0 | Parser, packaging refresh and existing tool contract; no live HA calls. |
| `git diff --check` | Exit 0 | Tracked whitespace integrity. |
| Entry-point relative Markdown links | Resolved | All four reference files exist. |
| AC mapping | 16/16 mapped | Scenario plan, not proof of model behavior in a live conversation. |
| `run_gates.py --base origin/main --pr` with the Dodaios virtual environment | 31 gates passed; `plugin-auth-contract` failed, exit 1 | The finding is `telegram: stale e2e evidence; auth/execution configuration changed`. No Telegram file is changed in this branch. This gate remains red; no bypass was applied. |

The first gate attempt used `py -3`, which selected a separate Python lacking `yaml`, `rich` and `click`; four gates then failed at import. Re-running with the installed Dodaios environment resolved those four environment failures. A first `pytest` attempt using the system temporary directory failed during setup due to a local permissions error; a worktree-local `--basetemp` resolved it. These failed attempts are not passing evidence.

## Acceptance evidence and limits

The specification, architecture, ADR and references cover all 16 acceptance criteria at design/review level. The skill parser and bootstrap tests verify that Nelson can load the entrypoint and the resource bundle. The native connector tests verify its existing three actions. These checks do **not** prove that a model will choose a correct service in a live conversation, that a device will respond, or that the current installation is deployed to the person's running app.

The currently red Telegram auth-contract gate belongs to existing repository evidence and needs its own evidence refresh or repository maintainer resolution. It is not evidence of a Home Assistant failure. The Dodaios landing/CI outcome and installed skill state must be recorded separately when available.
