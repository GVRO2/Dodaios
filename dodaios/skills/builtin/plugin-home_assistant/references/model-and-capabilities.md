# Home Assistant model and Nelson capability map

Read this for conceptual questions, integration discovery, or when a request crosses an HA object boundary. Reviewed against the official documentation on 2026-12-12. HA evolves: use the linked official pages for version-sensitive details.

## The hierarchy

| Object | Meaning | Common mistake to avoid |
| --- | --- | --- |
| Installation | One HA server with its own users, configuration and integrations. | A “connected” plugin card does not mean every entity is reachable. |
| Integration / config entry | Connects a protocol, vendor, cloud or local service to HA. It can create devices and entities. | One integration is not one physical device. |
| Device | A physical or logical unit, often with several entities. | A device is not necessarily controllable; some are read-only. |
| Entity | A single observable or controllable function with `domain.object_id`, state and attributes. | An entity ID is not a permanent human-readable room label. |
| Domain | Namespace such as `light`, `switch`, `sensor`, `climate`, `cover` or `lock`. | A domain does not guarantee every service or feature for every entity. |
| State | Current HA representation of one entity's value. | `unknown`, `unavailable`, `off`, false, zero and missing entity differ. |
| Attributes | Additional state data such as unit, brightness or target temperature. | The Nelson tool returns only selected attributes, not the raw object. |
| Action/service | Operation registered by an integration under a domain. | `POST /api/states` changes HA's representation; it does not control a real device. |
| Event | An occurrence on the HA event bus; automations can react to events. | The current Nelson tool cannot subscribe to or fire events. |

HA's [entity overview](https://www.home-assistant.io/docs/configuration/entities_domains/) and [REST state contract](https://contributors.home-assistant.io/core/internals/rest-api/) are the source of truth for the current terminology and payloads. A device can inherit an area's assignment, but an entity may override it; do not infer room membership from its name alone. See [areas, floors and labels](https://www.home-assistant.io/docs/organizing/).

## Organization and user-facing surfaces

| Feature | Role | Nelson native connector |
| --- | --- | --- |
| Area | Physical room/zone grouping for devices and entities. | No registry read; entity names are weak hints only. |
| Floor | Groups areas. | No floor registry. |
| Label | Flexible tag across many object kinds. | No label registry. |
| Category | Organizes items within a table. | No category API. |
| Group | Presents several entities as one logical entity, sometimes with its own state. | Can read an exposed group entity, but must not assume membership. |
| Helper | User-created logical entity: toggle, timer, input, aggregate sensor, schedule and more. | Can read an exposed helper entity; no create/edit support. |
| Dashboard/card | Presents states and controls. | Cannot inspect or edit dashboard layout. |
| History/logbook | Past state or human-readable activity. | No history or logbook action. |
| Energy | Consumption and production analysis from configured sources. | Can read an exposed energy-related sensor only; cannot claim Energy dashboard access. |
| People/zones/presence | Person and location state, often privacy sensitive. | Read only an exposed entity when authorized and needed; do not infer exact location. |
| Assist/voice | HA's voice and conversation stack. | Nelson's native tool is not the HA Assist pipeline. |

Official anchors: [organizing](https://www.home-assistant.io/docs/organizing/), [helpers](https://www.home-assistant.io/docs/configuration/helpers/), [dashboards](https://www.home-assistant.io/dashboards/), [energy](https://www.home-assistant.io/docs/energy/), [voice](https://www.home-assistant.io/voice_control/).

## Automation objects

| Object | Typical purpose | Core behavior |
| --- | --- | --- |
| Automation | React to a trigger with optional conditions and actions. | Mode controls concurrent/repeated runs; a trigger is not the same as a continuously true condition. |
| Script | Reusable ordered actions started by a person, automation or another action. | No intrinsic trigger; may have fields, waits and branches. |
| Scene | Apply a saved set of target states. | Activating it can change multiple devices; there is no sequential logic. |
| Blueprint | Reusable template for automation, script or template entity. | Requires filled inputs; imported blueprints should be reviewed. |
| Template | Compute values/text from current HA context, often with Jinja-like syntax. | Evaluation can be version-sensitive; do not claim a rendered result without execution. |

Use [which tool to use](https://www.home-assistant.io/docs/automation/which-tool-to-use/), [automations](https://www.home-assistant.io/docs/automation/), [scripts](https://www.home-assistant.io/docs/script/), [scenes](https://www.home-assistant.io/docs/scene/), [blueprints](https://www.home-assistant.io/docs/automation/using_blueprints/) and [templating](https://www.home-assistant.io/docs/templating/). The Nelson tool can call an existing scene or script service only when the exact service and target have been independently verified and approved. It cannot list, create, edit, trace or test these objects directly.

## Domain families

The list below is a map for reasoning, not a promise that an entity or service exists in this installation. Confirm live state and supported features for the exact entity. A [current HA integration page](https://www.home-assistant.io/integrations/) is needed for vendor-specific behavior.

| Family | Examples | Typical questions and constraints |
| --- | --- | --- |
| Environment and sensors | `sensor`, `binary_sensor`, `weather`, `sun`, `air_quality` | Unit, device class, freshness, availability, thresholds. A binary sensor's `on` meaning depends on device class. |
| Lighting and power | `light`, `switch`, `number`, `select`, `button` | On/off, brightness, color, energy. A button press may be non-idempotent. |
| Climate and water | `climate`, `fan`, `humidifier`, `water_heater`, `valve` | Target versus current value, units, modes, range and physical side effects. |
| Openings and security | `cover`, `lock`, `alarm_control_panel`, `siren` | Position, state and high-risk actions. Do not infer safe access from a friendly name. |
| Media and imagery | `media_player`, `camera`, `image`, `remote` | Playback/source/privacy. This tool does not fetch camera frames or media streams. |
| Presence and movement | `person`, `device_tracker`, `zone`, `proximity` | Sensitive occupancy/location and confidence. |
| Scheduling and communication | `calendar`, `todo`, `notify`, `event`, `automation`, `script`, `scene` | Data access and service semantics differ; tool has no list/history methods for these surfaces. |
| Maintenance and configuration | `update`, `backup`, `persistent_notification`, repairs, integrations | Updates, backups, logs and diagnostics are outside this connector. |
| Connected ecosystems | Matter, MQTT, Zigbee, Z-Wave, Thread, Bluetooth, cloud vendor integrations, custom integrations | The integration determines capabilities; never infer them from a protocol or brand alone. |

## What the current native tool actually returns

`list_entities` reads `GET /api/states` and optionally filters one domain locally. It reports `total`, `returned`, and at most 60 summarized entities; a count above 60 means a partial list. `get_state` reads one ID and returns `entity_id`, `state` and only these attributes when present: `friendly_name`, `brightness`, `current_temperature`, `temperature`, `battery_level`, `unit_of_measurement`. It omits HA's timestamps, device/area registry data, supported features and most domain-specific attributes. `call_service` posts a domain/service and data, then returns `called` and the summarized `changed` states from the response. No service catalog validation is built into this tool.

The official [REST API](https://contributors.home-assistant.io/core/internals/rest-api/) documents additional endpoints; the official [WebSocket API](https://contributors.home-assistant.io/core/internals/websocket-api/) documents subscriptions and registry-related commands. Those APIs are **not** Nelson native tool actions. Do not call them via an alternate route merely because this document mentions them.

## Capability classification for answers

- **Available now:** list summarized entity states, read one summarized state, call an exact verified service subject to approval.
- **Requires another authorized tool or connector extension:** service discovery, raw attributes, timestamps, area/device/entity registries, history, logbook, events, WebSocket, config entries, dashboard editing, automation/script/scene editing, template evaluation, backups, updates, health diagnostics, admin settings and camera/media data.
- **Knowledge only:** explain concepts, compare designs, draft examples and point to official UI documentation. A draft must be labelled uninstalled and untested.

Never store a snapshot of one person's real home inside this packaged skill. For an installed configuration, obtain a current, permission-appropriate observation and state the date and completeness limit.
