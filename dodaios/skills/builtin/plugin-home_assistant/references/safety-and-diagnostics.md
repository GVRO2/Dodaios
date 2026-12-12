# Safety, privacy and troubleshooting

Read for any physical action, sensitive state, connection failure or uncertain outcome. This reference complements the app's safety engine; it never weakens an approval requirement. Reviewed 2026-12-12 against the native tool, [HA authentication guidance](https://www.home-assistant.io/docs/authentication/) and [REST API](https://contributors.home-assistant.io/core/internals/rest-api/).

## Classify the effect before acting

| Class | Examples | Required behavior |
| --- | --- | --- |
| Read-only | Current sensor/light state | Use one narrow read, disclose missing freshness and sensitive context. |
| Reversible comfort | One light or fan | Resolve exact entity, service semantics and user intent; use existing approval and verify. |
| Potentially expensive or disruptive | Heating/cooling target, power plug, water heater, multi-device scene | Name expected cost/comfort/secondary effects; narrow and verify. |
| Security/access/safety | Lock, garage, gate, alarm, siren, valve, camera privacy control | Treat as high-risk. Do not rely on generic service examples or ambiguous names; stop if exact action, scope or policy is not established. |
| Broad or persistent | Whole-area action, script, automation, integration setting, backup restore, update | May affect many entities or future behavior. Current connector cannot safely inspect full scope; propose review through an authorized surface. |

An existing automation may react to a service call. A scene or script can affect multiple devices even if invoked as one entity. “Reversible” does not mean consequence-free. Do not use a test call on live hardware to learn parameters.

## Authorization and retries

- Explain target, physical effect, parameters and any known secondary effects at action time; follow the app's `ask` gate and any stronger safety gate. A prior request to write a skill or discuss HA is not approval for a later service call.
- Respect denial and cancellation. Do not alter target or route through shell, browser, another tool or raw REST to achieve a blocked effect.
- A timeout or lost response after `call_service` is **uncertain**, because HA may have performed the action. Read current state if possible. Never automatically retry a mutation; seek a fresh decision if the effect remains unknown.
- A call returning `changed: []` is not definitive. Momentary actions, scripts, scenes and integrations may complete with no changed state in this response. If a direct state read cannot verify the requested effect, report that limit.
- Never use `POST /api/states` to simulate a device effect. Official REST docs state it changes the HA state representation, not the physical device.

## Privacy and credential handling

The plugin's stored token is outside the skill. Never ask the user to say or paste it into chat/voice, retrieve it from the store, include it in an example URL, or log it. A long-lived token inherits account permissions, so the owner's choice of account matters. Revoking a token in HA and removing the plugin credential in Dodaios are separate steps; propose both if disconnection is requested. Prefer a private, trusted route to the HA server and valid TLS when available. Do not bypass a certificate warning.

Household data can reveal presence, routines and access state. Answer only the requested question. Do not dump whole entity lists, cameras, precise locations, alarm codes or identifiers into an unrelated response. The current tool's summarized attributes are a privacy boundary, not evidence that a raw state or another tool would be safe to expose.

## Diagnostic matrix

| Observation | Likely layer | Next non-mutating check | Do not infer |
| --- | --- | --- | --- |
| Plugin absent / “not connected” | Dodaios connection state | Check Plugins card and whether the native tool is Live. | HA itself is down. |
| Connect timeout / DNS / refused connection | Network or HA host | Confirm the address is reachable from the *app host* and that HA is running. | Token is wrong. |
| HTTP 401 | Authentication | Check whether the credential was revoked or saved for another instance; reconnect through protected flow. | Device failed. |
| HTTP 403 | Authorization | Check account permission for the requested endpoint/action. | Token is malformed. |
| 404 on `get_state` | Entity identity | Search current entities for rename/removal. | The physical device is off. |
| Entity `unknown` | State availability | Inspect integration/device in HA; distinguish startup from live failure. | Device is necessarily offline. |
| Entity `unavailable` | Device/integration availability | Inspect HA integration and device status, network and logs through an authorized view. | A service call will fix it. |
| Service call fails | Service, target, permission or integration | Verify current service registration, fields and entity support in HA. | Repeating the call is safe. |
| Service call returns no changed states | Outcome uncertain | Read exact entity state; inspect HA trace/logs via another authorized tool if needed. | Nothing happened. |
| List count exceeds 60 | Connector truncation | Narrow by domain/name; state that inventory is partial. | Later entities do not exist. |

The connector does not expose HA logs, repair issues, automation traces, history, service registry or device registry. Troubleshooting steps that need them are instructions for an authorized HA UI or a future connector, not instructions to fabricate tool calls. [HA troubleshooting](https://www.home-assistant.io/docs/configuration/troubleshooting/), [automation troubleshooting](https://www.home-assistant.io/docs/automation/troubleshooting/).

## Installation-specific caution

Do not assume the user's HA runs in Docker, at `localhost:8123`, on Windows, or with a particular integration. When a specific local setup is in scope, verify its current deployment before diagnosing it. A reachable web UI proves only web reachability; a valid token proves only authenticated API access; a state read proves one software response; none proves hardware behavior or production readiness. A local `smart-home` project may have its own separate Home Assistant client and governance gates. Do not merge those capabilities with Nelson's plugin.

## Escalation

If the user wants to create or edit automations, install integrations, restore backups, change credentials, inspect history, or manage access, explain the exact current connector gap and the appropriate HA UI/documentation path. If they want Nelson to perform those operations in future, propose a separately designed connector capability with scoped permissions, explicit approval, tests and a rollback path. Do not claim a skill text alone grants the capability.
