"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Info, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, forgetKey, hashOf, idempotencyKey, type Job, type Page, type Resume, type Task } from "@/lib/api";
import { formatDate, timeAgo, useAction, useMe } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, Counter, cx, ErrorNote, Field, Notice, NotFound, PageHeader, Segmented, Skeleton, unshown } from "@/components/ui";

export default function TailorPage() {
  const { id } = useParams<{ id: string }>();
  const resume = useQuery({ queryKey: ["resume-meta", id], queryFn: () => api<{ resume: Resume }>(`/resumes/${id}`).then((r) => r.resume) });
  if (resume.error instanceof ApiError && resume.error.code === "not_found") return <NotFound what="resume" />;
  if (resume.error)
    return (
      <>
        <title>Tailor to a job · Resume Changer</title>
        <ErrorNote error={resume.error} />
      </>
    );
  // The form reads its draft from this device, so it renders only in the browser, after loading.
  if (!resume.data)
    return (
      <div className="mx-auto grid max-w-3xl gap-6">
        <title>Tailor to a job · Resume Changer</title>
        <Skeleton className="h-14 w-2/3" />
        <Skeleton className="h-72" />
      </div>
    );
  return <TailorForm resume={resume.data} />;
}

function TailorForm({ resume }: { resume: Resume }) {
  const id = resume.id;
  const router = useRouter();
  const client = useQueryClient();
  const { data: me } = useMe();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api<Page<Job>>("/job-descriptions?limit=100").then((p) => p.items) });
  const [mode, setMode] = useState<"paste" | "saved">("paste");
  const [picked, setPicked] = useState<string | null>(null);
  const draftKey = `rc-job-draft:${id}`;
  const [job, setJob] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(draftKey) ?? "null") ?? { text: "", company: "", role_title: "", source_url: "" };
    } catch {
      return { text: "", company: "", role_title: "", source_url: "" };
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(draftKey, JSON.stringify(job));
    } catch {}
  }, [draftKey, job]);

  const left = me ? me.usage.tailorings.limit - me.usage.tailorings.used : null;
  const length = job.text.trim().length;
  const ready = (mode === "paste" ? length >= limits.jobText.min && length <= limits.jobText.max : !!picked) && (left === null || left > 0);

  // A retry reuses the job description already made from the same text, so its repeat-protection
  // key matches and a lost response can never start a second paid tailoring.
  const created = useRef<{ key: string; id: string } | null>(null);
  const start = useAction(async () => {
    let jobId = picked;
    if (mode === "paste") {
      const key = hashOf([job.text, job.company, job.role_title, job.source_url].join("\u0000"));
      if (created.current?.key === key) jobId = created.current.id;
      else {
        const r = await api<{ job_description: Job }>("/job-descriptions", {
          method: "POST",
          body: { text: job.text, company: job.company.trim() || null, role_title: job.role_title.trim() || null, source_url: job.source_url.trim() || null },
        });
        jobId = r.job_description.id;
        created.current = { key, id: jobId };
      }
    }
    const action = `tailor:${id}:${jobId}`;
    const r = await api<{ tailoring_id: string; task: Task }>(`/resumes/${id}/tailorings`, {
      method: "POST",
      body: { job_description_id: jobId },
      headers: { "Idempotency-Key": idempotencyKey(action) },
    });
    forgetKey(action);
    void client.invalidateQueries({ queryKey: ["me"] });
    try {
      localStorage.removeItem(draftKey);
    } catch {}
    router.push(`/tailorings/${r.tailoring_id}`);
  });
  const fields = start.error?.fields ?? {};

  return (
    <div className="mx-auto max-w-3xl">
      <title>Tailor to a job · Resume Changer</title>
      <PageHeader title="Tailor to a job" eyebrow={<Link href={`/resumes/${id}`} className="hover:text-ink">← {resume.title}</Link>} />
      <p className="mt-3 max-w-xl text-ink-2">
        We compare your resume with the job and suggest edits. Nothing changes until you accept it, and anything that wasn&rsquo;t in your resume is flagged.
      </p>

      <div className="mt-8">
        <Segmented
          id="tailor-mode"
          value={mode}
          onChange={setMode}
          options={[
            { value: "paste", label: "Paste a job description" },
            { value: "saved", label: `Use a saved one${jobs.data?.length ? ` (${jobs.data.length})` : ""}` },
          ]}
        />
      </div>

      <AnimatePresence mode="wait" initial={false}>
        {mode === "paste" ? (
          <motion.div key="paste" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} className="mt-5 grid gap-4">
            <div className="card p-2">
              <textarea
                aria-label="Job description"
                className="min-h-[280px] w-full resize-none rounded-2xl bg-transparent p-5 text-[15px] leading-relaxed outline-none placeholder:text-ink-3"
                style={{ fieldSizing: "content", maxHeight: "60vh" } as React.CSSProperties}
                placeholder="Paste the whole posting: what the role does, what it asks for, and what's nice to have."
                value={job.text}
                maxLength={limits.jobText.max}
                onChange={(e) => setJob({ ...job, text: e.target.value })}
              />
              <div className="flex justify-between px-5 pb-3">
                <span className="text-[13px] text-danger">{fields.text}</span>
                <Counter value={length} min={limits.jobText.min} max={limits.jobText.max} />
              </div>
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Company (optional)" htmlFor="job-company" error={fields.company}>
                <input id="job-company" className="input" value={job.company} maxLength={200} onChange={(e) => setJob({ ...job, company: e.target.value })} />
              </Field>
              <Field label="Role (optional)" htmlFor="job-role" error={fields.role_title}>
                <input id="job-role" className="input" value={job.role_title} maxLength={200} onChange={(e) => setJob({ ...job, role_title: e.target.value })} />
              </Field>
              <Field label="Link to the posting (optional)" htmlFor="job-url" error={fields.source_url}>
                <input id="job-url" className="input" type="url" placeholder="https://" value={job.source_url} onChange={(e) => setJob({ ...job, source_url: e.target.value })} />
              </Field>
            </div>
            <p className="text-[13px] text-ink-3">Leave company and role empty and we&rsquo;ll fill them in from the text.</p>
          </motion.div>
        ) : (
          <motion.div key="saved" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} className="mt-5">
            {jobs.data?.length ? (
              <div role="radiogroup" aria-label="Saved job descriptions" className="grid gap-2">
                {jobs.data.map((j) => {
                  const on = picked === j.id;
                  return (
                    <button
                      key={j.id}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      onClick={() => setPicked(j.id)}
                      className={cx("card flex items-start gap-4 p-4 text-left transition-shadow", on && "ring-2 ring-ink")}
                    >
                      <span className={cx("mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border", on ? "border-ink bg-ink text-white" : "border-rule-strong")}>
                        {on && <Check className="size-3" strokeWidth={3} />}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block font-medium">{[j.role_title, j.company].filter(Boolean).join(" · ") || "Untitled job"}</span>
                        <span className="line-clamp-2 text-[13px] text-ink-2">{j.text}</span>
                        <span className="mt-1 block text-[12px] text-ink-3">Added {timeAgo(j.created_at)}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <p className="card p-6 text-ink-2">No saved job descriptions yet. Paste one instead; it&rsquo;s kept here for next time.</p>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      <Notice tone="neutral" icon={<Info />} className="mt-6">
        Any changes not yet in a version are saved as one first, so you can always go back.
      </Notice>
      <ErrorNote error={unshown(start.error, ["text", "company", "role_title", "source_url"])} className="mt-4" />
      <div className="mt-6 flex flex-wrap items-center gap-4">
        <Button variant="primary" size="lg" disabled={!ready} loading={start.busy} onClick={() => void start.run()}>
          <Sparkles className="size-4" /> Suggest edits
        </Button>
        {left !== null && me && (
          <span className={cx("text-[13px]", left > 0 ? "text-ink-3" : "text-partial")}>
            {left > 0 ? `${left} of ${me.usage.tailorings.limit} tailorings left this month` : `No tailorings left this month. More on ${formatDate(me.usage.resets_at)}.`}
          </span>
        )}
      </div>
    </div>
  );
}
