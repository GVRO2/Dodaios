import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Clapperboard, ImageUp, Lock, Trash2 } from "lucide-react";

import { fieldForDetail } from "@/components/pets/CreatePetDialog";
import { CountedField, FieldError, PetDialogFrame } from "@/components/pets/petDialogParts";
import { Button } from "@/components/ui/button";
import { useCreateMotionPet, useUpdateMotionPet } from "@/hooks/usePets";
import { useT } from "@/i18n";
import { framingStyle } from "@/lib/petMotion";
import { PET_STATES, type PetState } from "@/lib/petStates";
import {
  PetsRequestError,
  type MotionChoice,
  type MotionFrame,
  type Pet,
  type MotionPet,
} from "@/lib/petsApi";
import { cn } from "@/lib/utils";

/** Mirrors `dodaios/ui/pets/motion.py` (docs/pets.md, "Motion format"). */
const MAX_NAME = 40;
const MAX_DESCRIPTION = 140;
const MAX_CLIP_LABEL = 80;
const MAX_CLIP_BYTES = 8 * 1024 * 1024;
const MAX_CLIPS = PET_STATES.length;
const MAX_POSTER_BYTES = 8 * 1024 * 1024;
const FRAMES: readonly MotionFrame[] = ["circle", "rounded", "square"];
const PREVIEW_PX = 72;
const ZOOM_RANGE = [1, 3, 0.05] as const;
const FOCUS_RANGE = [0, 1, 0.01] as const;

type Field = "name" | "description" | "clips" | "poster";

/** How one uploaded clip is framed in a square mark. */
export interface ClipFraming {
  focal: [number, number];
  zoom: number;
}

interface ClipEntry {
  key: string;
  file: File | null;
  source?: string;
  /** What the person calls the clip: the uploaded file name until they rename it. */
  label: string;
  url: string;
  framing: ClipFraming;
  framingChanged?: boolean;
}

/** One clip as `buildMotionTable` needs it. */
export interface ClipChoiceSource {
  framing: ClipFraming;
  label?: string;
}

const DEFAULT_FRAMING: ClipFraming = { focal: [0.5, 0.35], zoom: 1 };

function isClip(file: File): boolean {
  const name = file.name.toLowerCase();
  return (
    file.type === "video/mp4" ||
    file.type === "video/webm" ||
    name.endsWith(".mp4") ||
    name.endsWith(".webm")
  );
}

function isPosterImage(file: File): boolean {
  return /^image\/(png|jpeg|webp)$/.test(file.type) || /\.(png|jpe?g|webp)$/i.test(file.name);
}

/**
 * The state table the backend takes (`PetStore.add_motion`): each chosen
 * state names its clip by upload position and carries that clip's framing.
 * A state left unchosen is omitted and borrows through the fallback chain.
 */
export function buildMotionTable(
  choices: Partial<Record<PetState, number | null>>,
  sources: readonly ClipChoiceSource[],
): Partial<Record<PetState, MotionChoice>> {
  const table: Partial<Record<PetState, MotionChoice>> = {};
  for (const state of PET_STATES) {
    const clip = choices[state];
    if (clip === null || clip === undefined || clip < 0 || clip >= sources.length) continue;
    const { framing, label } = sources[clip];
    const name = label?.trim();
    table[state] = { clip, focal: framing.focal, zoom: framing.zoom, ...(name ? { label: name } : {}) };
  }
  return table;
}

/**
 * The upload order the backend should see: only clips some state uses, and
 * the table re-indexed to match, so an unused clip is never sent.
 */
export function compactClips<T>(
  clips: readonly T[],
  table: Partial<Record<PetState, MotionChoice>>,
): { clips: T[]; table: Partial<Record<PetState, MotionChoice>> } {
  const used = [...new Set(Object.values(table).map((choice) => choice!.clip))].sort((a, b) => a - b);
  const remap = new Map(used.map((old, index) => [old, index]));
  const next: Partial<Record<PetState, MotionChoice>> = {};
  for (const [state, choice] of Object.entries(table) as [PetState, MotionChoice][]) {
    next[state] = { ...choice, clip: remap.get(choice.clip)! };
  }
  return { clips: used.map((index) => clips[index]), table: next };
}

/** A still of the clip's first frame, as PNG; rejects when the WebView cannot decode it. */
async function captureStill(url: string): Promise<Blob> {
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  video.src = url;
  try {
    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(() => reject(new Error("timeout")), 8000);
      video.addEventListener("loadeddata", () => {
        window.clearTimeout(timer);
        resolve();
      }, { once: true });
      video.addEventListener("error", () => {
        window.clearTimeout(timer);
        reject(new Error("decode"));
      }, { once: true });
    });
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const context = canvas.getContext("2d");
    if (!context || !canvas.width || !canvas.height) throw new Error("canvas");
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("encode"))), "image/png"),
    );
  } finally {
    video.removeAttribute("src");
    video.load();
  }
}

/**
 * "Create from video": turn short clips of any character into a pet. The
 * person adds clips, frames each one for a square mark, and picks which clip
 * plays for each state; idle is required, the rest borrow through the
 * fallback chain. The poster is the idle clip's first frame unless an image
 * is chosen. Nothing leaves the computer: the pet is stored in the app's own
 * data folder like any pet the person draws.
 */
export function CreateMotionPetDialog({
  open,
  onOpenChange,
  onCreated,
  editingPet,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (pet: Pet) => void;
  editingPet?: MotionPet | null;
}) {
  const t = useT();
  const create = useCreateMotionPet();
  const update = useUpdateMotionPet();
  const formId = useId();
  const clipsInput = useRef<HTMLInputElement>(null);
  const posterInput = useRef<HTMLInputElement>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [clips, setClips] = useState<ClipEntry[]>([]);
  const [choices, setChoices] = useState<Partial<Record<PetState, number | null>>>({});
  const [frame, setFrame] = useState<MotionFrame>("circle");
  const [poster, setPoster] = useState<File | null>(null);
  const [posterUrl, setPosterUrl] = useState<string | null>(null);
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [capturing, setCapturing] = useState(false);

  // A fresh form every time the dialog opens; an edit begins with its saved media.
  useEffect(() => {
    if (!open) return;
    setName(editingPet?.name ?? "");
    setDescription(editingPet?.description ?? "");
    const saved: ClipEntry[] = [];
    const mapped: Partial<Record<PetState, number | null>> = {};
    if (editingPet) {
      for (const state of PET_STATES) {
        const spec = editingPet.motion.states[state];
        if (!spec || spec.from !== state) continue;
        let index = saved.findIndex((entry) => entry.source === spec.clip);
        if (index < 0) {
          index = saved.length;
          saved.push({
            key: spec.clip, file: null, source: spec.clip, label: spec.label ?? spec.clip,
            url: spec.url, framing: { focal: spec.focal, zoom: spec.zoom },
          });
        }
        mapped[state] = index;
      }
    }
    setClips(saved);
    setChoices(mapped);
    setFrame(editingPet?.motion.frame ?? "circle");
    setPoster(null);
    setErrors({});
  }, [open, editingPet]);

  // Object URLs are released when their clip leaves the list or the dialog closes.
  const liveUrls = useRef<Set<string>>(new Set());
  useEffect(() => {
    const current = new Set(clips.filter((clip) => clip.file).map((clip) => clip.url));
    for (const url of liveUrls.current) if (!current.has(url)) URL.revokeObjectURL(url);
    liveUrls.current = current;
  }, [clips]);
  useEffect(
    () => () => {
      for (const url of liveUrls.current) URL.revokeObjectURL(url);
      liveUrls.current = new Set();
    },
    [],
  );

  useEffect(() => {
    if (!poster) {
      setPosterUrl(editingPet?.motion.poster_url ?? null);
      return;
    }
    const url = URL.createObjectURL(poster);
    setPosterUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [poster, editingPet]);

  function addClips(files: FileList | null) {
    if (!files?.length) return;
    const room = Math.max(0, MAX_CLIPS - clips.length);
    const accepted: ClipEntry[] = [];
    let problem: string | undefined;
    for (const file of Array.from(files)) {
      if (!isClip(file)) problem = t("pets.create_motion_dialog.error_not_video");
      else if (file.size > MAX_CLIP_BYTES) problem = t("pets.create_motion_dialog.error_clip_too_big");
      else if (accepted.length >= room) problem = t("pets.create_motion_dialog.error_too_many");
      else
        accepted.push({
          key: `${file.name}:${file.size}:${file.lastModified}:${clips.length + accepted.length}`,
          file,
          label: file.name.slice(0, MAX_CLIP_LABEL),
          url: URL.createObjectURL(file),
          framing: DEFAULT_FRAMING,
        });
    }
    if (accepted.length) {
      setClips([...clips, ...accepted]);
      // The first clip plays idle until the person says otherwise.
      if (choices.idle === undefined || choices.idle === null) {
        setChoices((current) => ({ ...current, idle: clips.length }));
      }
    }
    setErrors((e) => ({ ...e, clips: problem }));
  }

  function removeClip(index: number) {
    setClips((current) => current.filter((_, i) => i !== index));
    setChoices((current) => {
      const next: Partial<Record<PetState, number | null>> = {};
      for (const state of PET_STATES) {
        const value = current[state];
        if (value === undefined || value === null || value === index) continue;
        next[state] = value > index ? value - 1 : value;
      }
      return next;
    });
  }

  function setFraming(index: number, patch: Partial<ClipFraming>) {
    setClips((current) =>
      current.map((clip, i) => (i === index ? { ...clip, framing: { ...clip.framing, ...patch }, framingChanged: true } : clip)),
    );
  }

  function setLabel(index: number, label: string) {
    setClips((current) => current.map((clip, i) => (i === index ? { ...clip, label } : clip)));
  }

  function pickPoster(file: File | undefined) {
    if (!file) return;
    if (!isPosterImage(file) || file.size > MAX_POSTER_BYTES) {
      setErrors((e) => ({ ...e, poster: t("pets.create_motion_dialog.error_poster") }));
      return;
    }
    setErrors((e) => ({ ...e, poster: undefined }));
    setPoster(file);
  }

  const idleClip = choices.idle ?? null;
  const previewClip = idleClip !== null ? clips[idleClip] : undefined;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    const next: Partial<Record<Field, string>> = {};
    if (!trimmed) next.name = t("pets.create_dialog.error_name");
    if (!clips.length) next.clips = t("pets.create_motion_dialog.error_no_clips");
    else if (idleClip === null) next.clips = t("pets.create_motion_dialog.error_no_idle");
    if (next.name || next.clips) {
      setErrors(next);
      return;
    }
    setErrors({});
    let still: Blob | null = poster;
    if (!still && !editingPet && previewClip) {
      setCapturing(true);
      try {
        still = await captureStill(previewClip.url);
      } catch {
        // The WebView could not decode the idle clip: ask for an image.
        setErrors({ poster: t("pets.create_motion_dialog.error_capture") });
        return;
      } finally {
        setCapturing(false);
      }
    }
    if (!still && !editingPet) return;
    const full = buildMotionTable(choices, clips);
    try {
      let pet: Pet;
      if (editingPet) {
        const usedNew = [...new Set(Object.values(full)
          .map((choice) => choice!.clip)
          .filter((index) => clips[index].file !== null))];
        const newIndex = new Map(usedNew.map((old, index) => [old, index]));
        const table: Record<string, Omit<MotionChoice, "clip"> & { clip: string | number }> = {};
        for (const [state, choice] of Object.entries(full)) {
          if (!choice) continue;
          const entry = clips[choice.clip];
          const previous = editingPet.motion.states[state];
          const unchanged = entry.source && previous?.from === state && previous.clip === entry.source;
          table[state] = {
            ...choice,
            clip: entry.source ?? newIndex.get(choice.clip)!,
            ...(unchanged ? { loop: previous.loop, ...(previous.max_ms === null ? {} : { max_ms: previous.max_ms }) } : {}),
            ...(unchanged && !entry.framingChanged ? { focal: previous.focal, zoom: previous.zoom } : {}),
          };
        }
        pet = await update.mutateAsync({
          petId: editingPet.id, poster: still ?? undefined,
          clips: usedNew.map((index) => clips[index].file!), motions: table,
          name: trimmed, description: description.trim(), frame,
          focal: editingPet.motion.focal, zoom: editingPet.motion.zoom,
          minMotionPx: editingPet.motion.min_motion_px,
        });
      } else {
        const { clips: files, table } = compactClips(
          clips.map((clip) => clip.file!), full,
        );
        pet = await create.mutateAsync({
          poster: still!, clips: files, motions: table, name: trimmed,
          description: description.trim(), frame,
        });
      }
      onCreated(pet);
      onOpenChange(false);
    } catch (error) {
      const message = (error as Error).message;
      if (error instanceof PetsRequestError && error.status === 400) {
        const field = fieldForDetail(message);
        const lower = message.toLowerCase();
        setErrors({
          [field === "name" || field === "description"
            ? field
            : lower.includes("poster")
              ? "poster"
              : "clips"]: message,
        });
      } else {
        setErrors({ clips: message });
      }
    }
  }

  const busy = create.isPending || update.isPending || capturing;
  const fieldError = (field: Field) => (
    <FieldError id={`${formId}-${field}-error`} message={errors[field]} />
  );
  const stateLabels = useMemo(
    () => Object.fromEntries(PET_STATES.map((state) => [state, t(`pets.states.${state}`)])),
    [t],
  );

  return (
    <PetDialogFrame
      open={open}
      onOpenChange={onOpenChange}
      busy={busy}
      testId={editingPet ? "edit-motion-pet-dialog" : "create-motion-pet-dialog"}
      title={t(editingPet ? "pets.edit_motion_dialog.title" : "pets.create_motion_dialog.title")}
      description={t(editingPet ? "pets.edit_motion_dialog.description" : "pets.create_motion_dialog.description")}
      widthClass="max-h-[min(92dvh,860px)] w-[min(640px,calc(100vw-32px))]"
      formId={formId}
      submitTestId={editingPet ? "edit-motion-pet-submit" : "create-motion-pet-submit"}
      submitLabel={editingPet ? t("pets.edit_motion_dialog.save") : undefined}
      pendingLabel={editingPet ? t("pets.edit_motion_dialog.saving") : undefined}
    >
      <form
        id={formId}
        noValidate
        onSubmit={(event) => void submit(event)}
        className="min-h-0 flex-1 space-y-5 overflow-y-auto px-6 py-5 scrollbar-jarvis"
      >
        <p className="flex items-start gap-2 rounded-lg bg-secondary/60 p-3 text-sm text-muted-foreground">
          <Lock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          {t("pets.create_motion_dialog.private_note")}
        </p>

        <div className="grid gap-4 sm:grid-cols-2">
          <CountedField
            id={`${formId}-name`}
            label={t("pets.create_dialog.name_label")}
            value={name}
            max={MAX_NAME}
            testId="create-motion-pet-name"
            error={errors.name}
            onChange={setName}
          />
          <CountedField
            id={`${formId}-description`}
            label={t("pets.create_dialog.description_label")}
            value={description}
            max={MAX_DESCRIPTION}
            testId="create-motion-pet-description"
            error={errors.description}
            onChange={setDescription}
          />
        </div>

        <div>
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-sm font-medium text-foreground">
              {t("pets.create_motion_dialog.clips_label")}
            </p>
            <span className="text-xs text-foreground-faint">{`${clips.length}/${MAX_CLIPS}`}</span>
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t("pets.create_motion_dialog.clips_hint")}
          </p>
          <ul className="mt-2 space-y-2" data-testid="create-motion-pet-clips">
            {clips.map((clip, index) => (
              <li
                key={clip.key}
                className="flex items-center gap-3 rounded-lg border border-border bg-background p-2"
              >
                <div
                  className={cn("relative shrink-0 overflow-hidden bg-secondary", frame === "circle" ? "rounded-full" : frame === "rounded" ? "rounded-[22%]" : "")}
                  style={{ width: PREVIEW_PX, height: PREVIEW_PX }}
                >
                  <video
                    src={clip.url}
                    muted
                    loop
                    autoPlay
                    playsInline
                    aria-hidden
                    className="absolute inset-0 h-full w-full object-cover motion-reduce:hidden"
                    style={framingStyle(clip.framing)}
                  />
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-sm text-foreground-faint">{index + 1}</span>
                    <input
                      type="text"
                      value={clip.label}
                      maxLength={MAX_CLIP_LABEL}
                      placeholder={clip.source ?? clip.file?.name}
                      aria-label={t("pets.create_motion_dialog.clip_name").replace("{0}", String(index + 1))}
                      data-testid={`create-motion-pet-clip-label-${index}`}
                      onChange={(event) => setLabel(index, event.target.value)}
                      className="h-7 min-w-0 flex-1 truncate rounded-md border border-transparent bg-transparent px-1.5 text-sm font-medium text-foreground hover:border-border focus-visible:border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                  </div>
                  <FramingSlider
                    label={t("pets.create_motion_dialog.zoom")}
                    range={ZOOM_RANGE}
                    value={clip.framing.zoom}
                    onChange={(zoom) => setFraming(index, { zoom })}
                  />
                  <FramingSlider
                    label={t("pets.create_motion_dialog.focus_x")}
                    range={FOCUS_RANGE}
                    value={clip.framing.focal[0]}
                    onChange={(x) => setFraming(index, { focal: [x, clip.framing.focal[1]] })}
                  />
                  <FramingSlider
                    label={t("pets.create_motion_dialog.focus_y")}
                    range={FOCUS_RANGE}
                    value={clip.framing.focal[1]}
                    onChange={(y) => setFraming(index, { focal: [clip.framing.focal[0], y] })}
                  />
                </div>
                <button
                  type="button"
                  aria-label={t("pets.create_motion_dialog.remove_clip").replace("{0}", String(index + 1))}
                  onClick={() => removeClip(index)}
                  className="grid h-7 w-7 shrink-0 place-items-center self-start rounded-md text-muted-foreground hover:bg-secondary hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Trash2 className="h-4 w-4" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-2"
            disabled={clips.length >= MAX_CLIPS}
            onClick={() => clipsInput.current?.click()}
          >
            <Clapperboard aria-hidden />
            {t("pets.create_motion_dialog.add_clips")}
          </Button>
          <input
            ref={clipsInput}
            type="file"
            multiple
            accept="video/mp4,video/webm,.mp4,.webm"
            className="sr-only"
            tabIndex={-1}
            data-testid="create-motion-pet-clip-input"
            aria-label={t("pets.create_motion_dialog.clips_label")}
            onChange={(event) => {
              addClips(event.target.files);
              event.target.value = "";
            }}
          />
          {fieldError("clips")}
        </div>

        {clips.length > 0 && (
          <fieldset>
            <legend className="text-sm font-medium text-foreground">
              {t("pets.create_motion_dialog.states_label")}
            </legend>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {t("pets.create_motion_dialog.states_hint")}
            </p>
            <div className="mt-2 grid gap-2 sm:grid-cols-2" data-testid="create-motion-pet-states">
              {PET_STATES.map((state) => (
                <label
                  key={state}
                  className="flex items-center justify-between gap-2 rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
                >
                  <span className="text-foreground">{stateLabels[state]}</span>
                  <select
                    data-testid={`create-motion-pet-state-${state}`}
                    value={choices[state] ?? ""}
                    onChange={(event) => {
                      const value = event.target.value;
                      setChoices((current) => ({
                        ...current,
                        [state]: value === "" ? null : Number(value),
                      }));
                    }}
                    className="h-8 min-w-0 max-w-[60%] rounded-md border border-border bg-background px-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <option value="">
                      {state === "idle"
                        ? t("pets.create_motion_dialog.choose_clip")
                        : t("pets.create_motion_dialog.borrow")}
                    </option>
                    {clips.map((clip, index) => (
                      <option key={clip.key} value={index}>
                        {`${index + 1} · ${clip.label.trim() || clip.source || clip.file?.name || ""}`}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <p id={`${formId}-frame`} className="text-sm font-medium text-foreground">
              {t("pets.create_motion_dialog.frame_label")}
            </p>
            <div
              role="radiogroup"
              aria-labelledby={`${formId}-frame`}
              className="mt-1.5 inline-flex rounded-lg border border-border bg-background p-0.5"
            >
              {FRAMES.map((option) => (
                <button
                  key={option}
                  type="button"
                  role="radio"
                  aria-checked={frame === option}
                  data-testid={`create-motion-pet-frame-${option}`}
                  onClick={() => setFrame(option)}
                  className={cn(
                    "rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    frame === option
                      ? "bg-secondary text-foreground-strong"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {t(`pets.create_motion_dialog.frame_${option}`)}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p className="text-sm font-medium text-foreground">
              {t("pets.create_motion_dialog.poster_label")}
            </p>
            <div className="mt-1.5 flex items-center gap-3">
              <div className="grid h-12 w-12 shrink-0 place-items-center overflow-hidden rounded-md bg-secondary">
                {posterUrl ? (
                  <img src={posterUrl} alt="" className="h-full w-full object-cover" />
                ) : (
                  <ImageUp className="h-5 w-5 text-muted-foreground" aria-hidden />
                )}
              </div>
              <div className="min-w-0">
                <p className="text-xs text-muted-foreground">
                  {t("pets.create_motion_dialog.poster_hint")}
                </p>
                <div className="mt-1 flex gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => posterInput.current?.click()}
                  >
                    {t("pets.create_motion_dialog.poster_choose")}
                  </Button>
                  {poster && (
                    <Button type="button" variant="ghost" size="sm" onClick={() => setPoster(null)}>
                      {t("pets.create_dialog.manifest_remove")}
                    </Button>
                  )}
                </div>
              </div>
              <input
                ref={posterInput}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                className="sr-only"
                tabIndex={-1}
                data-testid="create-motion-pet-poster-input"
                aria-label={t("pets.create_motion_dialog.poster_label")}
                onChange={(event) => {
                  pickPoster(event.target.files?.[0]);
                  event.target.value = "";
                }}
              />
            </div>
            {fieldError("poster")}
          </div>
        </div>
      </form>
    </PetDialogFrame>
  );
}

/** One framing control: `range` is `[min, max, step]`. */
function FramingSlider({
  label,
  range: [low, high, step],
  value,
  onChange,
}: {
  label: string;
  range: readonly [number, number, number];
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      <span className="w-16 shrink-0">{label}</span>
      <input
        type="range"
        min={low}
        max={high}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="h-1.5 min-w-0 flex-1 accent-accent"
      />
    </label>
  );
}
