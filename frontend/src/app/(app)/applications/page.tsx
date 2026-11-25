"use client";

import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Plus, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { api, hashOf, type Application, type ApplicationStatus, type Job, type Page, type ResumeSummary, type Version } from "@/lib/api";
import { formatDate, timeAgo, useAction } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, Counter, cx, Dialog, ErrorNote, Field, PageHeader, Segmented, Skeleton, toast, unshown } from "@/components/ui";

const STATUSES: { value: ApplicationStatus; label: string; dot: string }[] = [
  { value: "saved", label: "Saved", dot: "bg-ink-3" },
  { value: "applied", label: "Applied", dot: "bg-pencil" },
  { value: "interviewing", label: "Interviewing", dot: "bg-partial" },
  { value: "offer", label: "Offer", dot: "bg-covered" },
  { value: "rejected", label: "Rejected", dot: "bg-danger" },
  { value: "withdrawn", label: "Withdrawn", dot: "bg-rule-strong" },
];

export default function ApplicationsPage() {
  const [filter, setFilter] = useState<ApplicationStatus | "all">("all");
  const [adding, setAdding] = useState(false);
  const apps = useQuery({
    queryKey: ["applications", filter],
    queryFn: () => api<Page<Application>>(`/applications?limit=100${filter === "all" ? "" : `&status=${filter}`}`).then((p) => p.items),
  });

  return (
    <div>
      <title>Applications · Resume Changer</title>
      <PageHeader title="Applications">
        <Button variant="primary" onClick={() => setAdding(true)}>
          <Plus className="size-4" /> Add an application
        </Button>
      </PageHeader>
      <p className="mt-2 max-w-xl text-ink-2">Keep track of which version of your resume went to which company.</p>

      <div className="mt-8 overflow-x-auto pb-1">
        <Segmented id="app-filter" value={filter} onChange={setFilter} options={[{ value: "all" as const, label: "All" }, ...STATUSES.map((s) => ({ value: s.value, label: s.label }))]} />
      </div>

      {apps.error && <ErrorNote error={apps.error} className="mt-6" />}
      {apps.isPending ? (
        <div className="mt-6 grid gap-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : apps.data?.length ? (
        <motion.ul layout className="mt-6 grid gap-3">
          <AnimatePresence initial={false}>
            {apps.data.map((a) => (
              <Row key={a.id} app={a} />
            ))}
          </AnimatePresence>
        </motion.ul>
      ) : (
        <div className="mx-auto mt-16 max-w-md text-center">
          <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-sheet text-ink-3 shadow-card">
            <Briefcase className="size-6" />
          </span>
          <h2 className="display mt-6 text-[30px]">{filter === "all" ? "No applications yet" : "Nothing here"}</h2>
          <p className="mt-2 text-ink-2">{filter === "all" ? "Add one when you send a resume, so you always know which version they saw." : "No applications have this status."}</p>
          {filter === "all" && (
            <Button variant="primary" className="mt-6" onClick={() => setAdding(true)}>
              Add an application
            </Button>
          )}
        </div>
      )}
      {/* Mounted only while open: a fresh form each time, and today's date read in the browser. */}
      {adding && <AddDialog open onClose={() => setAdding(false)} />}
    </div>
  );
}

function Row({ app }: { app: Application }) {
  const client = useQueryClient();
  const [notes, setNotes] = useState(app.notes ?? "");
  const [open, setOpen] = useState(false);
  const status = STATUSES.find((s) => s.value === app.status)!;

  async function patch(body: Partial<Pick<Application, "status" | "applied_on" | "notes">>) {
    try {
      await api(`/applications/${app.id}`, { method: "PATCH", body });
      void client.invalidateQueries({ queryKey: ["applications"] });
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't save that.", { tone: "error" });
    }
  }

  return (
    <motion.li layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.98 }} className="card p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
        <div className="min-w-0 flex-1 basis-60">
          <div className="truncate font-semibold">{app.job.company ?? "Company not set"}</div>
          <div className="truncate text-[14px] text-ink-2">{app.job.role_title ?? "Role not set"}</div>
        </div>
        <div className="min-w-0 basis-48 text-[13px]">
          {app.resume ? (
            <Link href={`/resumes/${app.resume.id}/versions`} className="block truncate hover:underline">
              {app.resume.title}
              {app.version_number ? <span className="text-ink-3"> · v{app.version_number}</span> : null}
            </Link>
          ) : (
            <span className="text-ink-3">Resume deleted</span>
          )}
          <span className="text-ink-3">Updated {timeAgo(app.updated_at)}</span>
        </div>
        <label className="relative flex items-center">
          <span className={cx("pointer-events-none absolute left-3 size-2 rounded-full", status.dot)} />
          <select aria-label="Status" className="input h-9 min-h-0 w-40 py-0 pl-7 text-[14px]" value={app.status} onChange={(e) => void patch({ status: e.target.value as ApplicationStatus })}>
            {STATUSES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <input aria-label="Applied on" type="date" className="input h-9 min-h-0 w-40 py-0 text-[14px]" value={app.applied_on ?? ""} onChange={(e) => void patch({ applied_on: e.target.value || null })} />
        <Button size="sm" variant="ghost" onClick={() => setOpen(!open)} aria-expanded={open}>
          {open ? "Hide notes" : app.notes ? "Notes" : "Add notes"}
        </Button>
        <Button
          size="icon"
          variant="ghost"
          aria-label="Delete application"
          onClick={async () => {
            await api(`/applications/${app.id}`, { method: "DELETE" }).catch(() => toast("Couldn't delete it.", { tone: "error" }));
            void client.invalidateQueries({ queryKey: ["applications"] });
          }}
        >
          <Trash2 className="size-4" />
        </Button>
      </div>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <textarea
              aria-label="Notes"
              className="input mt-4"
              rows={3}
              placeholder="Who you spoke to, next steps, dates…"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              onBlur={() => notes !== (app.notes ?? "") && void patch({ notes: notes.trim() || null })}
            />
          </motion.div>
        )}
      </AnimatePresence>
    </motion.li>
  );
}

function AddDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const client = useQueryClient();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api<Page<Job>>("/job-descriptions?limit=100").then((p) => p.items), enabled: open });
  const resumes = useQuery({ queryKey: ["resumes", "all-for-apps"], queryFn: () => api<Page<ResumeSummary>>("/resumes?archived=false&limit=100").then((p) => p.items), enabled: open });
  const [jobId, setJobId] = useState("");
  const [newJob, setNewJob] = useState({ text: "", company: "", role_title: "" });
  const [resumeId, setResumeId] = useState("");
  const [version, setVersion] = useState("");
  const [status, setStatus] = useState<ApplicationStatus>("applied");
  const [appliedOn, setAppliedOn] = useState(new Date().toLocaleDateString("en-CA"));
  const [notes, setNotes] = useState("");
  const versions = useQuery({
    // Its own key: the Versions page keeps an infinite query under ["versions", id, "list"].
    queryKey: ["versions", resumeId, "options"],
    queryFn: () => api<Page<Version>>(`/resumes/${resumeId}/versions?limit=100`).then((p) => p.items),
    enabled: !!resumeId,
  });
  const pasting = jobs.data?.length === 0 || jobId === "new";
  // A retry after a failure reuses the job description already made from the same text.
  const created = useRef<{ key: string; id: string } | null>(null);
  const run = useAction(async () => {
    let id = jobId;
    if (pasting) {
      const key = hashOf([newJob.text, newJob.company, newJob.role_title].join("\u0000"));
      if (created.current?.key === key) id = created.current.id;
      else {
        const r = await api<{ job_description: Job }>("/job-descriptions", {
          method: "POST",
          body: { text: newJob.text, company: newJob.company.trim() || null, role_title: newJob.role_title.trim() || null, source_url: null },
        });
        id = r.job_description.id;
        created.current = { key, id };
      }
    }
    await api("/applications", {
      method: "POST",
      body: { job_description_id: id, resume_id: resumeId || null, version_number: version ? Number(version) : null, status, applied_on: appliedOn || null, notes: notes.trim() || null },
    });
    void client.invalidateQueries({ queryKey: ["applications"] });
    void client.invalidateQueries({ queryKey: ["jobs"] });
    toast("Application added");
    onClose();
  });
  const fields = run.error?.fields ?? {};
  const ok = pasting ? newJob.text.trim().length >= limits.jobText.min : !!jobId;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title="Add an application"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={run.busy} disabled={!ok} onClick={() => void run.run()}>
            Add application
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        {!!jobs.data?.length && (
          <Field label="Job" htmlFor="app-job" error={fields.job_description_id}>
            <select id="app-job" className="input" value={jobId} onChange={(e) => setJobId(e.target.value)}>
              <option value="">Choose a saved job description</option>
              {jobs.data.map((j) => (
                <option key={j.id} value={j.id}>
                  {[j.role_title, j.company].filter(Boolean).join(" · ") || `Job added ${formatDate(j.created_at)}`}
                </option>
              ))}
              <option value="new">Paste a new one…</option>
            </select>
          </Field>
        )}
        {pasting && (
          <div className="grid gap-3 rounded-2xl bg-desk p-4">
            <Field label="Job description" htmlFor="app-jd" error={fields.text} aside={<Counter value={newJob.text.trim().length} min={limits.jobText.min} max={limits.jobText.max} />}>
              <textarea id="app-jd" className="input" rows={4} maxLength={limits.jobText.max} value={newJob.text} onChange={(e) => setNewJob({ ...newJob, text: e.target.value })} />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Company" htmlFor="app-co">
                <input id="app-co" className="input" value={newJob.company} onChange={(e) => setNewJob({ ...newJob, company: e.target.value })} />
              </Field>
              <Field label="Role" htmlFor="app-role">
                <input id="app-role" className="input" value={newJob.role_title} onChange={(e) => setNewJob({ ...newJob, role_title: e.target.value })} />
              </Field>
            </div>
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Resume sent" htmlFor="app-resume">
            <select
              id="app-resume"
              className="input"
              value={resumeId}
              onChange={(e) => {
                setResumeId(e.target.value);
                setVersion("");
              }}
            >
              <option value="">Not recorded</option>
              {resumes.data?.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Version" htmlFor="app-version">
            <select id="app-version" className="input" value={version} onChange={(e) => setVersion(e.target.value)} disabled={!resumeId}>
              <option value="">Latest</option>
              {versions.data?.map((v) => (
                <option key={v.number} value={v.number}>
                  Version {v.number}
                  {v.note ? ` · ${v.note}` : ""}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Status" htmlFor="app-status">
            <select id="app-status" className="input" value={status} onChange={(e) => setStatus(e.target.value as ApplicationStatus)}>
              {STATUSES.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Applied on" htmlFor="app-date">
            <input id="app-date" type="date" className="input" value={appliedOn} onChange={(e) => setAppliedOn(e.target.value)} />
          </Field>
        </div>
        <Field label="Notes (optional)" htmlFor="app-notes">
          <textarea id="app-notes" className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <ErrorNote error={unshown(run.error, ["job_description_id", "text"])} />
      </div>
    </Dialog>
  );
}
