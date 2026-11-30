import { produce, type Draft } from "immer";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ApiError } from "./api";

export type SaveState = "saved" | "saving" | "retrying" | "invalid" | "conflict";

type Snapshot<D> = { doc: D; rev: number };

type Options<D> = {
  /** Where the local draft lives, such as "resume:<id>". */
  storageKey: string;
  initial: D;
  rev: number;
  save: (doc: D, rev: number) => Promise<number>;
  /** Turns `details.current` of a 409 stale_rev into a document and rev. */
  fromConflict: (current: unknown) => Snapshot<D>;
  onSaved?: (rev: number) => void;
};

const KEY = (k: string) => `rc-draft:${k}`;

function readDraft<D>(key: string): Snapshot<D> | null {
  try {
    return JSON.parse(localStorage.getItem(KEY(key)) ?? "null");
  } catch {
    return null;
  }
}

function writeDraft<D>(key: string, value: Snapshot<D>) {
  try {
    localStorage.setItem(KEY(key), JSON.stringify(value));
  } catch {}
}

function clearDraft(key: string) {
  try {
    localStorage.removeItem(KEY(key));
  } catch {}
}

// Set on sign-out and account deletion, so leaving the page neither prompts nor writes a draft back.
let discarding = false;

/** Drafts hold personal details, so they go on sign-out and on account deletion. */
export function clearAllDrafts() {
  discarding = true;
  try {
    for (const k of Object.keys(localStorage)) if (k.startsWith("rc-")) localStorage.removeItem(k);
  } catch {}
}

/**
 * The editing engine behind the editor and the check screen.
 * Saves about a second after the last change, one save at a time; changes made during a save
 * go out in one more save with the new rev, so two quick saves never conflict with each other.
 */
export function useDocument<D>(options: Options<D>) {
  const { storageKey } = options;
  const opts = useRef(options);
  useLayoutEffect(() => {
    opts.current = options;
  });

  const [doc, setDoc] = useState(options.initial);
  const [state, setState] = useState<SaveState>("saved");
  const [error, setError] = useState<ApiError | null>(null);
  const [conflict, setConflict] = useState<Snapshot<D> | null>(null);
  const [draft, setDraft] = useState<Snapshot<D> | null>(() => {
    const found = readDraft<D>(storageKey);
    return found && JSON.stringify(found.doc) !== JSON.stringify(options.initial) ? found : null;
  });

  const s = useRef({
    doc: options.initial,
    rev: options.rev,
    dirty: false,
    paused: false,
    blocked: false,
    attempt: 0,
    timer: undefined as ReturnType<typeof setTimeout> | undefined,
    saving: null as Promise<void> | null,
    lastError: null as ApiError | null,
  });

  // flush schedules itself again (queued edits, retries); it reaches itself through this ref.
  const self = useRef<() => Promise<void>>(() => Promise.resolve());
  const flush = useCallback((): Promise<void> => {
    const st = s.current;
    if (st.saving) return st.saving;
    clearTimeout(st.timer);
    if (!st.dirty || st.paused || st.blocked) return Promise.resolve();
    st.dirty = false;
    const sent = st.doc;
    writeDraft(storageKey, { doc: sent, rev: st.rev });
    setState("saving");
    st.saving = opts.current
      .save(sent, st.rev)
      .then(
        (rev) => {
          st.rev = rev;
          st.attempt = 0;
          st.lastError = null;
          setError(null);
          opts.current.onSaved?.(rev);
          if (st.dirty) st.timer = setTimeout(() => void self.current(), 0);
          else {
            clearDraft(storageKey);
            setState("saved");
          }
        },
        (e: unknown) => {
          st.dirty = true;
          const err = e instanceof ApiError ? e : new ApiError(0, "network", "Not saved yet.");
          st.lastError = err;
          if (err.code === "stale_rev") {
            st.paused = true;
            setConflict(opts.current.fromConflict(err.details.current));
            setState("conflict");
          } else if (err.code === "validation_error" || err.code === "bad_request") {
            // Retrying the same content cannot help; the next edit tries again.
            st.blocked = true;
            setError(err);
            setState("invalid");
          } else {
            setError(err);
            setState("retrying");
            st.timer = setTimeout(() => void self.current(), Math.min(30_000, 2_000 * 2 ** st.attempt++));
          }
        },
      )
      .finally(() => {
        st.saving = null;
      });
    return st.saving;
  }, [storageKey]);
  useLayoutEffect(() => {
    self.current = flush;
  }, [flush]);

  const replace = useCallback(
    (next: D) => {
      const st = s.current;
      if (next === st.doc) return;
      st.doc = next;
      st.dirty = true;
      st.blocked = false;
      setDoc(next);
      if (!st.paused) {
        clearTimeout(st.timer);
        st.timer = setTimeout(() => void flush(), 1_000);
        // Not "saved" while the save waits: the status would be wrong, and a download started now
        // would skip saving a version first and miss what was just typed.
        setState("saving");
      }
    },
    [flush],
  );

  const edit = useCallback(
    (recipe: (draft: Draft<D>) => void) => replace(produce(s.current.doc, recipe)),
    [replace],
  );

  /** Resolves once everything typed is saved; throws if it cannot be. */
  const settle = useCallback(async () => {
    const st = s.current;
    while (st.saving || st.dirty) {
      if (st.paused) throw new ApiError(409, "stale_rev", "This changed in another tab. Choose which copy to keep first.");
      if (st.saving) {
        await st.saving;
        continue;
      }
      st.blocked = false;
      await flush();
      if (st.dirty && !st.saving) throw st.lastError ?? new ApiError(0, "network", "Not saved yet. Try again.");
    }
    return st.rev;
  }, [flush]);

  const resolveConflict = useCallback(
    (choice: "theirs" | "mine") => {
      const st = s.current;
      if (!conflict) return;
      st.paused = false;
      st.rev = conflict.rev;
      setConflict(null);
      if (choice === "theirs") {
        st.doc = conflict.doc;
        st.dirty = false;
        setDoc(conflict.doc);
        clearDraft(storageKey);
        setState("saved");
        opts.current.onSaved?.(conflict.rev);
      } else {
        st.dirty = true;
        void flush();
      }
    },
    [conflict, flush, storageKey],
  );

  const restoreDraft = useCallback(() => {
    if (draft) {
      // Save against the rev the draft was made from: if the server has moved on since,
      // the save comes back stale_rev and the person chooses, instead of overwriting newer work.
      if (draft.rev < s.current.rev) s.current.rev = draft.rev;
      replace(draft.doc);
    }
    setDraft(null);
  }, [draft, replace]);

  const dismissDraft = useCallback(() => {
    clearDraft(storageKey);
    setDraft(null);
  }, [storageKey]);

  useEffect(() => {
    const st = s.current;
    const warn = (e: BeforeUnloadEvent) => {
      if (discarding) return;
      if (st.dirty || st.saving) {
        writeDraft(storageKey, { doc: st.doc, rev: st.rev });
        e.preventDefault();
      }
    };
    addEventListener("beforeunload", warn);
    return () => {
      removeEventListener("beforeunload", warn);
      // Leaving the page inside the app: send what is pending instead of waiting a second.
      if (st.dirty && !st.paused) void flush();
    };
  }, [flush, storageKey]);

  return { doc, edit, replace, state, error, conflict, resolveConflict, settle, draft: draft?.doc ?? null, restoreDraft, dismissDraft, rev: () => s.current.rev };
}
