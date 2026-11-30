import { AnimatePresence, motion } from "motion/react";
import { Check, CloudOff, History, TriangleAlert } from "lucide-react";
import type { ApiError, ResumeContent, Target } from "@/lib/api";
import { diffContent, fieldId } from "@/lib/content";
import type { SaveState } from "@/lib/document";
import { Button, Dialog, Spinner } from "./ui";

/** Save status, announced politely to screen readers. */
export function SaveStatus({ state, error }: { state: SaveState; error: ApiError | null }) {
  const view = {
    saved: { icon: <Check className="size-3.5" />, text: "Saved", cls: "text-ink-3" },
    saving: { icon: <Spinner className="size-3.5" />, text: "Saving…", cls: "text-ink-3" },
    retrying: { icon: <CloudOff className="size-3.5" />, text: "Not saved yet · retrying", cls: "text-partial" },
    invalid: { icon: <TriangleAlert className="size-3.5" />, text: `Not saved: ${(error && Object.values(error.fields)[0]) ?? error?.message ?? "check your changes"}`, cls: "text-danger" },
    conflict: { icon: <TriangleAlert className="size-3.5" />, text: "Changed elsewhere", cls: "text-danger" },
  }[state];
  return (
    <span role="status" aria-live="polite" className={`inline-flex min-w-0 items-center gap-1.5 text-[13px] ${view.cls}`}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.span key={state} initial={{ opacity: 0, y: 3 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -3 }} transition={{ duration: 0.15 }} className="inline-flex min-w-0 items-center gap-1.5">
          {view.icon}
          <span className="truncate">{view.text}</span>
        </motion.span>
      </AnimatePresence>
    </span>
  );
}

const SHOWN_DIFFERENCES = 8;

export function ConflictDialog({
  open,
  onChoose,
  what = "resume",
  mine,
  theirs,
}: {
  open: boolean;
  onChoose: (c: "theirs" | "mine") => void;
  what?: string;
  /** This screen's content and the other copy's, so the person sees what each choice throws away. */
  mine?: ResumeContent;
  theirs?: ResumeContent;
}) {
  const changes = open && mine && theirs ? diffContent(theirs, mine) : null;
  return (
    <Dialog
      open={open}
      required
      onClose={() => undefined}
      title="Changed in another tab"
      description={`This ${what} was saved somewhere else since you opened it. Choose which copy to keep.`}
      footer={
        <>
          <Button onClick={() => onChoose("theirs")}>Load the newer copy</Button>
          <Button variant="primary" onClick={() => onChoose("mine")}>
            Keep mine
          </Button>
        </>
      }
    >
      <p className="text-[14px] text-ink-2">&ldquo;Keep mine&rdquo; saves what is on this screen over the other copy. &ldquo;Load the newer copy&rdquo; replaces what is on this screen.</p>
      {changes && changes.length === 0 && <p className="mt-3 text-[14px] text-ink-2">The text is the same in both copies, so either choice keeps your words.</p>}
      {changes && changes.length > 0 && (
        <div className="mt-4">
          <h3 className="text-[13px] font-semibold">Where the two copies differ</h3>
          <ul className="mt-2 grid max-h-64 gap-2 overflow-y-auto">
            {changes.slice(0, SHOWN_DIFFERENCES).map((c) => (
              <li key={c.id} className="rounded-xl bg-desk px-3 py-2 text-[13px]">
                <div className="font-medium">{c.where}</div>
                <div className="line-clamp-2 text-ink-2">
                  <span className="text-ink-3">Other copy: </span>
                  {c.kind === "added" ? <span className="text-ink-3">not there</span> : c.before || <span className="text-ink-3">empty</span>}
                </div>
                <div className="line-clamp-2">
                  <span className="text-ink-3">This screen: </span>
                  {c.kind === "removed" ? <span className="text-ink-3">not there</span> : c.after || <span className="text-ink-3">empty</span>}
                </div>
              </li>
            ))}
          </ul>
          {changes.length > SHOWN_DIFFERENCES && <p className="mt-2 text-[13px] text-ink-3">And {changes.length - SHOWN_DIFFERENCES} more.</p>}
        </div>
      )}
    </Dialog>
  );
}

export function DraftBanner({ show, onRestore, onDiscard }: { show: boolean; onRestore: () => void; onDiscard: () => void }) {
  return (
    <AnimatePresence>
      {show && (
        <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
          <div className="mb-5 flex flex-wrap items-center gap-3 rounded-2xl bg-pencil-soft px-4 py-3 text-[14px] text-[#1a3bb8]">
            <History className="size-4 shrink-0" />
            <span className="flex-1">Some changes from last time weren&rsquo;t saved. They&rsquo;re still on this device.</span>
            <Button size="sm" variant="pencil" onClick={onRestore}>
              Restore them
            </Button>
            <Button size="sm" variant="ghost" onClick={onDiscard}>
              Discard
            </Button>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** Scrolls to the field a target points at and focuses it, falling back to its entry or section. */
export function focusTarget(t: Target, flagId?: string) {
  const candidates = [
    fieldId(t),
    fieldId({ ...t, field: null }),
    fieldId({ section_id: t.section_id, entry_id: t.entry_id }),
    fieldId({ section_id: t.section_id }),
  ];
  const el = candidates.map((id) => document.getElementById(id)).find(Boolean) ?? (flagId ? document.querySelector(`[data-flag="${flagId}"]`) : null);
  if (!el) return false;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  const input = el.matches("input,textarea,select") ? el : el.querySelector("input,textarea");
  setTimeout(() => (input as HTMLElement | null)?.focus({ preventScroll: true }), 350);
  return true;
}

/** Encodes a target for links such as /resumes/[id]?focus=..., used by evidence and gap links. */
export function focusParam(t: Partial<Target>) {
  return [t.section_id ?? "", t.entry_id ?? "", t.bullet_id ?? "", t.group_id ?? "", t.field ?? ""].join(".");
}

export function parseFocus(value: string | null): Target | null {
  if (!value) return null;
  const [section_id, entry_id, bullet_id, group_id, field] = value.split(".").map((v) => v || null);
  return { section_id, entry_id, bullet_id, group_id, field };
}
