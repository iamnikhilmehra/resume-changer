"use client";

import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleDashed, Download, FileText, Highlighter, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, forgetKey, hashOf, idempotencyKey, upload, type Import, type Job, type Resume, type Tailoring, type Task, type Version } from "@/lib/api";
import { plainText } from "@/lib/content";
import { formatDate, isSlow, STEP_LABELS, useMe, useTemplates } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { DownloadDialog, trackHref } from "@/components/download";
import { Button, Counter, cx, ErrorNote, Field, LinkButton, Notice, PageHeader, Spinner } from "@/components/ui";

const ACCEPT = ".docx,.doc,.pdf,.tex,.zip";

/**
 * One step: a resume and a job description in, a tailored copy out. It runs the usual path
 * (upload, check, tailor, review, apply) without stopping, and accepts every suggestion that
 * uses only facts already in the resume. Flagged suggestions, which add something new, are
 * left out and listed, so nothing untrue goes in without the person saying so.
 */
const STAGES = [
  { id: "upload", label: "Uploading your resume" },
  { id: "read", label: "Reading your resume" },
  { id: "save", label: "Saving it in a template hiring systems read cleanly" },
  { id: "tailor", label: "Tailoring it to the job" },
  { id: "accept", label: "Accepting every edit that uses only your facts" },
  { id: "apply", label: "Making your tailored copy" },
] as const;
type Stage = (typeof STAGES)[number]["id"];

const taskError = (t: Task) => new ApiError(0, t.error?.code ?? "server_error", t.error?.message ?? "Something went wrong on our side. Try again.", t.error?.request_id);

/** Thrown when the person leaves the page mid-run, so nothing more is spent or made unseen. */
const LEFT = new ApiError(0, "left", "");

/** Polls a background task until it ends: every 2 s, then every 10 s after 2 minutes. */
async function finish(task: Task, onStep: (step: string | null) => void, here: () => void): Promise<Task> {
  for (let t = task; ; ) {
    onStep(t.step);
    if (t.status === "succeeded" || t.status === "failed") return t;
    await new Promise((r) => setTimeout(r, isSlow(t) ? 10_000 : 2_000));
    here();
    t = (await api<{ task: Task }>(`/tasks/${t.id}`)).task;
  }
}

/** resume is null when no edit could be made from the person's own facts: no copy is made then. */
type Done = { tailoring: Tailoring; resume: Resume | null; unsure: string[] };

export default function DirectPage() {
  const client = useQueryClient();
  const { data: me } = useMe();
  const templates = useTemplates();
  const [file, setFile] = useState<File | null>(null);
  const [jobText, setJobText] = useState("");
  const [stage, setStage] = useState<Stage | null>(null);
  const [progress, setProgress] = useState(0);
  const [step, setStep] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<Done | null>(null);
  // What is already made, so "Try again" picks up where it stopped and never uses a second upload or tailoring.
  const made = useRef<{ importId?: string; resumeId?: string; title?: string; unsure?: string[]; job?: { key: string; id: string }; tailoringId?: string }>({});
  const [stopped, setStopped] = useState<typeof made.current>({}); // what was made when it stopped, for the links
  // Leaving through an in-app link unmounts the page; the run stops at its next step instead of
  // spending a tailoring on a copy nobody sees.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const here = () => {
    if (!alive.current) throw LEFT;
  };
  const go = (s: Stage) => {
    here();
    setStage(s);
    setStep(null);
  };

  const running = stage !== null && error === null && !done;
  useEffect(() => {
    if (!running) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [running]);

  const usage = me?.usage;
  const uploadsLeft = usage ? usage.imports.limit - usage.imports.used : null;
  const tailoringsLeft = usage ? usage.tailorings.limit - usage.tailorings.used : null;
  const outOfUse = (tailoringsLeft ?? 1) <= 0 || ((uploadsLeft ?? 1) <= 0 && !stopped.resumeId);
  const template = templates.data?.[0];
  const jobLength = jobText.trim().length;
  const ready = !!file && jobLength >= limits.jobText.min && !!template && !outOfUse;

  async function run() {
    const m = made.current;
    setError(null);
    try {
      if (!m.importId) {
        if (file!.size > limits.uploadBytes)
          throw new ApiError(413, "file_too_large", `This file is ${(file!.size / 1024 / 1024).toFixed(1)} MB. Files can be up to ${limits.uploadBytes / 1024 / 1024} MB.`);
        go("upload");
        setProgress(0);
        const action = `direct-upload:${file!.name}:${file!.size}:${file!.lastModified}`;
        const r = await upload(file!, idempotencyKey(action), setProgress);
        forgetKey(action);
        m.importId = r.import_id;
        void client.invalidateQueries({ queryKey: ["me"] });
      }
      if (!m.resumeId) {
        go("read");
        let { import: imp } = await api<{ import: Import }>(`/imports/${m.importId}`);
        if (imp.status === "processing") {
          const t = await finish((await api<{ task: Task }>(`/tasks/${imp.task_id}`)).task, setStep, here);
          if (t.status === "failed") throw taskError(t);
          imp = (await api<{ import: Import }>(`/imports/${m.importId}`)).import;
        }
        if (imp.status === "failed") throw new ApiError(0, imp.error?.code ?? "file_unreadable", imp.error?.message ?? "We couldn't read that file.");
        m.title = (file!.name.replace(/\.[^.]+$/, "") || imp.content?.basics.full_name || "My resume").slice(0, limits.resumeTitle.max);
        // Nobody checks the fields in this mode, so what the reader wasn't sure of is shown at the end.
        m.unsure = imp.flags.map((f) => f.message);
        if (imp.status === "confirmed" && imp.resume_id) m.resumeId = imp.resume_id;
        else {
          go("save");
          const r = await api<{ resume: Resume }>(`/imports/${m.importId}/confirm`, {
            method: "POST",
            body: { title: m.title, render_mode: "template", template_id: template!.id },
          });
          m.resumeId = r.resume.id;
          void client.invalidateQueries({ queryKey: ["imports"] });
          void client.invalidateQueries({ queryKey: ["resumes"] });
        }
      }
      // The same text reuses its job description; changed text gets a new one.
      const key = hashOf(jobText);
      if (m.job?.key !== key) {
        go("tailor");
        m.tailoringId = undefined;
        const r = await api<{ job_description: Job }>("/job-descriptions", { method: "POST", body: { text: jobText, company: null, role_title: null, source_url: null } });
        m.job = { key, id: r.job_description.id };
      }
      const jobId = m.job!.id;
      if (!m.tailoringId) {
        go("tailor");
        const action = `direct-tailor:${m.resumeId}:${jobId}`;
        const r = await api<{ tailoring_id: string; task: Task }>(`/resumes/${m.resumeId}/tailorings`, {
          method: "POST",
          body: { job_description_id: jobId },
          headers: { "Idempotency-Key": idempotencyKey(action) },
        });
        forgetKey(action);
        m.tailoringId = r.tailoring_id;
        void client.invalidateQueries({ queryKey: ["me"] });
      }
      go("tailor");
      let { tailoring: t } = await api<{ tailoring: Tailoring }>(`/tailorings/${m.tailoringId}`);
      if (t.status === "processing") {
        const task = await finish((await api<{ task: Task }>(`/tasks/${t.task_id}`)).task, setStep, here);
        t = (await api<{ tailoring: Tailoring }>(`/tailorings/${m.tailoringId}`)).tailoring;
        if (task.status === "failed" && t.status !== "failed") {
          m.tailoringId = undefined;
          throw taskError(task);
        }
      }
      if (t.status === "failed") {
        // A failed tailoring can't be resumed: a retry starts a new one.
        m.tailoringId = undefined;
        throw new ApiError(0, t.error?.code ?? "server_error", t.error?.message ?? "Tailoring didn't finish. Try again.");
      }
      if (t.status === "ready") {
        go("accept");
        t = (await api<{ tailoring: Tailoring }>(`/tailorings/${t.id}/accept-unflagged`, { method: "POST" })).tailoring;
        // Nothing accepted: a copy would match the original, so none is made, and the tailoring
        // stays open for the person to review the flagged suggestions.
        if (!t.suggestions.some((s) => s.decision === "accepted")) {
          setDone({ tailoring: t, resume: null, unsure: m.unsure ?? [] });
          return;
        }
        go("apply");
        const { job_description: job } = await api<{ job_description: Job }>(`/job-descriptions/${jobId}`);
        const forWhom = job.company ?? job.role_title;
        const title = (forWhom ? `${m.title} · ${forWhom}` : `${m.title} · tailored`).slice(0, limits.resumeTitle.max);
        const { resume } = await api<{ resume: Resume }>(`/tailorings/${t.id}/apply`, { method: "POST", body: { title } });
        void client.invalidateQueries({ queryKey: ["resumes"] });
        setDone({ tailoring: t, resume, unsure: m.unsure ?? [] });
        return;
      }
      // Applied already, such as by a retry whose first answer was lost: show what was made.
      if (t.status === "applied" && t.result_resume_id) {
        const { resume } = await api<{ resume: Resume }>(`/resumes/${t.result_resume_id}`);
        setDone({ tailoring: t, resume, unsure: m.unsure ?? [] });
        return;
      }
      throw new ApiError(0, "wrong_state", "This tailoring was closed before it finished. Start again.");
    } catch (e) {
      if (e === LEFT) return;
      setStopped({ ...m });
      setError(e);
    }
  }

  if (done) return <Result {...done} />;

  return (
    <div className="mx-auto max-w-3xl">
      <title>Tailor in one step · Resume Changer</title>
      <PageHeader title="Tailor in one step" eyebrow={<Link href="/new" className="hover:text-ink">← Start a resume</Link>} />
      <p className="mt-2 max-w-xl text-ink-2">
        Add your resume and the job. We read it, tailor it and accept every edit that uses only what&rsquo;s already in your resume. Anything new, like a skill you never listed, is
        left out and shown to you at the end.
      </p>

      {stage === null ? (
        <form
          className="mt-8 grid gap-6"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) void run();
          }}
        >
          <div>
            <span className="mb-1.5 block text-[14px] font-medium">Your resume</span>
            <label className="card flex cursor-pointer items-center gap-4 p-5 transition-shadow has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-pencil">
              <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-desk text-ink-2">{file ? <FileText className="size-5" /> : <Upload className="size-5" />}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold">{file ? file.name : "Choose a file"}</span>
                <span className="block text-[13px] text-ink-3">Word, PDF, LaTeX or an Overleaf .zip, up to {limits.uploadBytes / 1024 / 1024} MB</span>
              </span>
              <input
                type="file"
                accept={ACCEPT}
                className="sr-only"
                onChange={(e) => {
                  setFile(e.target.files?.[0] ?? null);
                  // A different file starts over; what was made came from the old one.
                  made.current = {};
                  setStopped({});
                }}
              />
            </label>
          </div>
          <Field label="The job description" htmlFor="direct-job" aside={<Counter value={jobLength} min={limits.jobText.min} max={limits.jobText.max} />}>
            <textarea
              id="direct-job"
              className="input min-h-[280px]"
              maxLength={limits.jobText.max}
              placeholder="Paste the whole posting: what the role does, what it asks for, and what's nice to have."
              value={jobText}
              onChange={(e) => setJobText(e.target.value)}
            />
          </Field>
          {templates.error ? (
            <ErrorNote error={templates.error} />
          ) : (
            templates.data?.length === 0 && <ErrorNote error={new ApiError(0, "no_templates", "No templates are available right now, so a resume can't be made. Try again later.")} />
          )}
          <div className="flex flex-wrap items-center gap-4">
            <Button type="submit" variant="primary" size="lg" disabled={!ready}>
              Make my tailored resume
            </Button>
            {usage && (
              <span className="text-[13px] text-ink-3">
                {outOfUse
                  ? `Not enough left this month: ${uploadsLeft} uploads, ${tailoringsLeft} tailorings. More on ${formatDate(usage.resets_at)}.`
                  : stopped.resumeId
                    ? `Your resume is already saved. Uses 1 of your ${tailoringsLeft} tailorings left this month.`
                    : `Uses 1 of your ${uploadsLeft} uploads and 1 of your ${tailoringsLeft} tailorings left this month.`}
              </span>
            )}
          </div>
        </form>
      ) : (
        <div className="card mt-8 p-6 sm:p-8">
          <ol className="grid gap-3.5" aria-live="polite">
            {STAGES.map((s, i) => {
              const at = STAGES.findIndex((x) => x.id === stage);
              const state = i < at ? "done" : i === at ? (error ? "failed" : "now") : "later";
              return (
                <li key={s.id} className={cx("flex items-start gap-3", state === "later" && "text-ink-3")}>
                  <span className="mt-0.5 grid size-5 shrink-0 place-items-center">
                    {state === "done" ? <Check className="size-4 text-covered" /> : state === "now" ? <Spinner className="size-4 text-pencil" /> : <CircleDashed className="size-4" />}
                  </span>
                  <span>
                    <span className={cx(state === "now" && "font-semibold", state === "failed" && "font-semibold text-danger")}>{s.label}</span>
                    {state === "now" && s.id === "upload" && <span className="ml-2 text-[13px] text-ink-3">{Math.round(progress * 100)}%</span>}
                    {state === "now" && (s.id === "read" || s.id === "tailor") && step && STEP_LABELS[step] && (
                      <span className="block text-[13px] text-ink-3">{STEP_LABELS[step]}</span>
                    )}
                  </span>
                </li>
              );
            })}
          </ol>
          {error === null ? (
            <p className="mt-6 text-[13px] text-ink-3">This takes about a minute. Keep this page open until it&rsquo;s done.</p>
          ) : (
            <div className="mt-6 grid gap-4">
              <ErrorNote error={error} />
              <div className="flex flex-wrap gap-2">
                {/* The job text itself was the problem: the same text can't succeed, so edit it instead. */}
                {error instanceof ApiError && (error.code === "no_requirements" || (error.code === "validation_error" && !!stopped.resumeId && !stopped.job)) ? (
                  // Back to the form with the text kept; the resume is already saved, so no second upload.
                  <Button
                    variant="primary"
                    onClick={() => {
                      setStage(null);
                      setError(null);
                    }}
                  >
                    Edit the job description
                  </Button>
                ) : (
                  <Button variant="primary" onClick={() => void run()}>
                    Try again
                  </Button>
                )}
                {/* Or carry on by hand from what is already made. */}
                {stopped.tailoringId ? (
                  <LinkButton href={`/tailorings/${stopped.tailoringId}`}>Review the suggestions yourself</LinkButton>
                ) : stopped.resumeId ? (
                  <LinkButton href={`/resumes/${stopped.resumeId}/tailor`}>Tailor it yourself</LinkButton>
                ) : stopped.importId ? (
                  <LinkButton href={`/imports/${stopped.importId}`}>Check what we read</LinkButton>
                ) : (
                  <Button
                    onClick={() => {
                      setStage(null);
                      setError(null);
                    }}
                  >
                    Choose another file
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Result({ tailoring: t, resume, unsure }: Done) {
  const leftOut = t.suggestions.filter((s) => s.flags.length > 0 && s.decision !== "accepted");
  // Fixes belong in the copy that gets sent; with no copy, in the saved resume.
  const editHref = `/resumes/${resume?.id ?? t.resume_id}`;
  return (
    <div className="mx-auto max-w-3xl">
      {resume ? (
        <Made tailoring={t} resume={resume} leftOut={leftOut.length} />
      ) : (
        <>
          <title>Nothing changed · Resume Changer</title>
          <PageHeader title="Nothing to change without your say" eyebrow={<Link href="/dashboard" className="hover:text-ink">← Your resumes</Link>} />
          <p className="mt-2 max-w-xl text-ink-2">
            Every suggestion for this job adds something that isn&rsquo;t in your resume, so no tailored copy was made. Your resume is saved. Review the suggestions and accept the
            ones that are true.
          </p>
          <div className="mt-6 flex flex-wrap gap-2">
            <LinkButton href={`/tailorings/${t.id}`} variant="primary">
              Review the suggestions
            </LinkButton>
            <LinkButton href={editHref}>Open your resume</LinkButton>
          </div>
        </>
      )}

      {leftOut.length > 0 && (
        <div className="mt-6">
          <h2 className="text-[17px] font-semibold">{resume ? "Left out: add these yourself only if they’re true" : "Suggested, but new to your resume"}</h2>
          <ul className="mt-3 grid gap-3">
            {leftOut.map((s) => (
              <li key={s.id} className="card p-4 text-[14px]">
                {"after" in s && <p>{Array.isArray(s.after) ? s.after.join(", ") : plainText(s.after)}</p>}
                {s.flags.map((f) => (
                  <Notice key={`${f.code}:${f.text}`} tone="marker" icon={<Highlighter className="size-4" />} className="mt-2">
                    {f.message}
                  </Notice>
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}

      {t.gaps.length > 0 && (
        <div className="mt-6">
          <h2 className="text-[17px] font-semibold">Nothing in your resume shows these yet</h2>
          <ul className="mt-3 grid gap-2 text-[14px] text-ink-2">
            {t.gaps.map((g) => (
              <li key={g.requirement_id}>{g.question}</li>
            ))}
          </ul>
          <LinkButton href={editHref} className="mt-3">
            Add them in the editor
          </LinkButton>
        </div>
      )}

      {unsure.length > 0 && (
        <div className="mt-6">
          <h2 className="text-[17px] font-semibold">We weren&rsquo;t sure about these when reading your file</h2>
          <ul className="mt-3 grid gap-2">
            {unsure.map((message) => (
              <li key={message}>
                <Notice tone="marker" icon={<Highlighter className="size-4" />}>
                  {message}
                </Notice>
              </li>
            ))}
          </ul>
          <LinkButton href={editHref} className="mt-3">
            Check them in the editor
          </LinkButton>
        </div>
      )}
    </div>
  );
}

function Made({ tailoring: t, resume, leftOut }: { tailoring: Tailoring; resume: Resume; leftOut: number }) {
  const [downloading, setDownloading] = useState(false);
  const version = useQuery({
    queryKey: ["versions", resume.id, resume.latest_version],
    queryFn: () => api<{ version: Version }>(`/resumes/${resume.id}/versions/${resume.latest_version}`).then((r) => r.version),
  });
  const accepted = t.suggestions.filter((s) => s.decision === "accepted").length;
  return (
    <>
      <title>Your tailored resume · Resume Changer</title>
      <PageHeader title="Your tailored resume is ready" eyebrow={<Link href="/dashboard" className="hover:text-ink">← Your resumes</Link>} />
      <p className="mt-2 text-ink-2">{resume.title}. Your original resume is saved too, unchanged.</p>

      <div className="card mt-8 grid gap-5 p-6 sm:grid-cols-2 sm:p-8">
        {t.coverage && (
          <div>
            <div className="flex items-baseline gap-2">
              <span className="display text-[44px] leading-none">{t.coverage.covered}</span>
              <span className="text-ink-2">of {t.coverage.total} requirements covered</span>
            </div>
          </div>
        )}
        <div className="text-ink-2">
          <p>
            <span className="font-semibold text-ink">{accepted}</span> {accepted === 1 ? "edit" : "edits"} made, all using facts already in your resume.
          </p>
          {leftOut > 0 && (
            <p className="mt-1">
              <span className="font-semibold text-ink">{leftOut}</span> left out because {leftOut === 1 ? "it adds" : "they add"} something new.
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2 sm:col-span-2">
          <Button variant="primary" onClick={() => setDownloading(true)}>
            <Download className="size-4" /> Download
          </Button>
          <LinkButton href={`/resumes/${resume.id}`}>Open and edit</LinkButton>
          <LinkButton href={`/tailorings/${t.id}`} variant="ghost">
            See every change
          </LinkButton>
          <LinkButton href={trackHref({ jobId: t.job_description_id, resumeId: resume.id, version: resume.latest_version })} variant="ghost">
            Track this application
          </LinkButton>
        </div>
      </div>
      <DownloadDialog open={downloading} onClose={() => setDownloading(false)} resumeId={resume.id} jobId={t.job_description_id} version={version.data ?? null} loadError={version.error} />
    </>
  );
}
