import { expect, it } from "vitest";

import { pcm16Wav } from "@/lib/voiceEnrollmentApi";

it("encodes bounded mono 16 kHz PCM without sending browser audio formats", async () => {
  const data = await new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(pcm16Wav(new Float32Array([-1, 0, 0.5, 1])));
  });
  const view = new DataView(data);
  expect(new TextDecoder().decode(data.slice(0, 4))).toBe("RIFF");
  expect(new TextDecoder().decode(data.slice(8, 12))).toBe("WAVE");
  expect(view.getUint16(22, true)).toBe(1);
  expect(view.getUint32(24, true)).toBe(16_000);
  expect(view.getInt16(44, true)).toBe(-32768);
  expect(view.getInt16(46, true)).toBe(0);
  expect(view.getInt16(50, true)).toBe(32767);
});
