// Lazy loading of alphaTab (about 1 MB): it is imported only when a TAB view mounts, so the
// initial bundle stays small. The import runs once and the module is shared afterwards.
import type * as AlphaTab from "@coderline/alphatab";

export type AlphaTabModule = typeof AlphaTab;

/** Performs the import. Injected so tests can simulate a failing import. */
export type AlphaTabImporter = () => Promise<AlphaTabModule>;

/**
 * A loader that imports once on success. A rejected import is not cached, so a later call (for
 * example the "Try again" button) starts a new import.
 */
export function createAlphaTabLoader(importer: AlphaTabImporter): () => Promise<AlphaTabModule> {
  let loading: Promise<AlphaTabModule> | null = null;
  return () => {
    loading ??= importer().catch((error: unknown) => {
      loading = null;
      throw error;
    });
    return loading;
  };
}

/** The app-wide loader. */
export const loadAlphaTab = createAlphaTabLoader(() => import("@coderline/alphatab"));
