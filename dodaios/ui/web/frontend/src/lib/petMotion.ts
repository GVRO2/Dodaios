/**
 * What a motion pet shows for one state at one size: the pure half of
 * `PetMotion` (`docs/pets.md`, "Motion format").
 *
 * The answer depends only on the pack, the semantic state, the box size,
 * the reduced-motion preference and which clips already failed to play, so
 * a different pack (other files, other lengths, other states left out)
 * changes the picture without touching the places that draw it.
 */
import { STATE_FALLBACKS, type PetState } from "@/lib/petStates";
import type { PetMotionClip, PetMotionPack } from "@/lib/petsApi";

/** Why a plan shows the still poster instead of a clip. */
export type PosterReason = "reduced-motion" | "compact" | "no-clip" | "failed";

export interface Framing {
  focal: [number, number];
  zoom: number;
}

export type MotionPlan =
  | { kind: "poster"; posterUrl: string; framing: Framing; reason: PosterReason }
  | {
      kind: "clip";
      posterUrl: string;
      framing: Framing;
      url: string;
      loop: boolean;
      /** Cut-off of a one-shot clip; null for a loop. */
      maxMs: number | null;
      /** The state whose clip plays (the requested one or a fallback). */
      from: string;
    };

export interface PlanOptions {
  /** Edge length of the box in CSS pixels. */
  px: number;
  reduced: boolean;
  /** Clip URLs that failed to load or decode in this window. */
  failed?: ReadonlySet<string>;
}

/**
 * The clip for `state`: the backend sends every state resolved, but an
 * older or hand-made answer may leave some out, so the chain is walked here
 * too. It ends at `idle`, which every pack has.
 */
export function clipFor(pack: PetMotionPack, state: PetState): PetMotionClip | null {
  let current: PetState | undefined = state;
  for (let hop = 0; current && hop <= 10; hop += 1) {
    const clip = pack.states[current];
    if (clip && typeof clip.url === "string" && clip.url) return clip;
    current = current === "idle" ? undefined : STATE_FALLBACKS[current];
  }
  return null;
}

function packFraming(pack: PetMotionPack): Framing {
  return { focal: safeFocal(pack.focal), zoom: safeZoom(pack.zoom) };
}

function safeFocal(value: unknown): [number, number] {
  if (Array.isArray(value) && value.length === 2) {
    const [x, y] = value.map((n) => (typeof n === "number" && Number.isFinite(n) ? n : 0.5));
    return [Math.min(1, Math.max(0, x)), Math.min(1, Math.max(0, y))];
  }
  return [0.5, 0.5];
}

function safeZoom(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(4, Math.max(1, value)) : 1;
}

export function resolveMotionPlan(
  pack: PetMotionPack,
  state: PetState,
  { px, reduced, failed }: PlanOptions,
): MotionPlan {
  const posterUrl = pack.poster_url;
  const still = (reason: PosterReason): MotionPlan => ({
    kind: "poster",
    posterUrl,
    framing: packFraming(pack),
    reason,
  });
  // Reduced motion wins before anything loads (spec AC-06).
  if (reduced) return still("reduced-motion");
  const threshold = typeof pack.min_motion_px === "number" ? pack.min_motion_px : 32;
  if (px < threshold) return still("compact");
  const clip = clipFor(pack, state);
  if (!clip) return still("no-clip");
  if (failed?.has(clip.url)) return still("failed");
  return {
    kind: "clip",
    posterUrl,
    framing: { focal: safeFocal(clip.focal), zoom: safeZoom(clip.zoom) },
    url: clip.url,
    loop: clip.loop !== false,
    maxMs: clip.loop === false ? (typeof clip.max_ms === "number" ? clip.max_ms : 6000) : null,
    from: clip.from ?? state,
  };
}

/** CSS that keeps `framing.focal` in view of a square box and zooms around it. */
export function framingStyle(framing: Framing): {
  objectPosition: string;
  transform?: string;
  transformOrigin: string;
} {
  const [x, y] = framing.focal;
  const at = `${Math.round(x * 1000) / 10}% ${Math.round(y * 1000) / 10}%`;
  return {
    objectPosition: at,
    transformOrigin: at,
    ...(framing.zoom > 1 ? { transform: `scale(${framing.zoom})` } : {}),
  };
}
