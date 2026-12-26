/** What a tap on a proactive insight card sends: the chosen option's prompt, then the outcome. */
import type { MobileApi } from "./api";

export const INSIGHT_TARGETS = "[data-insight-option],[data-insight-feedback]";

/** The request a tapped insight button makes, or null when the target is not one. */
export function insightRequest(api: MobileApi, target: HTMLElement): (() => Promise<void>) | null {
  const { insightId = "", insightOption, insightFeedback, insightCategory = "" } = target.dataset;
  if (insightOption === undefined && insightFeedback === undefined) return null;
  const category = insightCategory ? { category: insightCategory } : {};
  if (target instanceof HTMLButtonElement) target.disabled = true;
  if (insightOption !== undefined) {
    const prompt = (target.dataset.insightPrompt ?? "").trim();
    return async () => {
      if (prompt) await api.sendMessage(prompt);
      if (insightId) {
        await api.insightFeedback(insightId, {
          outcome: "acted",
          option_id: insightOption,
          option_label: target.dataset.insightLabel ?? "",
          ...category,
        });
      }
    };
  }
  const outcome =
    insightFeedback === "less_like_this" || insightFeedback === "not_useful" || insightFeedback === "snoozed"
      ? insightFeedback
      : "dismissed";
  return async () => {
    if (insightId) await api.insightFeedback(insightId, { outcome, ...category });
  };
}
