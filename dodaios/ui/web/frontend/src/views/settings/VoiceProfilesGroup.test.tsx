import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  voiceStatus: vi.fn(), beginEnrollment: vi.fn(), sendSample: vi.fn(),
  confirmEnrollment: vi.fn(), cancelEnrollment: vi.fn(), revokeProfile: vi.fn(),
  recordEnrollmentSample: vi.fn(),
}));

vi.mock("@/i18n", () => ({ useT: () => (key: string) => key }));
vi.mock("@/lib/voiceEnrollmentApi", () => api);

import { VoiceProfilesGroup } from "@/views/settings/VoiceProfilesGroup";

const button = (name: string) => screen.getByRole("button", { name: `settings_view.voice_profiles.${name}` });

beforeEach(() => {
  vi.clearAllMocks();
  api.voiceStatus.mockResolvedValue({ enabled: true, validated: false, turns_connected: false, profiles: [] });
  api.beginEnrollment.mockResolvedValue({
    session_id: "draft", prompts: ["day", "place", "plan"], expires_in_seconds: 600,
  });
  api.recordEnrollmentSample.mockResolvedValue(new Blob(["wav"], { type: "audio/wav" }));
  api.sendSample.mockResolvedValue({ accepted: true, issue: null, recordings: 1, ready: false });
  api.confirmEnrollment.mockResolvedValue({ id: "saved", too_close: [] });
  api.cancelEnrollment.mockResolvedValue({ cancelled: true });
  api.revokeProfile.mockResolvedValue({ revoked: true });
});

afterEach(() => cleanup());

describe("VoiceProfilesGroup", () => {
  it("shows the calibration gate and cannot start while recognition is off", async () => {
    api.voiceStatus.mockResolvedValue({ enabled: false, validated: false, turns_connected: false, profiles: [] });
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(screen.getByText("settings_view.voice_profiles.not_ready")).toBeTruthy());
    expect((button("start") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("settings_view.voice_profiles.personal_notice")).toBeTruthy();
  });

  it("requires consent, accepts three recordings, then confirms the profile", async () => {
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(button("start")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("settings_view.voice_profiles.name"), {
      target: { value: "Ana" },
    });
    expect((button("start") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("settings_view.voice_profiles.consent"));
    fireEvent.click(button("start"));
    await waitFor(() => expect(button("record")).toBeTruthy());
    expect(api.beginEnrollment).toHaveBeenCalledWith("Ana", false, true);
    expect((button("confirm") as HTMLButtonElement).disabled).toBe(true);
    for (const prompt of ["day", "place", "plan"]) {
      expect(screen.getByText(`settings_view.voice_profiles.prompt_${prompt}`)).toBeTruthy();
      fireEvent.click(button("record"));
      await waitFor(() => expect(api.sendSample).toHaveBeenCalledTimes(
        ["day", "place", "plan"].indexOf(prompt) + 1,
      ));
      await waitFor(() => expect(screen.queryByText(`settings_view.voice_profiles.prompt_${prompt}`)).toBeNull());
    }
    fireEvent.click(button("confirm"));
    await waitFor(() => expect(api.confirmEnrollment).toHaveBeenCalledWith("draft"));
    expect(api.sendSample.mock.calls.map((call) => call[1])).toEqual(["day", "place", "plan"]);
  });

  it("shows a quality problem and cancels without confirming", async () => {
    api.sendSample.mockResolvedValue({ accepted: false, issue: "too_quiet", recordings: 0, ready: false });
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(button("start")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("settings_view.voice_profiles.name"), {
      target: { value: "Owner" },
    });
    fireEvent.click(screen.getByLabelText("settings_view.voice_profiles.owner"));
    fireEvent.click(screen.getByLabelText("settings_view.voice_profiles.consent"));
    fireEvent.click(button("start"));
    await waitFor(() => expect(button("record")).toBeTruthy());
    fireEvent.click(button("record"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe(
      "settings_view.voice_profiles.issue_too_quiet",
    ));
    expect(screen.getByText("settings_view.voice_profiles.prompt_day")).toBeTruthy();
    fireEvent.click(button("cancel"));
    await waitFor(() => expect(api.cancelEnrollment).toHaveBeenCalledWith("draft"));
    expect(api.confirmEnrollment).not.toHaveBeenCalled();
  });

  it("revokes an existing profile while leaving the screen available", async () => {
    api.voiceStatus.mockResolvedValue({
      enabled: true, validated: false, turns_connected: false,
      profiles: [{ id: "profile", subject_ref: "subj_a", name: "Ana", created_ms: 1 }],
    });
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(screen.getByText("Ana")).toBeTruthy());
    fireEvent.click(button("revoke"));
    await waitFor(() => expect(api.revokeProfile).toHaveBeenCalledWith("profile"));
  });

  it("shows the disconnected notice when turn integration is unavailable", async () => {
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(screen.getByText("settings_view.voice_profiles.not_connected")).toBeTruthy());
  });

  it("hides the disconnected notice when turn integration is active", async () => {
    api.voiceStatus.mockResolvedValue({ enabled: true, validated: false, turns_connected: true, profiles: [] });
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(screen.getByText("settings_view.voice_profiles.personal_notice")).toBeTruthy());
    expect(screen.queryByText("settings_view.voice_profiles.not_connected")).toBeNull();
  });

  it("handles a malformed status payload without crashing", async () => {
    api.voiceStatus.mockResolvedValue({} as never);
    render(<VoiceProfilesGroup />);
    await waitFor(() => expect(screen.getByText("settings_view.voice_profiles.load_failed")).toBeTruthy());
  });
});
