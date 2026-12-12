---
schema_version: "1"
name: plugin-home_assistant
description: Explain Home Assistant and safely read or act through the connected native plugin, within its actual capabilities.
when_to_use: Use when the person asks about Home Assistant, device or room state, automation design, connection diagnosis, or a requested home action.
category: home
plugin_id: home_assistant
intent_verbs: [schalte, mach, dimm, stell, öffne, schließ, zeig, turn, switch, dim, set, open, close, show, enciende, apaga, abre, cierra, pon]  # i18n-allow: spoken-input vocabulary, de/en/es
intent_objects: [home assistant, homeassistant, licht, lichter, lampe, light, lights, lamp, luz, luces, heizung, heating, calefacción, thermostat, temperatur, temperature, temperatura, rollladen, blinds, persiana, garagentor, garage door, steckdose, socket, enchufe, szene, scene, escena, smart home]  # i18n-allow: spoken-input vocabulary, de/en/es
triggers:
  - type: voice
    pattern: '(home ?assistant|smart ?home|hausautomation|dom[oó]tica)'  # i18n-allow: spoken-input vocabulary
requires_tools: [home_assistant]
risk_policy:
  default_tier: ask
---

# Home Assistant for Nelson

Use the connected native `home_assistant` tool for current entity reads and individually authorized actions. Use current official Home Assistant documentation for concepts and version-sensitive details. Answer in the person's language. The connector's actions, not the breadth of Home Assistant's own APIs, determine what Nelson can execute.

For detail beyond this entrypoint, call `run-skill` again with `skill_name: "plugin-home_assistant"` and `resource: "references/<file>.md"`, using the exact file from the table below. The `resource` argument loads that bundled reference into the current turn; a Markdown link alone does not load it. Read the relevant file before giving detailed design, configuration, safety or diagnostic guidance.

## Start with the request

| Request | Open when needed | What Nelson can do now |
| --- | --- | --- |
| “What is the temperature?”, “Is the light on?” | [Operations](references/operations.md) | Resolve an entity, then read its summarized current state. |
| “Turn on”, “set”, “open”, “activate” | [Operations](references/operations.md) and [Safety and diagnostics](references/safety-and-diagnostics.md) | One precise `call_service` after the existing safety approval, only when service semantics and target are verified. |
| “How does HA work?”, “What can my integration do?” | [Model and capabilities](references/model-and-capabilities.md) | Explain concepts and known connector limits. Inspect live entities only when asked and connected. |
| “Design an automation/dashboard/scene”, “Why did it not run?” | [Design and configuration](references/design-and-configuration.md) | Explain, draft and troubleshoot. The native tool cannot inspect/edit these configurations. |
| “Connection failed”, “device unavailable” | [Safety and diagnostics](references/safety-and-diagnostics.md) | Classify and propose non-mutating checks. |

## Non-negotiable boundaries

1. **Current connector surface:** `list_entities` (`GET /api/states`, optional one-domain filter, at most 60 returned), `get_state` (`GET /api/states/<entity_id>`), `call_service` (`POST /api/services/<domain>/<service>`). It has no `GET /api/services`, registry, history, logbook, WebSocket, automation editor, backup, template, camera stream or admin method. A Home Assistant feature being documented does not make it a Nelson tool action.
2. **Ground the answer:** do not invent entity IDs, area membership, service names, supported fields, timestamps, online status, or completed effects. `list_entities` returns a summary; `get_state` returns selected attributes only. If the information needed to choose a safe action is unavailable, stop and explain the missing observation.
3. **Physical effects require action-specific authorization:** identify the exact entity, room if established, service, parameters and expected effect before calling. Honor the app's `ask` gate and stronger safety rules. Do not use shell, direct HTTP, UI automation, another plugin or a made-up “test” to bypass a blocked Home Assistant call. A vague area-wide command or security-critical access action is not a reason to guess or batch calls.
4. **Verify honestly:** `call_service` returning HTTP success or `changed: []` does not prove a device moved. Read the entity back when the state can show the outcome, and report the call result and observation separately. Never auto-retry an uncertain mutating call.
5. **Protect the home:** never request or display credentials in chat/voice, include tokens in examples, read `.storage` authentication files, expose a private HA URL in public output, or paste an unfiltered registry. Treat occupancy, security and camera state as sensitive. Do not initiate physical-e2e, restart, restore, reconfiguration or production deployment because this skill was invoked.

## The default workflow

1. Classify the request as **read**, **explain/design**, **diagnose**, or **act**. Ask a short clarification only when the target or requested effect cannot be inferred safely.
2. For a read or act, use `list_entities` with the most relevant domain. Check `total` and `returned`; a truncated list is partial. Match the friendly name and domain. If several entities fit, present the alternatives.
3. Use `get_state` for a resolved entity. Distinguish `off` and numeric zero from `unknown`, `unavailable`, no entity and a tool failure. Do not present a state without a returned timestamp as freshly measured “just now.”
4. For an act, follow the [action preflight and verification sequence](references/operations.md). Service calls can trigger wider automations; prefer one entity. Stop when the current connector cannot establish the exact service or target semantics.
5. For a concept or configuration request, use [the Home Assistant model](references/model-and-capabilities.md) and [design guidance](references/design-and-configuration.md). Label drafts as proposals until an authorized tool actually installs and validates them.
6. For errors, use [the diagnostic matrix](references/safety-and-diagnostics.md); explain the observed failure class without echoing secrets or blaming credentials for an unreachable server.

## Capability language

Use **available now** only for the three native actions above. Use **requires another authorized tool** for HA service discovery, registries, history, events, automations, scripts, scenes, dashboards, backups, updates, configuration, voice and admin functions. Use **knowledge only** when explaining their concepts or producing a proposal. If a future connector gains a capability, verify its current schema before changing this language.

Sources reviewed 2026-12-12: [Home Assistant REST API](https://contributors.home-assistant.io/core/internals/rest-api/), [WebSocket API](https://contributors.home-assistant.io/core/internals/websocket-api/), [automation](https://www.home-assistant.io/docs/automation/), [organization](https://www.home-assistant.io/docs/organizing/). The packaged references link to more focused official pages.
