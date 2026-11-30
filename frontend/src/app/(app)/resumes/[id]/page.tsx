"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Download, History, Info, Save, Sparkles, TriangleAlert } from "lucide-react";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Job, type Page, type Preview, type RenderMode, type Resume, type ResumeContent, type Tailoring, type Task, type Version, type WorkingCopy } from "@/lib/api";
import { forSave } from "@/lib/content";
import { useDocument } from "@/lib/document";
import { timeAgo, useAction, useTask, useTemplates } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { ConflictDialog, DraftBanner, focusTarget, parseFocus, SaveStatus } from "@/components/editing";
import { DownloadDialog } from "@/components/download";
import { PdfSheet } from "@/components/pdf-view";
import { ResumeForm, ResumeSheet, type EditContent } from "@/components/resume-form";
import { Button, cx, Dialog, ErrorNote, Field, LinkButton, Menu, NotFound, Notice, Segmented, Skeleton, toast } from "@/components/ui";

type WorkingDoc = { content: ResumeContent; template_id: string | null; render_mode: RenderMode };

function EditorRoute() {
  const { id } = useParams<{ id: string }>();
  // No cache between visits: the editor must start from the server's current rev.
  const q = useQuery({
    queryKey: ["resume", id],
    queryFn: () => api<{ resume: Resume }>(`/resumes/${id}`).then((r) => r.resume),
    gcTime: 0,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  if (q.error instanceof ApiError && q.error.code === "not_found") return <NotFound what="resume" />;
  if (q.error)
    return (
      <>
        <title>Resume · Resume Changer</title>
        <ErrorNote error={q.error} />
      </>
    );
  if (!q.data)
    return (
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(360px,0.8fr)]">
        <title>Resume · Resume Changer</title>
        <div className="grid gap-5">
          <Skeleton className="h-12 w-1/2" />
          <Skeleton className="h-48" />
          <Skeleton className="h-72" />
        </div>
        <Skeleton className="hidden aspect-[1/1.294] lg:block" />
      </div>
    );
  return <Editor key={q.data.id} resume={q.data} />;
}

export default function EditorPage() {
  return (
    <Suspense>
      <EditorRoute />
    </Suspense>
  );
}

function Editor({ resume }: { resume: Resume }) {
  const id = resume.id;
  const client = useQueryClient();
  const focusRaw = useSearchParams().get("focus");
  const focus = useMemo(() => parseFocus(focusRaw), [focusRaw]);
  const [hasUnsaved, setHasUnsaved] = useState(resume.working.has_unsaved_changes);
  const [latest, setLatest] = useState(resume.latest_version);
  const [keepLook, setKeepLook] = useState(resume.working.keep_look);
  const [previewTask, setPreviewTask] = useState<Task | null>(null);
  const [previewError, setPreviewError] = useState<unknown>(null);
  const [tab, setTab] = useState<"edit" | "preview">("edit");
  const [saving, setSaving] = useState(false);
  const [downloading, setDownloading] = useState(false);

  const requestPreview = useCallback(
    async (rev: number) => {
      try {
        const r = await api<{ task: Task }>(`/resumes/${id}/preview`, { method: "POST", body: { rev } });
        setPreviewTask(r.task);
        setPreviewError(null);
      } catch (e) {
        // stale_rev: a newer save is on its way and will ask for its own preview.
        if (!(e instanceof ApiError && e.code === "stale_rev")) setPreviewError(e);
      }
    },
    [id],
  );

  const doc = useDocument<WorkingDoc>({
    storageKey: `resume:${id}`,
    initial: { content: resume.working.content, template_id: resume.working.template_id, render_mode: resume.working.render_mode },
    rev: resume.working.rev,
    save: async (d, rev) => {
      const r = await api<{ working: WorkingCopy }>(`/resumes/${id}/working`, { method: "PUT", body: { ...d, content: forSave(d.content), rev } });
      setHasUnsaved(r.working.has_unsaved_changes);
      setKeepLook(r.working.keep_look);
      return r.working.rev;
    },
    fromConflict: (current) => {
      const w = current as WorkingCopy;
      return { doc: { content: w.content, template_id: w.template_id, render_mode: w.render_mode }, rev: w.rev };
    },
    onSaved: (rev) => void requestPreview(rev),
  });
  const { edit: editDoc, settle } = doc;
  const edit = useCallback<EditContent>((recipe) => editDoc((d) => recipe(d.content)), [editDoc]);

  useEffect(() => {
    // Deferred a tick, so the development double-run of effects asks only once.
    const t = setTimeout(() => void requestPreview(resume.working.rev), 0);
    return () => clearTimeout(t);
  }, [requestPreview, resume.working.rev]);

  useEffect(() => {
    if (focus) setTimeout(() => focusTarget(focus), 300);
    // Only on arrival.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep the newest finished preview; ignore older revs and superseded ones.
  const { data: polled } = useTask(previewTask?.id, previewTask ?? undefined);
  const [preview, setPreview] = useState<Preview | null>(null);
  const finished = polled?.status === "succeeded" && polled.result?.kind === "preview" ? (polled.result.preview as Preview) : null;
  if (finished && finished !== preview && (!preview || finished.rev >= preview.rev)) setPreview(finished);
  const previewFailed = polled?.status === "failed" && polled.error?.code !== "superseded" ? polled.error : null;

  async function saveVersion(note: string | null) {
    await settle();
    const r = await api<{ version: Version }>(`/resumes/${id}/versions`, { method: "POST", body: { note } });
    setLatest(r.version.number);
    setHasUnsaved(false);
    void client.invalidateQueries({ queryKey: ["versions", id] });
    return r.version;
  }

  const latestVersion = useQuery({
    queryKey: ["versions", id, latest],
    queryFn: () => api<{ version: Version }>(`/resumes/${id}/versions/${latest}`).then((r) => r.version),
  });

  const openFocus = useMemo(() => (focus?.entry_id ? [focus.entry_id] : []), [focus]);
  const original = doc.doc.render_mode === "original_file";

  return (
    <div>
      <title>{`${resume.title} · Resume Changer`}</title>
      <EditorHeader
        resume={resume}
        state={doc.state}
        error={doc.error}
        hasUnsaved={hasUnsaved}
        onSaveVersion={() => setSaving(true)}
        onDownload={() => setDownloading(true)}
      />
      <div className="mt-5 grid gap-3">
        <DraftBanner show={!!doc.draft} onRestore={doc.restoreDraft} onDiscard={doc.dismissDraft} />
        <ReadyTailorings resumeId={id} />
        {original && (
          <Notice tone="pencil" icon={<Info />}>
            You&rsquo;re keeping your own Word design. Text edits, hiding, and adding or reordering bullets carry into your file. Dates, links, new entries or sections, and a new order of entries or sections can&rsquo;t be placed into it.
          </Notice>
        )}
      </div>

      <div className="mt-5 lg:hidden">
        <Segmented
          id="editor-tab"
          value={tab}
          onChange={setTab}
          className="w-full"
          options={[
            { value: "edit", label: "Edit" },
            { value: "preview", label: "Preview" },
          ]}
        />
      </div>

      <div className="mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(360px,0.82fr)]">
        <div className={cx("min-w-0 lg:block", tab === "edit" ? "block" : "hidden")}>
          <ResumeForm content={doc.doc.content} edit={edit} openIds={openFocus} />
        </div>
        <aside className={cx("lg:sticky lg:top-20 lg:block", tab === "preview" ? "block" : "hidden")} aria-label="Preview">
          <PreviewHeader
            preview={preview}
            templateId={doc.doc.template_id}
            renderMode={doc.doc.render_mode}
            keepLookAvailable={keepLook.available}
            onTemplate={(template_id, render_mode) =>
              editDoc((d) => {
                d.template_id = template_id;
                d.render_mode = render_mode;
              })
            }
          />
          <div className="max-h-[calc(100dvh-11rem)] overflow-y-auto pb-6 pr-1">
            {preview?.warnings.length ? (
              <div className="mb-3 grid gap-2">
                {preview.warnings.map((w) => (
                  <div key={w.code} className="flex gap-2.5 rounded-2xl bg-[rgb(255_228_94/0.24)] px-3.5 py-2.5 text-[13px] text-marker-ink">
                    <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
                    {w.message}
                  </div>
                ))}
              </div>
            ) : null}
            {previewFailed?.code === "pdf_unavailable" ? (
              // No PDF here, but the words can still be seen as they're typed: drawn from the content, not the template.
              <>
                <p className="mb-3 text-[13px] text-ink-3">A quick preview of your words. This server can&rsquo;t make PDFs, so the design isn&rsquo;t shown; the Word download still works.</p>
                <ResumeSheet content={doc.doc.content} />
              </>
            ) : previewFailed || previewError ? (
              <>
                {preview && <PdfSheet url={preview.pdf_url} label="Resume preview" />}
                <ErrorNote error={previewError ?? new ApiError(0, previewFailed!.code, previewFailed!.message, previewFailed!.request_id)} className="mt-3" />
              </>
            ) : (
              <PdfSheet url={preview?.pdf_url ?? null} label="Resume preview" />
            )}
          </div>
        </aside>
      </div>

      <SaveVersionDialog open={saving} onClose={() => setSaving(false)} latest={latest} save={saveVersion} />
      <DownloadDialog
        open={downloading}
        onClose={() => setDownloading(false)}
        resumeId={id}
        jobId={resume.job?.id}
        version={latestVersion.data ?? null}
        loadError={latestVersion.error}
        prepare={hasUnsaved || doc.state !== "saved" ? () => saveVersion(null) : undefined}
      />
      <ConflictDialog open={!!doc.conflict} onChoose={doc.resolveConflict} mine={doc.doc.content} theirs={doc.conflict?.doc.content} />
    </div>
  );
}

function EditorHeader({
  resume,
  state,
  error,
  hasUnsaved,
  onSaveVersion,
  onDownload,
}: {
  resume: Resume;
  state: ReturnType<typeof useDocument>["state"];
  error: ApiError | null;
  hasUnsaved: boolean;
  onSaveVersion: () => void;
  onDownload: () => void;
}) {
  const [title, setTitle] = useState(resume.title);
  const [savedTitle, setSavedTitle] = useState(resume.title);
  async function rename() {
    const t = title.trim();
    if (!t || t === savedTitle) return setTitle(savedTitle);
    try {
      await api(`/resumes/${resume.id}`, { method: "PATCH", body: { title: t } });
      setSavedTitle(t);
    } catch (e) {
      setTitle(savedTitle);
      toast(e instanceof Error ? e.message : "Couldn't rename it.", { tone: "error" });
    }
  }
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink-2">
          <Link href="/dashboard" className="hover:text-ink">
            ← Your resumes
          </Link>
          {resume.kind === "tailored" && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-pencil-soft px-2.5 py-0.5 text-[#1a3bb8]">
              <Sparkles className="size-3" />
              For {resume.job?.company ?? "a job"}
              {resume.job?.role_title ? ` · ${resume.job.role_title}` : ""}
            </span>
          )}
          {resume.base_resume_id && (
            <Link href={`/resumes/${resume.base_resume_id}`} className="hover:text-ink">
              Open the original
            </Link>
          )}
        </div>
        <input
          aria-label="Resume name"
          className="display -mx-2 mt-1 w-full min-w-0 text-ellipsis rounded-xl bg-transparent px-2 text-[34px] outline-none transition-colors hover:bg-[rgb(21_23_28/0.04)] focus:bg-sheet focus:shadow-card sm:text-[40px]"
          value={title}
          maxLength={limits.resumeTitle.max}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={rename}
          onKeyDown={(e) => e.key === "Enter" && (e.currentTarget as HTMLInputElement).blur()}
        />
        <div className="mt-1 flex items-center gap-3">
          <SaveStatus state={state} error={error} />
          <AnimatePresence>
            {hasUnsaved && state === "saved" && (
              <motion.span
                initial={{ opacity: 0, x: -4 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0 }}
                className="inline-flex items-center gap-1.5 text-[13px] text-ink-2"
                title="Your edits are saved, but not as a version yet. Save a version to keep this point in your history."
              >
                <span className="size-1.5 rounded-full bg-pencil" /> Unsaved changes
              </motion.span>
            )}
          </AnimatePresence>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <LinkButton href={`/resumes/${resume.id}/versions`} variant="ghost">
          <History className="size-4" /> Versions
        </LinkButton>
        <LinkButton href={`/resumes/${resume.id}/tailor`} variant="secondary">
          <Sparkles className="size-4" /> Tailor to a job
        </LinkButton>
        <Button variant="secondary" onClick={onSaveVersion}>
          <Save className="size-4" /> Save version
        </Button>
        <Button variant="primary" onClick={onDownload}>
          <Download className="size-4" /> {hasUnsaved ? "Save and download" : "Download"}
        </Button>
      </div>
    </div>
  );
}

function PreviewHeader({
  preview,
  templateId,
  renderMode,
  keepLookAvailable,
  onTemplate,
}: {
  preview: Preview | null;
  templateId: string | null;
  renderMode: RenderMode;
  keepLookAvailable: boolean;
  onTemplate: (templateId: string | null, mode: RenderMode) => void;
}) {
  const { data: templates } = useTemplates();
  const current = renderMode === "original_file" ? "Your design" : (templates?.find((t) => t.id === templateId)?.name ?? "Template");
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <div className="text-[13px] text-ink-2">
        Preview
        {preview && (
          <span className="text-ink-3">
            {" "}
            · {preview.page_count} {preview.page_count === 1 ? "page" : "pages"}
          </span>
        )}
      </div>
      <Menu
        label="Change design"
        triggerClassName="btn btn-secondary btn-sm"
        trigger={
          <>
            {current} <ArrowRight className="size-3.5 rotate-90" />
          </>
        }
      >
        {keepLookAvailable && (
          <button type="button" role="menuitemradio" aria-checked={renderMode === "original_file"} className="menu-item" onClick={() => onTemplate(null, "original_file")}>
            Your design
          </button>
        )}
        {templates?.map((t) => (
          <button key={t.id} type="button" role="menuitemradio" aria-checked={renderMode === "template" && t.id === templateId} className="menu-item justify-between" onClick={() => onTemplate(t.id, "template")}>
            {t.name}
            <span className="text-[12px] text-ink-3">{t.license}</span>
          </button>
        ))}
      </Menu>
    </div>
  );
}

function ReadyTailorings({ resumeId }: { resumeId: string }) {
  const tailorings = useQuery({
    queryKey: ["tailorings", resumeId],
    queryFn: () => api<Page<Tailoring>>(`/resumes/${resumeId}/tailorings?limit=100`).then((p) => p.items),
  });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api<Page<Job>>("/job-descriptions?limit=100").then((p) => p.items) });
  const ready = (tailorings.data ?? []).filter((t) => t.status === "ready" || t.status === "processing");
  if (!ready.length) return null;
  return (
    <div className="grid gap-2">
      {ready.map((t) => {
        const job = jobs.data?.find((j) => j.id === t.job_description_id);
        return (
          <Link key={t.id} href={`/tailorings/${t.id}`} className="card flex items-center gap-3 px-4 py-3 transition-transform hover:-translate-y-0.5">
            <span className="grid size-9 place-items-center rounded-xl bg-pencil-soft text-pencil">
              <Sparkles className="size-4" />
            </span>
            <span className="flex-1 text-[14px]">
              <span className="font-medium">{t.status === "ready" ? "Suggestions ready" : "Tailoring in progress"}</span>
              <span className="text-ink-2">
                {" "}
                for {job?.company ?? job?.role_title ?? "a job"} · {timeAgo(t.created_at)}
              </span>
            </span>
            <span className="text-[13px] font-semibold">Review →</span>
          </Link>
        );
      })}
    </div>
  );
}

function SaveVersionDialog({ open, onClose, latest, save }: { open: boolean; onClose: () => void; latest: number; save: (note: string | null) => Promise<Version> }) {
  const [note, setNote] = useState("");
  const run = useAction(async () => {
    const v = await save(note.trim() || null);
    toast(`Saved as version ${v.number}`);
    setNote("");
    onClose();
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Save a version"
      description={`Keeps this point in your history as version ${latest + 1}. Versions never change, and you can go back to any of them.`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={run.busy} onClick={() => void run.run()}>
            Save version
          </Button>
        </>
      }
    >
      <Field label="Note (optional)" htmlFor="version-note" hint="Such as “Before tailoring for Brightpath”." error={run.error?.fields.note}>
        <input id="version-note" className="input" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void run.run()} />
      </Field>
      {run.error && !run.error.fields.note && <ErrorNote error={run.error} className="mt-3" />}
    </Dialog>
  );
}
