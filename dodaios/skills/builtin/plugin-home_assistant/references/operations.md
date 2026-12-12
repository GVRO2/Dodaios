# Native tool operations: discover, read, act, verify

Use this only after the Home Assistant plugin is connected and the `home_assistant` tool is available. This is guidance for the three existing actions, not authorization to mutate a home. Do not invoke `call_service` to test this reference. Reviewed 2026-12-12 against `dodaios/plugins/tool/home_assistant_rest.py` and the official [REST API](https://contributors.home-assistant.io/core/internals/rest-api/).

## 1. Resolve a request

Extract the user's desired outcome, domain hint, device name, room, time constraint and scope. Prefer an exact named entity over a broad area; the native connector cannot read the area registry. Do not convert “bedroom” into an entity ID by string concatenation. Names may be duplicated or stale.

Call `list_entities` with `action: list_entities` and, when useful, `domain_filter` such as `light`, `sensor` or `climate`. It fetches all states then filters locally, returning up to 60 summaries. `total` counts matching entities, `returned` counts shown entities. `returned < total` is a truncated result; the later entity may be absent from the display. This tool has no pagination. Narrow by domain or request a precise name; do not present the result as exhaustive.

For a single plausible match, call `get_state` with its exact returned `entity_id`. For multiple plausible matches, ask which friendly name or physical location the user meant. For no match, explain the visible search scope and ask for the HA name or check whether the integration exposes the entity. Do not choose the first result just because it appears first.

### State interpretation

| Observation | What to say |
| --- | --- |
| `state: "off"`, `0` or `false` | Report the actual value; this is not missing data. |
| `state: "unknown"` | HA currently does not know the value. Do not infer device offline without more evidence. |
| `state: "unavailable"` | HA marks the entity unavailable; connection/device/integration diagnosis is needed. |
| 404/no entity | The ID was not found at read time; it may have been renamed, removed or never existed. |
| Network/timeout | The app host did not complete a connection to HA. |
| No timestamp in summary | Do not call it a recent measurement. The native tool strips HA timestamps. |
| Attribute missing | Say the connector did not return it. Do not fabricate it from a generic domain profile. |

The `brightness` attribute in HA may use a raw scale while an action can use `brightness_pct`; do not equate them without conversion and an authoritative scale. A climate entity may expose current and target temperature separately. A `binary_sensor` state needs its device class to interpret as door, motion or moisture, but this tool omits that attribute; say “on/off” when meaning is uncertain. Energy and environmental values need returned units. See [entity state and attributes](https://www.home-assistant.io/docs/configuration/state_object/) and [sensor documentation](https://www.home-assistant.io/integrations/sensor/).

## 2. Preflight an action

Physical operations can affect safety, comfort, access, privacy and cost. Before `call_service`, complete all of these:

1. The user asked for an action and its intended effect is clear. A question or proposed automation is not an action request.
2. One exact `entity_id` was returned by a current read. Check its domain and friendly name; resolve duplicates.
3. The requested `domain.service` is supported for that entity or integration, and required fields and allowed values are known from a current authorized source. The present native tool cannot call `GET /api/services` or inspect supported features. If that knowledge is missing, stop and explain the limitation. An example in a generic guide is not proof that this entity supports it.
4. The target scope is bounded. The tool permits `entity_id` to be omitted and accepts arbitrary `data`; do not exploit that to address every entity, a guessed area, or a hidden target. Do not place extra target selectors in `data` without explicit review of the tool and HA semantics.
5. The expected effect, exact device and any additional side effects are stated. Existing HA automations or scripts may react to a service call. For locks, alarms, garages and other access controls, use the strongest applicable safety policy and stop if it cannot express an exact safe request.
6. Obtain the app's action-specific approval. The skill's `ask` tier is a floor; more restrictive safety decisions prevail. Do not replace a denied call with another plugin, shell, browser, raw REST, automation or script call.

Only then call `home_assistant` with `action: call_service`, exact `domain`, exact `service`, exact `entity_id`, and a minimal `data` object only if documented. A single call may be non-idempotent. Never send a speculative service to discover whether it works. `POST /api/states/<entity_id>` is a synthetic HA state write, not real device control, and is outside this tool.

### Illustrative parameter shapes, not executable permissions

| Intent | Common HA action shape | Check before use |
| --- | --- | --- |
| Turn a light on | `light.turn_on`, optional brightness/color fields | Actual entity domain, supported color modes, approved brightness and exact target. |
| Turn a switch off | `switch.turn_off` | Whether the switch powers something critical; exact entity. |
| Set climate target | `climate.set_temperature` with temperature/mode fields | Supported HVAC mode, min/max, units, occupant comfort and costs. |
| Move a cover | Integration-specific `cover` action | Position support, obstruction/safety concerns and current state. |
| Activate a scene | `scene.turn_on` | All entities affected by that scene; the native tool cannot inspect its membership. Stop if scope is unknown. |
| Run a script | Script action name or `script.turn_on`, depending on HA configuration | Script definition and side effects; do not run an opaque script. |
| Lock/alarm/garage | Domain and integration specific | High risk; do not infer support or permission. A human should verify exact effect and policy. |

The official [action documentation](https://www.home-assistant.io/docs/scripts/perform-actions/) and [REST service contract](https://contributors.home-assistant.io/core/internals/rest-api/) describe the general pattern. Current instance service definitions are authoritative for actual fields; Nelson's connector does not expose them. Treat the table as design vocabulary, not an allowlist.

## 3. Verify and report

The `call_service` response contains `called` and a list of summarized `changed` states. That list includes HA states changed by the call; it is not an actuator acknowledgement. It can be empty for a successful command or contain indirect changes. When the effect is observable as an entity state, call `get_state` for the exact entity after the call. Report three separate facts:

1. **Submitted:** the action the tool says it called, if the call returned successfully.
2. **Observed in HA:** what `changed` and a follow-up `get_state` actually show.
3. **Unverified:** physical movement, remote/cloud completion, latent automations or an outcome the connector cannot observe.

If the call times out or the result is uncertain, read current state before considering a retry. Do not auto-retry. If readback is unavailable, say that the effect is unknown and seek a new decision. A state unchanged after a call does not by itself prove failure for a momentary button, script or scene.

## 4. Response patterns

- Read: “Home Assistant currently reports **[state]** for **[friendly name]**. The connector did not return a measurement timestamp, so I cannot confirm how fresh it is.”
- Ambiguous: “I found two matching lights: **A** and **B**. Which one do you mean?”
- Partial list: “I can see 60 of 80 matching entities from this tool, so this is not the complete list.”
- Unsupported: “I can explain how this works in Home Assistant, but my current connector cannot inspect or edit that configuration.”
- Uncertain action: “The service call was submitted, but the follow-up state did not establish the physical result. I will not retry automatically.”

Adapt wording to the person's language and actual tool output; never copy these as a fabricated report.
