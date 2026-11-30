"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Plus, Trash2 } from "lucide-react";
import { Suspense, useRef, useState } from "react";
import { api, ApiError, hashOf, type Application, type ApplicationStatus, type Job, type Page, type ResumeSummary, type Version } from "@/lib/api";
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

type Prefill = { jobId: string; resumeId: string; version: string };

export default function ApplicationsPage() {
  // Reading the query string needs a Suspense boundary on a page that is rendered ahead of time.
  return (
    <Suspense>
      <Applications />
    </Suspense>
  );
}

function Applications() {
  const router = useRouter();
  const params = useSearchParams();
  // Links from a tailoring or a download open the form with the job, resume and version chosen.
  const [prefill, setPrefill] = useState<Prefill | null>(() => {
    const [jobId, resumeId, version] = [params.get("job") ?? "", params.get("resume") ?? "", params.get("version") ?? ""];
    return jobId || resumeId ? { jobId, resumeId, version: /^[1-9]\d*$/.test(version) ? version : "" } : null;
  });
  const [filter, setFilter] = useState<ApplicationStatus | "all">("all");
  const [adding, setAdding] = useState(!!prefill);
  const close = () => {
    setAdding(false);
    setPrefill(null);
    // Drop the prefill from the address, so a reload does not open the form again.
    if (params.toString()) router.replace("/applications", { scroll: false });
  };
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
      {adding && <AddDialog open initial={prefill} onClose={close} />}
    </div>
  );
}

function Row({ app }: { app: Application }) {
  const client = useQueryClient();
  /** Undo for a delete: the same record again, under a new id. */
  async function restore(a: Application) {
    try {
      await api("/applications", {
        method: "POST",
        body: { job_description_id: a.job.id, resume_id: a.resume?.id ?? null, version_number: a.version_number, status: a.status, applied_on: a.applied_on, notes: a.notes },
      });
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't bring it back.", { tone: "error" });
    }
    void client.invalidateQueries({ queryKey: ["applications"] });
  }
  const [notes, setNotes] = useState(app.notes ?? "");
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const status = STATUSES.find((s) => s.value === app.status)!;

  async function patch(body: Partial<Pick<Application, "status" | "applied_on" | "notes">>) {
    // The list is ordered by last change, so refetching after a notes save would move the row
    // being typed in to the top. Notes update the row where it is; status and date reload the list.
    const inPlace = Object.keys(body).every((k) => k === "notes");
    try {
      const r = await api<{ application: Application }>(`/applications/${app.id}`, { method: "PATCH", body });
      if (inPlace) client.setQueriesData<Application[]>({ queryKey: ["applications"] }, (list) => list?.map((a) => (a.id === r.application.id ? r.application : a)));
      return true;
    } catch (e) {
      // Gone already, such as a notes save racing its own delete: the refreshed list shows that.
      if (!(e instanceof ApiError && e.code === "not_found")) toast(e instanceof Error ? e.message : "Couldn't save that.", { tone: "error" });
      return false;
    } finally {
      if (!inPlace) void client.invalidateQueries({ queryKey: ["applications"] });
    }
  }

  // Notes save a second after typing stops, not only on blur: closing the tab fires no blur.
  // One save at a time, so an older text can never land after a newer one.
  const savedNotes = useRef(app.notes ?? "");
  const notesTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const notesQueue = useRef<Promise<unknown>>(Promise.resolve());
  function saveNotes(text: string) {
    clearTimeout(notesTimer.current);
    const before = savedNotes.current;
    if (text.trim() === before.trim()) return;
    savedNotes.current = text;
    notesQueue.current = notesQueue.current.then(() =>
      patch({ notes: text.trim() || null }).then((ok) => {
        if (!ok && savedNotes.current === text) savedNotes.current = before; // so the next blur tries again
      }),
    );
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
            // Opens the very version that was sent, which is what this list is for.
            <Link href={`/resumes/${app.resume.id}/versions${app.version_number ? `?v=${app.version_number}` : ""}`} className="block truncate hover:underline">
              {app.resume.title}
            </Link>
          ) : (
            <span className="block text-ink-3">Resume deleted</span>
          )}
          <span className="text-ink-3">
            {app.version_number ? `Version ${app.version_number} · ` : ""}Updated {timeAgo(app.updated_at)}
          </span>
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
          disabled={deleting}
          onClick={async () => {
            // Stays disabled after a delete, so a second click can't send another one before the row goes.
            setDeleting(true);
            clearTimeout(notesTimer.current); // undo keeps the notes; don't save them to a deleted record
            // The notes as typed: a blur save may still be on its way.
            const kept = { ...app, notes: notes.trim() || null };
            try {
              await api(`/applications/${app.id}`, { method: "DELETE" });
              // One click removes it, notes and all, so it can be brought back for a few seconds.
              let undone = false; // the button stays clickable while the toast fades out
              toast("Application deleted", {
                action: {
                  label: "Undo",
                  run: () => {
                    if (!undone) void restore(kept);
                    undone = true;
                  },
                },
              });
            } catch {
              setDeleting(false);
              toast("Couldn't delete it.", { tone: "error" });
            }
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
              onChange={(e) => {
                const text = e.target.value;
                setNotes(text);
                clearTimeout(notesTimer.current);
                notesTimer.current = setTimeout(() => saveNotes(text), 1_000);
              }}
              onBlur={() => saveNotes(notes)}
            />
          </motion.div>
        )}
      </AnimatePresence>
    </motion.li>
  );
}

function AddDialog({ open, onClose, initial }: { open: boolean; onClose: () => void; initial: Prefill | null }) {
  const client = useQueryClient();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api<Page<Job>>("/job-descriptions?limit=100").then((p) => p.items), enabled: open });
  const resumes = useQuery({ queryKey: ["resumes", "all-for-apps"], queryFn: () => api<Page<ResumeSummary>>("/resumes?archived=false&limit=100").then((p) => p.items), enabled: open });
  const [jobId, setJobId] = useState(initial?.jobId ?? "");
  const [newJob, setNewJob] = useState({ text: "", company: "", role_title: "" });
  const [resumeId, setResumeId] = useState(initial?.resumeId ?? "");
  const [version, setVersion] = useState(initial?.version ?? ""); // "" is the latest version
  const [status, setStatus] = useState<ApplicationStatus>("applied");
  const [appliedOn, setAppliedOn] = useState(new Date().toLocaleDateString("en-CA"));
  const [notes, setNotes] = useState("");
  const versions = useQuery({
    // Its own key: the Versions page keeps an infinite query under ["versions", id, "list"].
    queryKey: ["versions", resumeId, "options"],
    queryFn: () => api<Page<Version>>(`/resumes/${resumeId}/versions?limit=100`).then((p) => p.items),
    enabled: !!resumeId,
  });
  // "Latest" is recorded as its number: a version saved later must not change what was sent.
  const latest = versions.data ? Math.max(0, ...versions.data.map((v) => v.number)) : (resumes.data?.find((r) => r.id === resumeId)?.latest_version ?? 0);
  const pasting = (jobs.data?.length === 0 && !jobId) || jobId === "new";
  // A link can name a job, resume or version past the lists' first 100; show it rather than a different choice.
  const unlisted = {
    job: !!jobId && jobId !== "new" && !!jobs.data && !jobs.data.some((j) => j.id === jobId),
    resume: !!resumeId && !!resumes.data && !resumes.data.some((r) => r.id === resumeId),
    version: !!version && !!versions.data && !versions.data.some((v) => String(v.number) === version),
  };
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
      body: {
        job_description_id: id,
        resume_id: resumeId || null,
        version_number: !resumeId ? null : version ? Number(version) : latest || null,
        status,
        applied_on: appliedOn || null,
        notes: notes.trim() || null,
      },
    });
    void client.invalidateQueries({ queryKey: ["applications"] });
    void client.invalidateQueries({ queryKey: ["jobs"] });
    toast("Application added");
    onClose();
  });
  const fields = run.error?.fields ?? {};
  // Wait for the versions, including a refresh of cached ones, so "Latest" is saved as the real latest number.
  const ok = (pasting ? newJob.text.trim().length >= limits.jobText.min : !!jobId) && !(resumeId && !version && versions.isFetching);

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
        {(!!jobs.data?.length || (!!jobId && !pasting)) && (
          <Field label="Job" htmlFor="app-job" error={fields.job_description_id}>
            <select id="app-job" className="input" value={jobId} onChange={(e) => setJobId(e.target.value)}>
              <option value="">Choose a saved job description</option>
              {unlisted.job && <option value={jobId}>The job you came from</option>}
              {jobs.data?.map((j) => (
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
              {unlisted.resume && <option value={resumeId}>The resume you came from</option>}
              {resumes.data?.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Version" htmlFor="app-version">
            <select id="app-version" className="input" value={version} onChange={(e) => setVersion(e.target.value)} disabled={!resumeId}>
              <option value="">{!resumeId ? "Latest" : latest ? `Latest · version ${latest}` : "No saved version yet"}</option>
              {unlisted.version && <option value={version}>Version {version}</option>}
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
