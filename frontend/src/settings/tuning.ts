import type { TuningId } from "../api/client";
import type { MessageKey } from "../i18n/t";

/** Tunings in the order the selects show them. */
export const TUNINGS: readonly TuningId[] = ["standard", "eb", "dropd"];

const TUNING_LABEL: Record<TuningId, MessageKey> = {
  standard: "tuning.standard",
  eb: "tuning.eb",
  dropd: "tuning.dropd",
};

/** True when the value is one of the tunings the server accepts. */
export function isTuningId(value: string): value is TuningId {
  return (TUNINGS as readonly string[]).includes(value);
}

/** The tuning to preselect: the saved default when it is known, otherwise standard. */
export function tuningOrDefault(value: string): TuningId {
  return isTuningId(value) ? value : "standard";
}

/** Message key of the label for a tuning. */
export function tuningLabelKey(tuning: TuningId): MessageKey {
  return TUNING_LABEL[tuning];
}
