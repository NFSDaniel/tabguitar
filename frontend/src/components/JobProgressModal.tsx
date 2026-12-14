import { t } from "../i18n/t";
import { useJobProgress, type EventStreamFactory } from "../import/useJobProgress";
import { ImportProgress } from "./ImportModal";
import { Modal } from "./Modal";
import type { ApiClient } from "../api/client";

export interface JobProgressModalProps {
  client: ApiClient;
  jobId: string;
  /** Called when the job finishes (done, error, or cancelled). */
  onFinish: () => void;
  onClose: () => void;
  /** Progress stream factory; defaults to EventSource. */
  createStream?: EventStreamFactory;
}

export function JobProgressModal({ client, jobId, onFinish, onClose, createStream }: JobProgressModalProps) {
  const { state, cancel, close } = useJobProgress({ client, jobId, createStream, onFinish });

  return (
    <Modal title={t("import.progressTitle")} onClose={() => { close(); onClose(); }} escapeCloses={state.status === "error" || state.status === "cancelled" || state.status === "done"}>
      <ImportProgress state={state} onCancel={cancel} onClose={() => { close(); onClose(); }} />
    </Modal>
  );
}