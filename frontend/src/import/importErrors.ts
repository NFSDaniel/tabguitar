import type { MessageKey } from "../i18n/t";

/**
 * Message key for an import error code from the server (plan §4.5), or for the codes the client adds:
 * `busy` (another import runs), `connection_lost` (the progress stream broke). Unknown codes get the generic text.
 */
export function importErrorKey(code: string | null): MessageKey {
  switch (code) {
    case "input_not_found":
      return "import.error.input_not_found";
    case "unsupported_format":
      return "import.error.unsupported_format";
    case "too_long":
      return "import.error.too_long";
    case "decode_failed":
      return "import.error.decode_failed";
    case "model_missing":
      return "import.error.model_missing";
    case "out_of_memory":
      return "import.error.out_of_memory";
    case "internal":
      return "import.error.internal";
    case "busy":
      return "import.error.busy";
    case "connection_lost":
      return "import.error.connection";
    default:
      return "import.error.generic";
  }
}
