---
title: Nelson Home Assistant connector expansion validation
status: implemented-pending-review
updated_at: 2026-12-12
---

# Validation evidence

## Unit and contract tests (no network, no home mutation)

| Command | Result |
| --- | --- |
| `pytest tests/unit/plugins/tool/test_home_assistant_connector.py tests/unit/plugins/tool/test_home_assistant_rest.py` | 72 passed (61 new, 11 existing unchanged). |
| `pytest tests/unit/marketplace/test_all_cards_parse.py tests/unit/brain/test_usage_card_injection.py tests/unit/plugins/tool/test_home_assistant_connector.py tests/unit/skills` | 1088 passed. |
| `pytest tests/unit/model_texts` after a deliberate regeneration | 42 passed; only `lead_tool_descriptions` (+0.9 %) and `lead_tool_schemas` (+2.2 %) changed. Line-ending noise and a machine-specific coding-agent ordering in other snapshots were not committed. |
| `ruff check`, `ruff format --check`, `mypy` on the three connector modules | clean. |

Selected-suite and gate results are recorded by the landing run (`scripts/agent_land.py`).

## Read-only live smoke against the local Home Assistant

Home Assistant `2026.6.4` in the local container, the connected token (owner,
administrator). Only read actions ran; each was asserted `safe` by
`risk_tier_for_args` before the call, and each output was checked not to contain
the access token. Counts only; no names, IDs or values recorded here.

| Action | Result |
| --- | --- |
| `get_overview` | ok; version, time zone, units, admin flag, 17 entity domains, 132 integrations, repair count; no coordinates or URLs. |
| `list_areas` | ok; 4 areas, 0 floors, 0 labels. |
| `list_devices` | ok; 12 devices. |
| `list_entities area=<first area>` | ok. |
| `list_services` / `domain=light` | ok; 62 domains / 3 light services with fields. |
| `get_state full_attributes` (a sensor) | ok; timestamps and attributes. |
| `get_history` (a sensor, 24 h), `get_logbook` (6 h) | ok. |
| `list_issues`, `get_logs`, `check_config`, `get_backups` | ok (admin actions reachable with this token). |
| `render_template` | ok. |
| `get_dashboard` | first run exposed `config_not_found` for the auto-generated default dashboard; fixed to report `auto_generated`, re-run ok. |
| `list_calendar_events` | first run exposed a 404 (no calendar integration); fixed to report zero calendars, re-run ok. |

Not exercised live: `get_definition` and `get_traces` (this installation has no
automations), and every write action (`call_service`, `save_*`,
`delete_definition`, `create_backup`). Writes are covered by unit tests only; no
physical or configuration change was made to the home.

## Boundaries

- No physical end-to-end validation; no hardware behavior is claimed.
- Admin-only behavior on a non-admin token is covered by unit tests, not live.
