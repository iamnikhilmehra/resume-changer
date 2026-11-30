"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, CircleCheck, CircleDashed, CircleDot, FileWarning, Highlighter, Pencil, Plus, Sparkles, Undo2, X } from "lucide-react";
import { useState } from "react";
import { api, ApiError, type Coverage, type Job, type Requirement, type Resume, type ResumeContent, type Suggestion, type Tailoring, type Version } from "@/lib/api";
import { childLabels, describeTarget, isSkillSection, plainText } from "@/lib/content";
import { TAILORING_STEPS, useAction } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { trackHref } from "@/components/download";
import { focusParam } from "@/components/editing";
import { Button, cx, Dialog, ErrorNote, Field, InlineText, LinkButton, Marked, NotFound, Skeleton, TaskWait, toast } from "@/components/ui";

type Decision = Suggestion["decision"];

export default function TailoringPage() {
  const { id } = useParams<{ id: string }>();
  const client = useQueryClient();
  const q = useQuery({
    queryKey: ["tailoring", id],
    queryFn: () => api<{ tailoring: Tailoring }>(`/tailorings/${id}`).then((r) => r.tailoring),
    refetchOnWindowFocus: false,
  });
  const t = q.data;
  if (q.error instanceof ApiError && q.error.code === "not_found") return <NotFound what="tailoring" />;
  if (q.error)
    return (
      <>
        <title>Review suggestions · Resume Changer</title>
        <ErrorNote error={q.error} />
      </>
    );
  if (!t)
    return (
      <div className="grid gap-8 lg:grid-cols-[340px_1fr]">
        <title>Review suggestions · Resume Changer</title>
        <Skeleton className="h-80" />
        <div className="grid gap-4">
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
        </div>
      </div>
    );
  if (t.status === "processing")
    return (
      <div className="pt-6 sm:pt-12">
        <title>Tailoring · Resume Changer</title>
        <TaskWait taskId={t.task_id} steps={TAILORING_STEPS} title="Tailoring your resume" onDone={() => setTimeout(() => void client.invalidateQueries({ queryKey: ["tailoring", id] }), 400)} />
      </div>
    );
  if (t.status === "failed") return <Failed t={t} />;
  if (t.status === "discarded")
    return (
      <div className="mx-auto max-w-md pt-16 text-center">
        <h1 className="display text-[34px]">This tailoring was discarded</h1>
        <LinkButton href={`/resumes/${t.resume_id}`} variant="primary" className="mt-6">
          Back to your resume
        </LinkButton>
      </div>
    );
  return <Review t={t} />;
}

function Failed({ t }: { t: Tailoring }) {
  const noReqs = t.error?.code === "no_requirements";
  return (
    <div className="mx-auto max-w-md pt-12 text-center">
      <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-danger-soft text-danger">
        <FileWarning className="size-6" />
      </span>
      <h1 className="display mt-6 text-[34px]">{noReqs ? "Nothing to match yet" : "Tailoring didn't finish"}</h1>
      <p className="mt-2 text-ink-2">{noReqs ? "That job description doesn't list anything to match against. Paste the full posting, including what the role asks for." : (t.error?.message ?? "Something went wrong.")}</p>
      {!noReqs && <p className="mt-2 text-[13px] text-ink-3">Work that fails on our side doesn&rsquo;t count against your monthly tailorings.</p>}
      <LinkButton href={`/resumes/${t.resume_id}/tailor`} variant="primary" className="mt-7">
        Try again
      </LinkButton>
    </div>
  );
}

function Review({ t }: { t: Tailoring }) {
  const router = useRouter();
  const client = useQueryClient();
  const job = useQuery({ queryKey: ["job", t.job_description_id], queryFn: () => api<{ job_description: Job }>(`/job-descriptions/${t.job_description_id}`).then((r) => r.job_description) });
  const base = useQuery({
    queryKey: ["versions", t.resume_id, t.base_version],
    queryFn: () => api<{ version: Version }>(`/resumes/${t.resume_id}/versions/${t.base_version}`).then((r) => r.version),
    staleTime: Infinity,
  });
  const resume = useQuery({ queryKey: ["resume-meta", t.resume_id], queryFn: () => api<{ resume: Resume }>(`/resumes/${t.resume_id}`).then((r) => r.resume) });
  const [bulk, setBulk] = useState(false);
  const [applying, setApplying] = useState(false);
  const [discarding, setDiscarding] = useState(false);
  const requirements = new Map((job.data?.requirements ?? []).map((r) => [r.id, r]));
  const content = base.data?.content ?? null;
  const readOnly = t.status !== "ready";

  async function decide(s: Suggestion, decision: Decision, edited_text: string | null = null) {
    const key = ["tailoring", t.id];
    client.setQueryData<Tailoring>(key, (old) => old && { ...old, suggestions: old.suggestions.map((x) => (x.id === s.id ? { ...x, decision, edited_text } : x)) });
    try {
      const r = await api<{ suggestion: Suggestion }>(`/tailorings/${t.id}/suggestions/${s.id}`, {
        method: "PATCH",
        body: decision === "edited" ? { decision, edited_text } : { decision },
      });
      client.setQueryData<Tailoring>(key, (old) => old && { ...old, suggestions: old.suggestions.map((x) => (x.id === s.id ? r.suggestion : x)) });
    } catch (e) {
      // Roll back this suggestion only; decisions confirmed meanwhile on others stay.
      client.setQueryData<Tailoring>(key, (old) => old && { ...old, suggestions: old.suggestions.map((x) => (x.id === s.id ? s : x)) });
      toast(e instanceof Error ? e.message : "Couldn't save that decision.", { tone: "error" });
      if (e instanceof ApiError && e.code === "wrong_state") void client.invalidateQueries({ queryKey: key });
      throw e;
    }
  }

  const counts = { pending: 0, accepted: 0, rejected: 0 };
  for (const s of t.suggestions) counts[s.decision === "edited" ? "accepted" : s.decision]++;
  const unflaggedPending = t.suggestions.filter((s) => s.decision === "pending" && !s.flags.length).length;
  const flaggedPending = t.suggestions.filter((s) => s.decision === "pending" && s.flags.length).length;
  const jobName = job.data ? [job.data.role_title, job.data.company].filter(Boolean).join(" at ") : "";

  return (
    <div>
      <title>Review suggestions · Resume Changer</title>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <Link href={`/resumes/${t.resume_id}`} className="text-[13px] text-ink-2 hover:text-ink">
            ← {resume.data?.title ?? "Your resume"}
          </Link>
          <h1 className="display mt-1 text-[38px] sm:text-[44px]">Review suggestions</h1>
          {jobName && <p className="mt-1 text-ink-2">For {jobName}</p>}
        </div>
        {!readOnly && (
          <Button variant="ghost" onClick={() => setDiscarding(true)}>
            Discard
          </Button>
        )}
      </div>

      {t.status === "applied" && t.result_resume_id && (
        <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="card mt-6 flex flex-wrap items-center gap-4 p-5">
          <CircleCheck className="size-6 text-covered" />
          <p className="flex-1">Applied. Your tailored copy is ready, and the original resume is unchanged.</p>
          <LinkButton href={trackHref({ jobId: t.job_description_id, resumeId: t.result_resume_id })}>Track this application</LinkButton>
          <LinkButton href={`/resumes/${t.result_resume_id}`} variant="primary">
            Open tailored copy <ArrowRight className="size-4" />
          </LinkButton>
        </motion.div>
      )}

      <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-8 lg:grid-cols-[minmax(300px,360px)_minmax(0,1fr)]">
        <aside className="grid gap-5 lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)] lg:overflow-y-auto lg:pb-6" aria-label="Requirements">
          {t.coverage && <CoverageCard coverage={t.coverage} requirements={requirements} content={content} resumeId={t.resume_id} />}
          {t.gaps.length > 0 && (
            <div className="card p-5">
              <h2 className="text-[15px] font-semibold">Nothing in your resume shows these yet</h2>
              <ul className="mt-3 grid gap-3">
                {t.gaps.map((g) => (
                  <li key={g.requirement_id} className="text-[14px]">
                    <p className="text-ink-2">{g.question}</p>
                    <Link href={`/resumes/${t.resume_id}`} className="mt-1 inline-flex items-center gap-1 font-semibold hover:underline">
                      Add it in the editor <ArrowRight className="size-3.5" />
                    </Link>
                  </li>
                ))}
              </ul>
              <p className="mt-4 text-[12px] text-ink-3">Edits you make now go into your resume, not into this tailoring. Start a new tailoring afterwards to include them.</p>
            </div>
          )}
        </aside>

        <div className="min-w-0">
          {t.suggestions.length === 0 ? (
            <div className="card p-8 text-center text-ink-2">No edits to suggest: your resume already reads well for this job.</div>
          ) : (
            <motion.ul layout className="grid gap-4" aria-label="Suggestions">
              {t.suggestions.map((s) => (
                <SuggestionCard key={s.id} s={s} content={content} requirements={requirements} readOnly={readOnly} onDecide={decide} />
              ))}
            </motion.ul>
          )}
        </div>
      </div>

      {!readOnly && t.suggestions.length > 0 && (
        <div className="pointer-events-none fixed inset-x-0 bottom-5 z-30 flex justify-center px-4">
          <motion.div initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} className="frost-white pointer-events-auto flex flex-wrap items-center gap-2 rounded-full p-1.5 pl-5 shadow-float">
            <span className="pr-2 text-[13px] tabular-nums text-ink-2">
              <b className="text-ink">{counts.accepted}</b> accepted · <b className="text-ink">{counts.rejected}</b> rejected · <b className="text-ink">{counts.pending}</b> to decide
            </span>
            <Button size="sm" onClick={() => setBulk(true)} disabled={!unflaggedPending}>
              Accept all without flags
            </Button>
            <Button size="sm" variant="primary" onClick={() => setApplying(true)}>
              Apply
            </Button>
          </motion.div>
        </div>
      )}

      <BulkDialog open={bulk} onClose={() => setBulk(false)} t={t} unflagged={unflaggedPending} flagged={flaggedPending} />
      <ApplyDialog open={applying} onClose={() => setApplying(false)} t={t} pending={counts.pending} accepted={counts.accepted} defaultTitle={`${resume.data?.title ?? "Resume"} · ${job.data?.company ?? job.data?.role_title ?? "tailored"}`} />
      <Dialog
        open={discarding}
        onClose={() => setDiscarding(false)}
        title="Discard these suggestions?"
        description="Your resume stays as it is. This tailoring still counts toward this month."
        footer={
          <>
            <Button onClick={() => setDiscarding(false)}>Keep reviewing</Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await api(`/tailorings/${t.id}/discard`, { method: "POST" });
                  router.push(`/resumes/${t.resume_id}`);
                } catch (e) {
                  toast(e instanceof Error ? e.message : "Couldn't discard it.", { tone: "error" });
                }
              }}
            >
              Discard
            </Button>
          </>
        }
      />
    </div>
  );
}

const STATUS = {
  covered: { icon: CircleCheck, cls: "text-covered", label: "Covered" },
  partial: { icon: CircleDot, cls: "text-partial", label: "Partly covered" },
  missing: { icon: CircleDashed, cls: "text-ink-3", label: "Not covered" },
};

/** Coverage is a count of requirements, never a percentage or a score. */
function CoverageCard({ coverage, requirements, content, resumeId }: { coverage: Coverage; requirements: Map<string, Requirement>; content: ResumeContent | null; resumeId: string }) {
  return (
    <div className="card p-5">
      <div className="flex items-baseline gap-2">
        <span className="display text-[52px] tabular-nums leading-none">{coverage.covered}</span>
        <span className="text-ink-2">
          of {coverage.total} requirements covered
        </span>
      </div>
      <div className="mt-4 flex gap-1" aria-hidden>
        {coverage.items.map((i) => (
          <motion.span
            key={i.requirement_id}
            initial={{ scaleX: 0 }}
            animate={{ scaleX: 1 }}
            className={cx("h-1.5 flex-1 origin-left rounded-full", i.status === "covered" ? "bg-covered" : i.status === "partial" ? "bg-partial" : "bg-rule-strong")}
          />
        ))}
      </div>
      <ul className="mt-5 grid gap-4">
        {coverage.items.map((i) => {
          const r = requirements.get(i.requirement_id);
          const s = STATUS[i.status];
          return (
            <li key={i.requirement_id} className="flex gap-3 text-[14px]">
              <s.icon className={cx("mt-0.5 size-4 shrink-0", s.cls)} aria-label={s.label} />
              <div className="min-w-0">
                <p>
                  {r?.text ?? "Requirement"}
                  {r?.kind === "nice" && <span className="ml-1.5 rounded-full bg-desk px-1.5 py-px text-[11px] text-ink-3">nice to have</span>}
                </p>
                {i.note && <p className="mt-0.5 text-[13px] text-ink-3">{i.note}</p>}
                {i.evidence.map((e, n) => (
                  <Link key={n} href={`/resumes/${resumeId}?focus=${focusParam(e)}`} className="mt-1 line-clamp-2 block border-l-2 border-rule pl-2.5 text-[13px] text-ink-2 hover:border-ink hover:text-ink">
                    {describeTarget(content, e) || "See it in your resume"}
                  </Link>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

const TYPE_LABEL: Record<Suggestion["type"], string> = { rewrite: "Rewrite", reorder: "Reorder", hide: "Hide", add_skill: "Add a skill" };

function where(content: ResumeContent | null, s: Suggestion) {
  if (!content) return "";
  const section = content.sections.find((x) => x.id === s.target.section_id);
  if (!section) return "";
  const entry = "entries" in section ? section.entries.find((e) => e.id === s.target.entry_id) : null;
  return [section.title, entry && [entry.title, entry.organization].filter(Boolean).join(", ")].filter(Boolean).join(" · ");
}

function SuggestionCard({
  s,
  content,
  requirements,
  readOnly,
  onDecide,
}: {
  s: Suggestion;
  content: ResumeContent | null;
  requirements: Map<string, Requirement>;
  readOnly: boolean;
  onDecide: (s: Suggestion, d: Decision, text?: string | null) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  // Saving the suggested text untouched as "my version" would skip the flag's own click (rule 2).
  // Spacing is compared the way the backend stores text (runs of whitespace collapse), so an added space doesn't count.
  const oneSpace = (t: string) => t.replace(/\s+/g, " ").trim();
  const stillSuggested = (s.type === "rewrite" || s.type === "add_skill") && s.flags.length > 0 && oneSpace(text) === oneSpace(plainText(s.after));
  const decided = s.decision !== "pending";
  const accepted = s.decision === "accepted" || s.decision === "edited";
  const editable = s.type === "rewrite" || s.type === "add_skill";
  const flagWords = s.flags.map((f) => f.text);
  const max = s.type === "add_skill" ? limits.skillLength : s.target.field === "text" && !s.target.bullet_id ? limits.summaryText : limits.bulletText;

  const set = (d: Decision, t: string | null = null) => onDecide(s, d, t).then(() => true, () => false);

  return (
    <motion.li layout="position" className={cx("card relative overflow-hidden transition-opacity", s.decision === "rejected" && "opacity-60")}>
      <AnimatePresence>
        {accepted && <motion.span initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} exit={{ scaleY: 0 }} className="absolute inset-y-0 left-0 w-1 origin-top bg-covered" aria-hidden />}
      </AnimatePresence>
      <div className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px]">
          <span className="font-semibold uppercase tracking-[0.08em] text-ink-2">{TYPE_LABEL[s.type]}</span>
          {where(content, s) && <span className="text-ink-3">· {where(content, s)}</span>}
          <span className="ml-auto flex flex-wrap gap-1">
            {s.requirement_ids.map((rid) => {
              const r = requirements.get(rid);
              return r ? (
                <span key={rid} className="max-w-[220px] truncate rounded-full bg-pencil-soft px-2 py-0.5 text-[#1a3bb8]" title={r.text}>
                  {r.text}
                </span>
              ) : null;
            })}
          </span>
        </div>

        <div className="mt-3 text-[15px] leading-relaxed">
          {s.type === "rewrite" && (
            <>
              <p className="del">{plainText(s.before)}</p>
              <p className="mt-1.5">
                {s.decision === "edited" && s.edited_text ? (
                  <span className="ins">{s.edited_text}</span>
                ) : (
                  <span className="ins">
                    <InlineText text={s.after} marks={flagWords} />
                  </span>
                )}
              </p>
            </>
          )}
          {s.type === "hide" && (
            <p>
              <span className="del">{describeTarget(content, s.target) || "This item"}</span>
              <span className="ml-2 text-[13px] text-ink-3">Hide from the PDF; it stays in your resume.</span>
            </p>
          )}
          {s.type === "add_skill" && <AddSkill content={content} s={s} words={flagWords} />}
          {s.type === "reorder" && <Reorder content={content} before={s.before} after={s.after} />}
        </div>

        <p className="mt-3 text-[14px] text-ink-2">{s.reason}</p>

        {/* Text the person wrote is theirs, so its flags no longer apply. */}
        {s.decision !== "edited" && s.flags.map((f) => (
          <div key={f.code + f.text} className="mt-3 flex gap-2.5 rounded-xl bg-[rgb(255_228_94/0.24)] px-3.5 py-2.5 text-[13px] text-marker-ink">
            <Highlighter className="mt-0.5 size-3.5 shrink-0" />
            <span>{f.message}</span>
          </div>
        ))}

        <AnimatePresence initial={false}>
          {editing && (
            <motion.form
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              className="overflow-hidden"
              onSubmit={(e) => {
                e.preventDefault();
                if (!text.trim() || stillSuggested) return;
                void set("edited", text.trim()).then((ok) => ok && setEditing(false));
              }}
            >
              <Field
                label="Your version"
                htmlFor={`edit-${s.id}`}
                className="pt-4"
                hint={
                  stillSuggested
                    ? "This is still the suggested text, flagged above. Change it to make it yours, or use “Accept, it’s true”."
                    : "Text you write is yours, so it isn't flagged."
                }
              >
                {s.type === "add_skill" ? (
                  <input id={`edit-${s.id}`} className="input" autoFocus value={text} maxLength={max} onChange={(e) => setText(e.target.value)} />
                ) : (
                  <textarea id={`edit-${s.id}`} className="input" autoFocus rows={2} value={text} maxLength={max} onChange={(e) => setText(e.target.value)} />
                )}
              </Field>
              <div className="mt-3 flex gap-2">
                <Button type="submit" variant="primary" size="sm" disabled={!text.trim() || stillSuggested}>
                  Use my version
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
              </div>
            </motion.form>
          )}
        </AnimatePresence>
      </div>

      {!readOnly && !editing && (
        <div className="flex items-center gap-1 border-t border-rule px-3 py-2">
          {decided ? (
            <>
              <span className={cx("flex items-center gap-1.5 px-2 text-[13px] font-semibold", accepted ? "text-covered" : "text-ink-2")}>
                {accepted ? <Check className="size-4" /> : <X className="size-4" />}
                {s.decision === "edited" ? "Accepted with your edit" : accepted ? "Accepted" : "Rejected"}
              </span>
              <Button size="sm" variant="ghost" className="ml-auto" onClick={() => void set("pending")}>
                <Undo2 className="size-3.5" /> Undo
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" variant={s.flags.length ? "secondary" : "primary"} onClick={() => void set("accepted")}>
                <Check className="size-4" /> {s.flags.length ? "Accept, it's true" : "Accept"}
              </Button>
              {editable && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setText(s.edited_text ?? plainText(s.after));
                    setEditing(true);
                  }}
                >
                  <Pencil className="size-3.5" /> Edit
                </Button>
              )}
              <Button size="sm" variant="ghost" onClick={() => void set("rejected")}>
                <X className="size-4" /> Reject
              </Button>
            </>
          )}
        </div>
      )}
    </motion.li>
  );
}

function AddSkill({ content, s, words }: { content: ResumeContent | null; s: Extract<Suggestion, { type: "add_skill" }>; words: string[] }) {
  const section = content?.sections.find((x) => x.id === s.target.section_id);
  const group = section && isSkillSection(section) ? section.groups.find((g) => g.id === s.target.group_id) : null;
  const value = s.decision === "edited" && s.edited_text ? s.edited_text : s.after;
  return (
    <div>
      {group?.name && <span className="mr-2 text-[13px] font-medium text-ink-2">{group.name}</span>}
      <span className="inline-flex flex-wrap items-center gap-1.5 align-middle">
        {group?.skills.map((k) => (
          <span key={k} className="rounded-full bg-desk px-2.5 py-0.5 text-[13px] text-ink-2">
            {k}
          </span>
        ))}
        <motion.span initial={{ scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[13px] font-medium text-pencil ring-1 ring-pencil">
          <Plus className="size-3" />
          <Marked text={value} words={words} />
        </motion.span>
      </span>
    </div>
  );
}

function Reorder({ content, before, after }: { content: ResumeContent | null; before: string[]; after: string[] }) {
  const labels = childLabels(content);
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {[
        { title: "Now", ids: before },
        { title: "Suggested", ids: after },
      ].map((col) => (
        <div key={col.title}>
          <p className="mb-1.5 text-[12px] font-medium text-ink-3">{col.title}</p>
          <ol className="grid gap-1">
            {col.ids.map((cid, i) => {
              const moved = col.title === "Suggested" && before.indexOf(cid) !== i;
              return (
                <li key={cid} className={cx("flex gap-2 rounded-lg px-2.5 py-1.5 text-[14px]", moved ? "bg-pencil-soft" : "bg-desk/70")}>
                  <span className="tabular-nums text-ink-3">{i + 1}</span>
                  <span className="line-clamp-2">{labels[cid] ?? "Item"}</span>
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </div>
  );
}

function BulkDialog({ open, onClose, t, unflagged, flagged }: { open: boolean; onClose: () => void; t: Tailoring; unflagged: number; flagged: number }) {
  const client = useQueryClient();
  const run = useAction(async () => {
    const r = await api<{ tailoring: Tailoring }>(`/tailorings/${t.id}/accept-unflagged`, { method: "POST" });
    client.setQueryData(["tailoring", t.id], r.tailoring);
    toast(`Accepted ${unflagged} ${unflagged === 1 ? "suggestion" : "suggestions"}`);
    onClose();
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Accept ${unflagged} ${unflagged === 1 ? "suggestion" : "suggestions"}?`}
      description={
        flagged
          ? `${flagged} flagged ${flagged === 1 ? "suggestion stays" : "suggestions stay"} for you to decide one by one, because ${flagged === 1 ? "it adds" : "they add"} something that wasn't in your resume.`
          : "These have no flags: they only use what's already in your resume."
      }
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={run.busy} onClick={() => void run.run()}>
            Accept {unflagged}
          </Button>
        </>
      }
    >
      {run.error && <ErrorNote error={run.error} />}
    </Dialog>
  );
}

function ApplyDialog({ open, onClose, t, pending, accepted, defaultTitle }: { open: boolean; onClose: () => void; t: Tailoring; pending: number; accepted: number; defaultTitle: string }) {
  const router = useRouter();
  const [title, setTitle] = useState<string | null>(null);
  const value = title ?? defaultTitle.slice(0, limits.resumeTitle.max);
  const run = useAction(async () => {
    const r = await api<{ resume: Resume }>(`/tailorings/${t.id}/apply`, { method: "POST", body: { title: value.trim() } });
    router.push(`/resumes/${r.resume.id}`);
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Make the tailored copy"
      description={`Creates a new resume with your ${accepted} accepted ${accepted === 1 ? "change" : "changes"}. Your original stays exactly as it is.`}
      footer={
        <>
          <Button onClick={onClose}>Keep reviewing</Button>
          <Button variant="primary" loading={run.busy} disabled={!value.trim()} onClick={() => void run.run()}>
            <Sparkles className="size-4" /> Make tailored copy
          </Button>
        </>
      }
    >
      {pending > 0 && (
        <p className="mb-4 rounded-xl bg-desk px-4 py-3 text-[14px] text-ink-2">
          {pending} {pending === 1 ? "suggestion is" : "suggestions are"} still undecided and will count as rejected.
        </p>
      )}
      <Field label="Name the copy" htmlFor="apply-title" error={run.error?.fields.title}>
        <input id="apply-title" className="input" value={value} maxLength={limits.resumeTitle.max} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      {run.error && !run.error.fields.title && <ErrorNote error={run.error} className="mt-3" />}
    </Dialog>
  );
}
