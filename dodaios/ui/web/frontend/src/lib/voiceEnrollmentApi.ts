export interface VoiceProfile {
  id: string;
  subject_ref: string;
  name: string;
  created_ms: number;
}

export interface VoiceStatus {
  enabled: boolean;
  validated: boolean;
  turns_connected: boolean;
  profiles: VoiceProfile[];
}

export interface EnrollmentStart {
  session_id: string;
  prompts: string[];
  expires_in_seconds: number;
}

export interface SampleResult {
  accepted: boolean;
  issue: string | null;
  recordings: number;
  ready: boolean;
}

const BASE = "/api/speaker";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, init);
  const payload = await response.json() as { detail?: string } & T;
  if (!response.ok) throw new Error(payload.detail || `HTTP ${response.status}`);
  return payload;
}

export const voiceStatus = () => request<VoiceStatus>("");
export const beginEnrollment = (name: string, owner: boolean, consent: boolean) =>
  request<EnrollmentStart>("/enroll", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, owner, consent }),
  });
export const sendSample = (sessionId: string, phraseId: string, audio: Blob) =>
  request<SampleResult>(`/enroll/${sessionId}/samples/${phraseId}`, {
    method: "POST", headers: { "Content-Type": "audio/wav" }, body: audio,
  });
export const confirmEnrollment = (sessionId: string) =>
  request<{ id: string; too_close: string[] }>(`/enroll/${sessionId}/confirm`, { method: "POST" });
export const cancelEnrollment = (sessionId: string) =>
  request<{ cancelled: boolean }>(`/enroll/${sessionId}`, { method: "DELETE" });
export const revokeProfile = (profileId: string) =>
  request<{ revoked: boolean }>(`/profiles/${profileId}`, { method: "DELETE" });

/** One mono PCM16 WAV, resampled by the browser to the model's 16 kHz input. */
export async function recordEnrollmentSample(signal: AbortSignal): Promise<Blob> {
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
    throw new Error("Microphone recording is not available in this browser.");
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  let context: AudioContext | null = null;
  try {
    if (signal.aborted) throw new DOMException("Cancelled", "AbortError");
    const recorder = new MediaRecorder(stream);
    const chunks: BlobPart[] = [];
    const encoded = await new Promise<Blob>((resolve, reject) => {
      const stop = () => { if (recorder.state !== "inactive") recorder.stop(); };
      const abort = () => { stop(); reject(new DOMException("Cancelled", "AbortError")); };
      const timer = window.setTimeout(stop, 6000);
      signal.addEventListener("abort", abort, { once: true });
      recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => reject(new Error("Microphone recording failed."));
      recorder.onstop = () => {
        window.clearTimeout(timer);
        signal.removeEventListener("abort", abort);
        resolve(new Blob(chunks, { type: recorder.mimeType }));
      };
      recorder.start();
    });
    if (signal.aborted) throw new DOMException("Cancelled", "AbortError");
    context = new AudioContext();
    const decoded = await context.decodeAudioData(await encoded.arrayBuffer());
    const frames = Math.ceil(decoded.duration * 16_000);
    const offline = new OfflineAudioContext(1, frames, 16_000);
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start();
    const rendered = await offline.startRendering();
    if (signal.aborted) throw new DOMException("Cancelled", "AbortError");
    return pcm16Wav(rendered.getChannelData(0));
  } finally {
    stream.getTracks().forEach((track) => track.stop());
    if (context) await context.close();
  }
}

export function pcm16Wav(samples: Float32Array): Blob {
  const bytes = new ArrayBuffer(44 + samples.length * 2);
  const out = new DataView(bytes);
  const write = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i += 1) out.setUint8(offset + i, value.charCodeAt(i));
  };
  write(0, "RIFF"); out.setUint32(4, 36 + samples.length * 2, true); write(8, "WAVE");
  write(12, "fmt "); out.setUint32(16, 16, true); out.setUint16(20, 1, true);
  out.setUint16(22, 1, true); out.setUint32(24, 16_000, true);
  out.setUint32(28, 32_000, true); out.setUint16(32, 2, true);
  out.setUint16(34, 16, true); write(36, "data");
  out.setUint32(40, samples.length * 2, true);
  samples.forEach((value, index) => {
    const clamped = Math.max(-1, Math.min(1, value));
    out.setInt16(44 + index * 2, Math.round(clamped * (clamped < 0 ? 32768 : 32767)), true);
  });
  return new Blob([bytes], { type: "audio/wav" });
}
