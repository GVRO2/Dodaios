---
status: Draft
owner: GVRO
reviewers: [Tech Lead, Security, QA, Mobile]
updated_at: "2026-12-30"
feature_size: XL
---

# Spec — Nelson voice identity, incremental Pilot and native Android

## 1. Context

The owner requests three capabilities inspired by the reference assistant: speaker recognition, low-latency desktop Pilot, and native Android device control. Extend the fork, preserve the existing brain, POAV, voice and restricted mobile companion. See [survey](survey.md) for pinned evidence. Three independently shippable epics, one shared safety contract. Scope XL/full because new optional inference, execution path, native application, credential scope and persistence span multiple modules and PRs.

## 2. Goals

- Local opt-in speaker recognition with multiple consenting profiles and unknown-safe fallback.
- Stream safe desktop actions incrementally using existing POAV, preserving visual verification, approvals and cancellation.
- Native Android companion with scoped pairing, voice/chat, deterministic device functions and a separately activated accessibility Pilot.
- No required paid API, new always-on service, mandatory model download or startup regression. Existing provider policy remains authoritative; offline only when installed models and chosen routes actually support it.

## 3. Non-goals

- Replacing the DodaiOS brain, memory, POAV, home automation, or restricted PWA; merging the elder-care app; always-listening Android background service; automatic biometric authentication; stealth monitoring, lockscreen/security bypass, banking actions, arbitrary shell, unattended outbound actions, public Internet exposure, Play Store release or bundled model weights in MVP.
- No production credentials, biometric samples or app signing secrets in Git. No automatic migration of existing users to new permissions.

## 4. User stories

### US-01: Enroll and manage voices

**As the** owner and consenting household member, **I want** to enroll, inspect, disable and erase a local voice profile, **so that** Nelson can personalize without sharing audio.

### US-02: Recognize the current speaker

**As the** household member, **I want** to receive the correct profile or an explicit unknown result, **so that** personal context is not mixed between people.

### US-03: Operate the desktop incrementally

**As the** desktop owner, **I want** to enable Pilot and issue ordinary desktop requests by voice or text, **so that** the first safe action starts quickly without weakening POAV.

### US-04: Keep control of Pilot

**As the** desktop owner, **I want** to see the current action, approve an exact risky operation and stop instantly, **so that** automation remains observable and interruptible.

### US-05: Pair a native Android companion

**As the** device owner, **I want** to pair and revoke one phone with scoped permissions, **so that** the phone can use the existing assistant without broad desktop authority.

### US-06: Use native phone commands

**As the** phone owner, **I want** to request supported local operations and receive verified outcomes, **so that** simple actions do not need a cloud model.

### US-07: Use Android Pilot

**As the** phone owner, **I want** to explicitly enable accessibility and navigate supported apps, **so that** Nelson can help on the phone without hidden or unrestricted automation.

### US-08: Recover and operate safely

**As the** owner/operator, **I want** to see degraded modes, disconnect, revoke and inspect redacted diagnostics, **so that** failures cannot create unintended actions or disclose sensitive data.

## 5. Acceptance criteria

### AC-01 (US-01) — Enrollment consent

Given an authenticated owner session and affirmative consent from the speaker, when at least three valid recordings of distinct prompted phrases are collected, then show quality checks and create a versioned encrypted voice profile only after confirmation; cancel/poor audio leaves no profile or raw PCM.

### AC-02 (US-01) — Model integrity

Given disabled or absent speaker verification, when ordinary voice starts, then no model download or startup work occurs; explicit setup verifies a pinned artifact digest and license, loads lazily in CPU worker, and reports unsupported/corrupt/unavailable without silently accepting a speaker.

### AC-03 (US-01) — Delete and revoke

Given an enrolled profile, when its owner or authorized admin deletes/revokes it, then matching stops before success is shown, cached embeddings and session hints are invalidated, key material/ciphertext is removed as applicable, and backup restore cannot reactivate it without fresh consent; replay is idempotent.

### AC-04 (US-02) — Multi-speaker matching

Given two or more consented profiles in the same permitted household, when a usable utterance arrives, then normalize the embedding, compare only allowed profiles, require calibrated threshold and top-two margin, and return matched/unknown/ambiguous; never choose the nearest profile unconditionally.

### AC-05 (US-02) — Degraded recognition

Given short speech, silence, noisy overlap, playback, unavailable model, deadline or malformed embedding, when identification is requested, then return explicit unknown/unavailable and omit private recall; the stop/mute path remains usable independently.

### AC-06 (US-02) — Identity is not authority

Given an enrolled voice, recorded replay or synthesized imitation, when a protected operation or private data is requested, then existing authenticated principal and scoped authorization remain mandatory; voice match, spoken yes and model-proposed identity cannot elevate access or replace independent confirmation.

### AC-07 (US-02) — Session isolation

Given a changed or ambiguous speaker, simultaneous endpoints or a revoked profile, when a new turn starts, then invalidate stale identity context, isolate memory by authorized scope and bind results to current turn and device; do not expose another person's private memory.

### AC-08 (US-03) — Explicit mode and compatibility

Given default settings or an unsupported OS/headless session, when Pilot is requested, then existing text/voice/POAV and deterministic fast paths remain unchanged unless the opt-in is valid; display capability/blocker and refuse unsupported input.

### AC-09 (US-03) — Bounded stream parser

Given fragmented streaming output, when a complete allowlisted command with valid typed arguments arrives, then validate exactly one bounded action; incomplete/oversized/unknown/invalid lines perform zero actions; never eval or interpret shell text.

### AC-10 (US-03) — Observe-act-verify

Given current foreground window and frame generation, when a safe action is accepted, then reuse POAV coordinate mapping, native actuation and verification; stale frame, focus change or ambiguous target triggers re-observation; no next mutation before effect verification.

### AC-11 (US-03) — No duplicate effects

Given repeated command, crash after dispatch or connection retry, when the same operation is received, then return stored receipt or uncertain outcome and do not replay a potentially executed action; same key with changed payload is rejected.

### AC-12 (US-04) — Risk confirmation

Given send/post/delete/install/purchase or other protected effect, when a command is proposed, then apply existing risk policy and show exact target and arguments, require fresh authenticated one-time approval bound to operation digest, expiry and current observation; denial/expiry/change causes no action.

### AC-13 (US-04) — Immediate stop

Given active Pilot, when Esc, visible Stop, human mouse takeover, device lock or session revocation occurs, then cancel queued/streaming actions, release input lease and restore cursor/UI; late callbacks cannot actuate; report any already dispatched uncertain action.

### AC-14 (US-04) — Untrusted UI

Given hostile screen content, hidden elements or protected password/security surfaces, when Pilot reads context, then treat content as data, minimize/redact outgoing data, block protected input and never execute instructions embedded in UI or broaden user intent.

### AC-15 (US-05) — Pairing

Given a locally authenticated owner, when a phone redeems a five-minute one-use pairing challenge over trusted HTTPS, then issue per-device scoped credentials, securely store in Android Keystore-backed storage, display scopes/expiry, and reject reused, expired, guessed or cross-origin challenges.

### AC-16 (US-05) — Scope and revocation

Given a phone token, when it accesses an ungranted route/session/device, expires or is revoked, then deny before processing; revoking one device does not revoke other devices; old restricted PWA grants cannot acquire native control and no desktop Control Key is shared.

### AC-17 (US-05) — Continuity and disconnect

Given paired phone chat/voice, when reconnecting or receiving stale events, then resume only authorized conversation, deduplicate receipts, show offline status and do not queue/replay mutations; a revoked session never reconnects automatically.

### AC-18 (US-06) — Deterministic native commands

Given supported OS capability and direct user request, when opening an allowlisted app, controlling media/volume/flashlight or setting an alarm/timer, then route to validated native APIs and confirm observable outcome or explicit unsupported/uncertain result without LLM for matched commands.

### AC-19 (US-06) — Voice and local inference

Given foreground app and granted microphone, when the user presses talk, then visibly capture and stop audio, route to configured local/paired provider only, and handle permission denial/timeout; optional on-device model remains separately gated by measured capability, explicit download and privacy settings.

### AC-20 (US-07) — Accessibility consent

Given Android Pilot off by default, when the user explicitly enables it, then explain data scope, invoke system settings, require foreground session activation and visible stop; permission denial, disablement or unsupported API level fails closed.

### AC-21 (US-07) — Native UI observation

Given an allowed foreground app, when observing and acting, then use fresh accessibility node IDs/generation with bounded text and typed click/scroll/type/back operations; verify observed effects and require re-observation on stale nodes, window change, ambiguity or unsupported surface.

### AC-22 (US-07) — Protected Android surfaces

Given lockscreen, credential/payment/permission dialogs, banking/security apps or sensitive fields, when Pilot attempts interaction, then deny observation/actuation as applicable; outbound/destructive actions in allowed apps require a fresh on-device exact-action confirmation; no background or hidden automation.

### AC-23 (US-07) — Android stop and lifecycle

Given a running Android operation, when user stops, app backgrounds, screen locks, service dies, permission changes or link drops, then cancel outstanding work, release gesture ownership, discard stale callbacks and never resume without new user activation.

### AC-24 (US-08) — Audit and minimization

Given success, denial, timeout or uncertainty, when diagnostics are written, then record trace, operation, bounded redacted reason, outcome and duration; no raw audio, embeddings, passwords, tokens, screen dumps or private conversation; export/delete respects existing privacy policy.

### AC-25 (US-08) — Feature isolation and rollback

Given upgrade, disabled flags, unavailable optional dependencies or rollback, when the app boots and old clients connect, then existing features and PWA permissions remain intact; stop/revoke sessions before rollback and retain deletion tombstones without re-enabling revoked profiles.

### AC-26 (US-08) — Evidence gates

Given implementation is proposed for release, when verification is performed, then record fixed-revision unit/contract/integration tests, desktop fixture evidence, physical Android evidence, privacy/security negative tests and measured latency/recognition rates; no feature advertised as validated without the required evidence.

## 6. Non-functional requirements

Provisional engineering targets, not measured claims. Baselines and hardware recorded before changing defaults.

| ID | Target and measurement |
|---|---|
| NFR-01 | No network/weight load when identity disabled; no boot-critical work; base install and headless startup pass existing tests. |
| NFR-02 | On representative owner CPU, warm embedding p95 <= 300 ms for 1–3 s accepted speech; cap queue to one active inference per worker, deadline 750 ms; unknown on overload. Report CPU/RSS and actual percentiles. |
| NFR-03 | Consented multi-speaker PT-BR calibration: separate enrollment/calibration/holdout by session; at least 100 genuine and 100 impostor trials across 5+ consenting adults, quiet/noisy/TV/near/far; report FAR, FRR, unknown, confidence intervals and replay results. Initial target FAR <= 1%, FRR <= 10% on holdout, not authentication assurance; disable personalization if unmet. |
| NFR-04 | Pilot dispatch p95 <= 150 ms after complete validated safe line, excluding observation/model/verification; compare end-to-end p50/p95 and first action with existing POAV on identical fixture/model; zero duplicate side effects in fault suite. |
| NFR-05 | Stop-to-no-new-actuation p95 <= 150 ms desktop / <= 250 ms Android measured with monotonic clock; no new action after cancellation generation increment; already dispatched OS actions may be uncertain. |
| NFR-06 | Android API 30+ initially proposed; validate emulator plus physical devices at minimum and current supported OS, including permission denial, lock, network loss, process death; no background mic or accessibility automation. |
| NFR-07 | Credentials, embeddings, audio and sensitive UI data excluded from logs, crash reports, analytics and default export; TLS for remote access; opt-in capture; least privilege, deletion and backup restore tested. |
| NFR-08 | Local/unit suites offline and deterministic; no personal app, real accounts, paid API or production phone in CI. Scope parity: Windows feature first, macOS/Linux capability gating without regression, Android standalone optional. |

## 7. KPIs and release criteria

Compare median first-action and task success vs existing POAV across at least 30 identical fixture runs per mode; collect error/stop percentiles and unauthorized actuation count (target zero). Measure genuine/impostor recognition on consented held-out data, not training clips. Track phone pairing success and offline recovery on representative devices. No release without AC coverage, current commit evidence, security review, license review and owner-approved live-device test. No claimed gain without measurements.

## 8. Decisions requiring review

Names, Kotlin/Compose instead of Tauri, feature flags, Android API floor, provisional latency and recognition targets and native pairing protocol are design defaults for review, not owner approval of real permissions or data collection. Android offline model is optional after capability proof, not required for MVP. No implementation or deployment in this documentation change.
