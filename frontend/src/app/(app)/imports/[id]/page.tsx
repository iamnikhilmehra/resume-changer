"use client";

import { useParams, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CircleCheck, FileWarning, Highlighter, Info, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Import, type Resume, type ResumeContent, type RenderMode } from "@/lib/api";
import { forSave, isGeneralNote, sortFlags } from "@/lib/content";
import { useDocument } from "@/lib/document";
import { IMPORT_STEPS, useAction } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { ConflictDialog, DraftBanner, focusTarget, SaveStatus } from "@/components/editing";
import { PdfSheet } from "@/components/pdf-view";
import { ResumeForm, type EditContent } from "@/components/resume-form";
import { TemplatePicker } from "@/components/templates";
import { Button, cx, Dialog, ErrorNote, Field, LinkButton, Notice, NotFound, Segmented, Skeleton, TaskWait } from "@/components/ui";
import { useTemplates } from "@/lib/hooks";

export default function ImportPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const client = useQueryClient();
  const q = useQuery({
    queryKey: ["import", id],
    queryFn: () => api<{ import: Import }>(`/imports/${id}`).then((r) => r.import),
    refetchOnWindowFocus: false,
  });
  const imp = q.data;

  useEffect(() => {
    if (imp?.status === "confirmed" && imp.resume_id) router.replace(`/resumes/${imp.resume_id}`);
  }, [imp, router]);

  if (q.error instanceof ApiError && q.error.code === "not_found") return <NotFound what="upload" />;
  if (q.error)
    return (
      <>
        <title>Check what we read · Resume Changer</title>
        <ErrorNote error={q.error} />
      </>
    );
  if (!imp)
    return (
      <div className="grid gap-6 lg:grid-cols-2">
        <title>Check what we read · Resume Changer</title>
        <Skeleton className="aspect-[1/1.294]" />
        <Skeleton className="h-96" />
      </div>
    );

  if (imp.status === "processing")
    return (
      <div className="pt-6 sm:pt-12">
        <title>Reading your resume · Resume Changer</title>
        <TaskWait
          taskId={imp.task_id}
          steps={IMPORT_STEPS}
          title={imp.source.kind === "summary" ? "Writing up your summary" : `Reading ${imp.source.filename ?? "your file"}`}
          onDone={() => setTimeout(() => void client.invalidateQueries({ queryKey: ["import", id] }), 400)}
        />
      </div>
    );

  if (imp.status === "failed") return <Failed imp={imp} />;
  if (imp.status === "confirmed" || !imp.content) return null;
  return <Review key={imp.id} imp={imp} content={imp.content} />;
}

function Failed({ imp }: { imp: Import }) {
  const router = useRouter();
  const remove = useAction(async () => {
    await api(`/imports/${imp.id}`, { method: "DELETE" });
    router.replace("/new");
  });
  return (
    <div className="mx-auto max-w-md pt-12 text-center">
      <title>Couldn&rsquo;t read the file · Resume Changer</title>
      <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-danger-soft text-danger">
        <FileWarning className="size-6" />
      </span>
      <h1 className="display mt-6 text-[34px]">We couldn&rsquo;t read {imp.source.filename ?? "that"}</h1>
      <p className="mt-2 text-ink-2">{imp.error?.message ?? "Something went wrong while reading it."}</p>
      {imp.error?.code === "file_unreadable" && <p className="mt-2 text-[14px] text-ink-3">If it&rsquo;s password-protected, save a copy without the password. Exporting it as PDF often helps too.</p>}
      <div className="mt-7 flex justify-center gap-2">
        <LinkButton href="/new" variant="primary">
          Try another file
        </LinkButton>
        <Button onClick={() => void remove.run()} loading={remove.busy}>
          <Trash2 className="size-4" /> Discard
        </Button>
      </div>
    </div>
  );
}

/** Which flags the person has looked at. The backend does not record it, so it lives here. */
function useCheckedFlags(importId: string) {
  const key = `rc-flags:${importId}`;
  const [checked, setChecked] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem(key) ?? "[]"));
    } catch {
      return new Set();
    }
  });
  const mark = useCallback(
    (flagId: string) =>
      setChecked((prev) => {
        const next = new Set(prev).add(flagId);
        try {
          localStorage.setItem(key, JSON.stringify([...next]));
        } catch {}
        return next;
      }),
    [key],
  );
  return [checked, mark] as const;
}

function Review({ imp, content }: { imp: Import; content: ResumeContent }) {
  const doc = useDocument<{ content: ResumeContent }>({
    storageKey: `import:${imp.id}`,
    initial: { content },
    rev: imp.rev,
    save: async (d, rev) => (await api<{ rev: number }>(`/imports/${imp.id}/content`, { method: "PUT", body: { content: forSave(d.content), rev } })).rev,
    fromConflict: (current) => {
      const c = current as Import;
      return { doc: { content: c.content! }, rev: c.rev };
    },
  });
  const { edit: editDoc } = doc;
  const edit = useCallback<EditContent>((recipe) => editDoc((d) => recipe(d.content)), [editDoc]);
  const [checked, markChecked] = useCheckedFlags(imp.id);
  const [tab, setTab] = useState<"original" | "fields">("fields");
  const [confirming, setConfirming] = useState(false);
  const [current, setCurrent] = useState<string | null>(null);

  const sorted = useMemo(() => sortFlags(doc.doc.content, imp.flags), [doc.doc.content, imp.flags]);
  const general = sorted.filter((f) => isGeneralNote(f.target));
  const fieldFlags = sorted.filter((f) => !isGeneralNote(f.target));
  const open = fieldFlags.filter((f) => !checked.has(f.id));
  const hasOriginal = !!imp.original_preview_url;

  function next() {
    if (!open.length) return;
    const at = fieldFlags.findIndex((f) => f.id === current);
    const flag = fieldFlags.slice(at + 1).find((f) => !checked.has(f.id)) ?? open[0];
    setCurrent(flag.id);
    setTab("fields");
    setTimeout(() => focusTarget(flag.target, flag.id), 30);
  }

  const name = imp.source.filename ?? "Your summary";
  return (
    <div>
      <title>Check what we read · Resume Changer</title>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="truncate text-[13px] text-ink-2">{name}</p>
          <h1 className="display text-[38px] sm:text-[44px]">Check what we read</h1>
        </div>
        <div className="flex items-center gap-4">
          <SaveStatus state={doc.state} error={doc.error} />
          <Button variant="primary" onClick={() => setConfirming(true)}>
            Looks good, continue <ArrowRight className="size-4" />
          </Button>
        </div>
      </div>

      <div className="mt-6 grid gap-3">
        <DraftBanner show={!!doc.draft} onRestore={doc.restoreDraft} onDiscard={doc.dismissDraft} />
        {imp.source.kind === "pdf" && (
          <Notice tone="pencil" icon={<Info />}>
            A PDF can&rsquo;t be edited directly, so your resume will use one of our templates. Your words stay as you check them here.
          </Notice>
        )}
        {general.map((f) => (
          <Notice key={f.id} tone="marker" icon={<Highlighter />}>
            {f.message}
          </Notice>
        ))}
      </div>

      {hasOriginal && (
        <div className="mt-6 lg:hidden">
          <Segmented
            id="import-tab"
            value={tab}
            onChange={setTab}
            className="w-full"
            options={[
              { value: "original", label: "Your file" },
              { value: "fields", label: "What we read" },
            ]}
          />
        </div>
      )}

      <div className={cx("mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-8", hasOriginal && "lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]")}>
        {hasOriginal && (
          <div className={cx("lg:sticky lg:top-20 lg:block", tab === "original" ? "block" : "hidden")}>
            <p className="mb-3 text-[13px] font-medium text-ink-2">Your file</p>
            <div className="max-h-[calc(100dvh-8rem)] overflow-y-auto rounded-md pb-4 pr-1">
              <PdfSheet url={imp.original_preview_url} label={`Original of ${name}`} />
            </div>
          </div>
        )}
        <div className={cx("min-w-0 lg:block", hasOriginal && tab !== "fields" ? "hidden" : "block", !hasOriginal && "mx-auto w-full max-w-3xl")}>
          {hasOriginal && <p className="mb-3 text-[13px] font-medium text-ink-2">What we read</p>}
          <ResumeForm content={doc.doc.content} edit={edit} flags={fieldFlags} checked={checked} onChecked={markChecked} />
        </div>
      </div>

      <FlagPill total={fieldFlags.length} open={open.length} onNext={next} />
      <ConfirmDialog open={confirming} onClose={() => setConfirming(false)} imp={imp} openFlags={open.length} settle={doc.settle} />
      <ConflictDialog open={!!doc.conflict} onChoose={doc.resolveConflict} what="upload" mine={doc.doc.content} theirs={doc.conflict?.doc.content} />
    </div>
  );
}

function FlagPill({ total, open, onNext }: { total: number; open: number; onNext: () => void }) {
  if (!total) return null;
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-6 z-30 flex justify-center px-4">
      <motion.div layout initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} className="pointer-events-auto flex items-center gap-1 rounded-full bg-ink p-1.5 pl-5 text-white shadow-float">
        <AnimatePresence mode="popLayout" initial={false}>
          {open ? (
            <motion.span key="open" layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex items-center gap-2 pr-3 text-[14px]">
              <span className="size-2 rounded-full bg-marker" />
              <span className="tabular-nums">{open}</span> {open === 1 ? "thing" : "things"} to check
            </motion.span>
          ) : (
            <motion.span key="done" layout initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} className="flex items-center gap-2 pr-4 text-[14px]">
              <CircleCheck className="size-4 text-[#7ee2b8]" /> Everything checked
            </motion.span>
          )}
        </AnimatePresence>
        {open > 0 && (
          <motion.button layout type="button" onClick={onNext} className="rounded-full bg-white px-4 py-2 text-[13px] font-semibold text-ink transition-transform active:scale-95">
            Next thing to check
          </motion.button>
        )}
      </motion.div>
    </div>
  );
}

function ConfirmDialog({ open, onClose, imp, openFlags, settle }: { open: boolean; onClose: () => void; imp: Import; openFlags: number; settle: () => Promise<number> }) {
  const router = useRouter();
  const { data: templates } = useTemplates();
  const defaultTitle = (imp.source.filename?.replace(/\.[^.]+$/, "") || imp.content?.basics.full_name || "My resume").slice(0, limits.resumeTitle.max);
  const [title, setTitle] = useState(defaultTitle);
  const [mode, setMode] = useState<RenderMode>(imp.keep_look.available ? "original_file" : "template");
  const [template, setTemplate] = useState<string | null>(null);
  const chosen = template ?? templates?.[0]?.id ?? null;
  const confirm = useAction(async () => {
    await settle();
    try {
      const r = await api<{ resume: Resume }>(`/imports/${imp.id}/confirm`, {
        method: "POST",
        body: { title: title.trim(), render_mode: mode, template_id: mode === "original_file" ? null : chosen },
      });
      router.replace(`/resumes/${r.resume.id}`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "keep_look_unavailable") setMode("template");
      throw e;
    }
  });

  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title="Save your resume"
      footer={
        <>
          <Button onClick={onClose}>Keep checking</Button>
          <Button variant="primary" loading={confirm.busy} disabled={!title.trim() || (mode === "template" && !chosen)} onClick={() => void confirm.run()}>
            {openFlags ? "Save anyway" : "Save resume"}
          </Button>
        </>
      }
    >
      {openFlags > 0 && (
        <Notice tone="marker" icon={<Highlighter />} className="mb-5">
          {openFlags} {openFlags === 1 ? "thing still needs" : "things still need"} a look. You can save now and fix {openFlags === 1 ? "it" : "them"} in the editor.
        </Notice>
      )}
      <Field label="Name it" htmlFor="confirm-title" hint="Only you see this name." error={confirm.error?.fields.title}>
        <input id="confirm-title" className="input" value={title} maxLength={limits.resumeTitle.max} onChange={(e) => setTitle(e.target.value)} />
      </Field>

      <div className="mt-6">
        <p className="mb-2 text-[13px] font-medium text-ink-2">Design</p>
        {imp.keep_look.available ? (
          <Segmented
            id="confirm-mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: "original_file", label: "Keep my design" },
              { value: "template", label: "Use a template" },
            ]}
          />
        ) : (
          <p className="text-[14px] text-ink-2">{imp.keep_look.reason ?? "Choose a template for your resume."}</p>
        )}
        <AnimatePresence initial={false} mode="wait">
          {mode === "template" ? (
            <motion.div key="t" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
              <div className="pt-4">
                <TemplatePicker value={chosen} onChange={setTemplate} compact />
              </div>
            </motion.div>
          ) : (
            <motion.p key="o" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 text-[14px] text-ink-2">
              Your Word file keeps its look; only the words you change are replaced. Dates, links, new entries or sections, and a new order of entries or sections can&rsquo;t be placed into it.
            </motion.p>
          )}
        </AnimatePresence>
      </div>
      {confirm.error && !confirm.error.fields.title && <ErrorNote error={confirm.error} className="mt-5" />}
    </Dialog>
  );
}
