import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/i18n";
import {
  beginEnrollment, cancelEnrollment, confirmEnrollment, recordEnrollmentSample,
  revokeProfile, sendSample, voiceStatus, type EnrollmentStart, type VoiceStatus,
} from "@/lib/voiceEnrollmentApi";
import { settingsInputCls } from "@/views/settings/SettingsBlock";
import { SettingsRow } from "@/views/settings/SettingsLayout";

const key = (part: string) => `settings_view.voice_profiles.${part}`;

export function VoiceProfilesGroup() {
  const t = useT();
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [name, setName] = useState("");
  const [owner, setOwner] = useState(false);
  const [consent, setConsent] = useState(false);
  const [draft, setDraft] = useState<EnrollmentStart | null>(null);
  const draftRef = useRef<string | null>(null);
  const capture = useRef<AbortController | null>(null);
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState<"start" | "record" | "confirm" | "cancel" | "revoke" | null>(null);
  const [issue, setIssue] = useState("");
  const [message, setMessage] = useState("");

  async function refresh() {
    try {
      const next = await voiceStatus();
      if (!next || !Array.isArray(next.profiles)) {
        setStatus(null);
        setMessage(t(key("load_failed")));
        return;
      }
      setStatus(next);
      setMessage("");
    } catch {
      setStatus(null);
      setMessage(t(key("load_failed")));
    }
  }

  useEffect(() => {
    void refresh();
    return () => {
      capture.current?.abort();
      if (draftRef.current) {
        void cancelEnrollment(draftRef.current).catch(() => {
          console.warn("Voice enrollment could not be cancelled after leaving settings.");
        });
      }
    };
  }, []);

  async function start() {
    setBusy("start"); setMessage(""); setIssue("");
    try {
      const next = await beginEnrollment(name.trim(), owner, consent);
      draftRef.current = next.session_id;
      setDraft(next);
      setStep(0);
    } catch {
      setMessage(t(key("start_failed")));
    } finally {
      setBusy(null);
    }
  }

  async function record() {
    if (!draft || step >= draft.prompts.length) return;
    const controller = new AbortController();
    capture.current = controller;
    setBusy("record"); setIssue(""); setMessage("");
    try {
      const audio = await recordEnrollmentSample(controller.signal);
      const result = await sendSample(draft.session_id, draft.prompts[step], audio);
      if (draftRef.current !== draft.session_id) return;
      if (result.accepted) setStep((current) => current + 1);
      else setIssue(result.issue ?? "unavailable");
    } catch {
      if (!controller.signal.aborted) setMessage(t(key("record_failed")));
    } finally {
      capture.current = null;
      setBusy(null);
    }
  }

  async function cancel() {
    const id = draftRef.current;
    if (!id) return;
    capture.current?.abort();
    setBusy("cancel");
    try {
      await cancelEnrollment(id);
      draftRef.current = null;
      setDraft(null);
      setIssue("");
    } catch {
      setMessage(t(key("cancel_failed")));
    } finally {
      setBusy(null);
    }
  }

  async function confirm() {
    if (!draft || step < 3) return;
    setBusy("confirm"); setMessage("");
    try {
      const saved = await confirmEnrollment(draft.session_id);
      draftRef.current = null;
      setDraft(null);
      setName(""); setConsent(false);
      await refresh();
      setMessage(t(key(saved.too_close.length ? "too_close" : "saved")));
    } catch {
      setMessage(t(key("confirm_failed")));
    } finally {
      setBusy(null);
    }
  }

  async function revoke(id: string) {
    setBusy("revoke"); setMessage("");
    try {
      await revokeProfile(id);
      await refresh();
      setMessage(t(key("revoked")));
    } catch {
      setMessage(t(key("revoke_failed")));
    } finally {
      setBusy(null);
    }
  }

  return (
    <SettingsRow id="settings-voice-profiles" testId="voice-profiles"
      title={t(key("title"))} description={t(key("description"))}>
      {!status && !message && <p role="status">{t(key("loading"))}</p>}
      {status && !status.enabled && <p role="status">{t(key("not_ready"))}</p>}
      {status && !status.validated && <p>{t(key("personal_notice"))}</p>}
      {status && status.enabled && !status.turns_connected && <p role="status">{t(key("not_connected"))}</p>}
      {message && <p role="status">{message}</p>}
      {status && <div className="space-y-2" data-testid="voice-profile-list">
        {(status.profiles ?? []).map((profile) => (
          <div key={profile.id} className="flex items-center justify-between gap-3">
            <span>{profile.name}</span>
            <Button variant="outline" disabled={busy !== null}
              onClick={() => void revoke(profile.id)}>{t(key("revoke"))}</Button>
          </div>
        ))}
      </div>}
      {status && !draft && <div className="space-y-3">
        <label className="block" htmlFor="voice-profile-name">{t(key("name"))}</label>
        <input id="voice-profile-name" className={settingsInputCls} value={name}
          maxLength={80} onChange={(event) => setName(event.target.value)} />
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={owner} onChange={(event) => setOwner(event.target.checked)} />
          {t(key("owner"))}
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
          {t(key("consent"))}
        </label>
        <Button disabled={!status.enabled || !name.trim() || !consent || busy !== null}
          onClick={() => void start()}>{t(key("start"))}</Button>
      </div>}
      {draft && <div className="space-y-3" data-testid="voice-enrollment-progress">
        <p aria-live="polite">{t(key("progress")).replace("{count}", String(step))}</p>
        {step < draft.prompts.length && <p>{t(key(`prompt_${draft.prompts[step]}`))}</p>}
        {issue && <p role="alert">{t(key(`issue_${issue}`))}</p>}
        <div className="flex gap-2">
          {step < draft.prompts.length && <Button disabled={busy !== null}
            onClick={() => void record()}>{t(key(busy === "record" ? "recording" : "record"))}</Button>}
          <Button disabled={step < 3 || busy !== null} onClick={() => void confirm()}>
            {t(key("confirm"))}
          </Button>
          <Button variant="outline" disabled={busy === "confirm" || busy === "cancel"}
            onClick={() => void cancel()}>{t(key("cancel"))}</Button>
        </div>
      </div>}
    </SettingsRow>
  );
}
