# Tasks — limit-auto-resume

| ID | Task | Status |
|---|---|---|
| T-01 | SDD documentation (`CONTEXT.md`, `spec.md`, `sad.md`, `data-model.md`, ADR-0001/0002) | Done |
| T-02 | `dodaios/agent_chat/limit_resume.py`: eligibility from `seat_health`/`model_fallback` (quota only, session guards, config flag) | todo |
| T-03 | Migration + store for `agent_chat_pending_resumes` (CRUD, supersede, boot scan) | todo |
| T-04 | Deferred card emission with `template: "limit_resume"` + candidate options | todo |
| T-05 | Answer routing: wait / never / switch → decision update + `question_resolved` + immediate resume on switch | todo |
| T-06 | Similar-model candidates via catalog `use_case`/tier + seat-health filter + billing labels (cross-brand) | todo |
| T-07 | `LimitResumeScheduler`: sleep-until-reset, seat-free wait, stale-turn guard, `background_result` send, boot re-arm, unknown-reset probing | todo |
| T-08 | Frontend: `reduce.ts` template branch, localized card, option clicks, `limit_resume_fired` notice | todo |
| T-09 | i18n keys ×5 locales + parity tests | todo |
| T-10 | Cost-budget veto hook + config (`agent_chat.limit_auto_resume`) via `config_writer` | todo |
| T-11 | Dependency: verify/fix cross-provider continuity D1–D3 enough for cross-runner resume, or scope options to verified runners | todo |
| T-12 | Tests: eligibility matrix, store, scheduler (fake clock), restart re-arm, stale guard, frontend Vitest; run `run_gates.py` + selected tests | todo |
