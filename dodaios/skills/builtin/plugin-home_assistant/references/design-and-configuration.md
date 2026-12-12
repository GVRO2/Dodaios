# Design Home Assistant solutions without claiming installation

Use for explanatory or planning requests. Nelson's three-action connector cannot create, inspect, edit or test HA automations, scripts, scenes, blueprints, helpers, dashboards, templates, integrations, backups or system settings. A design here is a proposal until another authorized path applies it and verifies the result. Reviewed 2026-12-12.

## Choose the right HA object

| Need | Usually use | Why / key distinction |
| --- | --- | --- |
| React when a state, time, location or event occurs | Automation | Trigger + optional conditions + actions; choose a concurrency mode. |
| Run a reusable sequence on demand | Script | Starts when invoked; no built-in trigger. |
| Apply a known set of states together | Scene | Fast multi-entity target state, no branching or waits. Activation is a physical action. |
| Reuse a design across devices/rooms | Blueprint | Parameters shape a generated automation/script; review third-party content. |
| Store a toggle, choice, number, timer or derived value | Helper | Logical entity; may be consumed by automations and dashboards. |
| Present and control devices | Dashboard/cards | A view; does not itself add an integration or make an entity available. |
| Integrate a device or cloud service | Integration | Creates configuration entries and often devices/entities; available controls vary by vendor. |

Source: [which tool to use](https://www.home-assistant.io/docs/automation/which-tool-to-use/), [configuration overview](https://www.home-assistant.io/docs/configuration/overview/).

## Draft an automation

Ask for the desired outcome and identify these fields before generating YAML or visual-editor steps:

1. **Trigger:** what changes or time occurs; entity/device/event, thresholds and duration. A condition does not start an automation. For a noisy sensor, consider debounce/duration and unavailable states.
2. **Conditions:** time, presence, state, safety constraints and null/unavailable behavior. State whether they apply at trigger time or later within actions.
3. **Actions:** exact targets and order; delays, waits, branches, notifications and rollback/recovery if needed. A script may reduce duplication.
4. **Mode:** `single`, `restart`, `queued` or `parallel` depending on overlapping triggers. Explain the chosen behavior and max concurrency if relevant.
5. **Scope and failure:** affected devices, permissions, network dependence, what happens when one entity is unavailable, and whether an action might run twice.
6. **Validation:** how a person will inspect the automation trace, test a condition/trigger, and confirm physical effect under explicit authorization. A syntax check alone is not a physical test.

Return a concise plain-language flow first. Supply configuration text only when the user wants it, label it **proposed**, and include the target HA version or note that syntax requires version verification. Do not claim the draft is active. Official references: [automation basics](https://www.home-assistant.io/docs/automation/basics/), [triggers](https://www.home-assistant.io/docs/automation/trigger/), [conditions](https://www.home-assistant.io/docs/scripts/conditions/), [actions](https://www.home-assistant.io/docs/automation/action/), [modes](https://www.home-assistant.io/docs/automation/modes/), [traces](https://www.home-assistant.io/docs/automation/troubleshooting/).

## Scripts, scenes and helpers

- **Script:** decide inputs/fields, action order, error/timeout handling and whether repeated calls are safe. It can call physical services; triggering it is not a read-only operation. [Scripts](https://www.home-assistant.io/docs/script/).
- **Scene:** list every intended entity and target state; activation may immediately affect several devices. Do not invoke an unknown scene via Nelson to discover what it does. [Scenes](https://www.home-assistant.io/docs/scene/).
- **Blueprint:** inspect the source, required inputs, update behavior and action scope. A blueprint is a template, not an installed automation. [Blueprints](https://www.home-assistant.io/docs/automation/using_blueprints/).
- **Helper:** choose stored versus computed state. A helper can change automation behavior; changing it is not automatically harmless. [Helpers](https://www.home-assistant.io/docs/configuration/helpers/).
- **Template:** state source and type, fallback for `unknown`/`unavailable`, unit and time zone. Do not claim a template's result without running it in HA's Template editor or another authorized tool. [Templating](https://www.home-assistant.io/docs/templating/).

## Entity and integration organization

Ask whether the user means to rename an entity, change its area, add a label, assign a floor, expose it to Assist, or alter a device/integration. Those operations have different ownership and effects. An entity can override the device's area. A name change may break configuration that refers to its entity ID; inspect references before proposing it. A disabled or unavailable entity is not the same as a device removed from an integration. Official references: [areas/floors/labels](https://www.home-assistant.io/docs/organizing/), [devices and services](https://www.home-assistant.io/docs/configuration/integration/), [Assist exposure](https://www.home-assistant.io/voice_control/voice_remote_expose_devices/).

For a vendor-specific request, determine the integration and device model from current HA UI or an authorized inventory, then consult that integration's official HA page and, when needed, the vendor's own documentation. Do not generalize from `light` or `lock` domain alone. Custom integrations may differ from official ones and can change independently of HA Core.

## Dashboards, history, energy, notifications and voice

- **Dashboard:** define audience, read/control separation, card states and mobile layout. A dashboard control can call an action; design permissions and confirmation accordingly. [Dashboard docs](https://www.home-assistant.io/dashboards/).
- **History/logbook:** distinguish state history from events and recorder retention. The native Nelson tool only returns a current summary, so it cannot answer “what happened yesterday?” from HA history. [History integration](https://www.home-assistant.io/integrations/history/), [Logbook](https://www.home-assistant.io/integrations/logbook/).
- **Energy:** distinguish power (instantaneous) from energy (accumulated) and check units/statistics before drawing conclusions. Nelson cannot inspect the Energy dashboard through this connector. [Energy management](https://www.home-assistant.io/docs/energy/).
- **Notifications and calendar/to-do:** explain that services and data may exist, but this tool cannot read calendars, to-do items or notification history. Avoid sending a notification as a “test” without an authorized action request. [Notifications](https://www.home-assistant.io/integrations/notify/).
- **Voice/Assist:** HA Assist, speech pipelines, wake words and exposed entities are separate from Nelson's voice and skill routing. A Home Assistant Assist capability is not automatically available through this native connector. [Voice control](https://www.home-assistant.io/voice_control/).
- **Backups, updates and repairs:** explain the HA UI process and side effects; do not restore, update or restart via a guessed service. [Backups](https://www.home-assistant.io/common-tasks/general/#backups), [Settings](https://www.home-assistant.io/integrations/config/).

## Design response contract

State the goal, assumptions, HA objects involved, a proposed flow, exact affected targets if known, expected failure modes, and a verification plan. Distinguish **observed current configuration** from **proposed change**. If the native connector cannot retrieve the required configuration, say exactly what is missing and where the owner can inspect it in HA. Do not invent approval, installation, execution or physical validation.
