---
status: Draft
updated_at: "2026-12-10"
---

# Implementation slices — assistant-avatar-motion

This is sequencing for a future implementation, not a claim that the feature or personal assets have been approved.

| Order | Deliverable | Completion evidence |
|---|---|---|
| T1 | Validate the versioned pack schema and implement a pure state-to-render-plan resolver using the existing `PetState` fallback chain. | Two unrelated synthetic packs and malformed-pack tests satisfy AC-03 to AC-05 and AC-10. |
| T2 | Add poster-first image/video adapters with cancellation, visibility, reduced-motion, decoder failure, and one-shot end handling. | Adapter tests and runtime checks satisfy AC-03, AC-05 to AC-07. |
| T3 | Wire the assistant visual boundary through `PetMark` and the lead portrait; preserve active-pet precedence and current labels. | P0 desktop journey and focused component tests satisfy AC-01, AC-02, and AC-09. |
| T4 | Extend the shared appearance choice to the onboarding guide and Society lead preview after size and layout review. | P1 desktop journey; no change to other agents. |
| T5 | Prepare a private candidate pack from owner media: poster, suitable crops, encoded variants, manifest, and source provenance. | Human review of likeness, motion fit, visible marks, and exact export; no media in Git. |
| T6 | Decide the distribution scope of the exact approved pack, then package only the assets covered by that decision. | Explicit owner approval plus artifact inspection for AC-08. |
| T7 | Scope a separate compatible world companion if desired. | New 3D design and native interaction evidence; no MP4-to-model assumption. |

Dependencies: T1 precedes T2 and T3; T2 and T3 precede T4. T5 may run privately in parallel with T1–T4. T6 requires T5 and the owner's exact-file decision. T7 is independent of the 2D renderer and must not block its generic engine.

For every frontend slice, run relevant tests and static gates, rebuild `dodaios/ui/web/frontend/dist`, inspect the served bundle, and verify the visible behavior in the desktop Dev app. Technical tests and generated frames do not replace visual or likeness acceptance.
