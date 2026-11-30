"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Download, ExternalLink, GitCompareArrows, RotateCcw } from "lucide-react";
import { Suspense, useState } from "react";
import { api, ApiError, type Page, type Resume, type Task, type Version } from "@/lib/api";
import { diffContent } from "@/lib/content";
import { formatDate, timeAgo, useAction, useTask } from "@/lib/hooks";
import { DownloadDialog } from "@/components/download";
import { ResumeSheet } from "@/components/resume-form";
import { Button, cx, Dialog, ErrorNote, NotFound, PageHeader, Skeleton, Spinner, toast } from "@/components/ui";

const ORIGIN: Record<string, string> = {
  import: "From your upload",
  manual: "Saved by you",
  tailoring: "Made by tailoring",
  restore: "Restored",
};

export default function VersionsPage() {
  return (
    <Suspense>
      <Versions />
    </Suspense>
  );
}

function Versions() {
  const { id } = useParams<{ id: string }>();
  // ?v=3 opens version 3, such as the one the application tracker says was sent.
  const v = useSearchParams().get("v") ?? "";
  const wanted = /^[1-9]\d*$/.test(v) ? Number(v) : null;
  const resume = useQuery({ queryKey: ["resume-meta", id], queryFn: () => api<{ resume: Resume }>(`/resumes/${id}`).then((r) => r.resume) });
  const versions = useInfiniteQuery({
    queryKey: ["versions", id, "list"],
    queryFn: ({ pageParam }) => api<Page<Version>>(`/resumes/${id}/versions?limit=100${pageParam ? `&cursor=${pageParam}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (p) => p.next_cursor ?? undefined,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const [compare, setCompare] = useState<number[]>([]);
  const items = versions.data?.pages.flatMap((p) => p.items) ?? [];
  // Versions run from 1 to the latest and are never removed, so any number in that range exists,
  // even one past the first page of the list.
  const latest = items[0]?.number ?? null;
  const active = selected ?? (latest && wanted && wanted <= latest ? wanted : latest);

  if (resume.error instanceof ApiError && resume.error.code === "not_found") return <NotFound what="resume" />;

  return (
    <div>
      <title>Versions · Resume Changer</title>
      <PageHeader title="Versions" eyebrow={<Link href={`/resumes/${id}`} className="hover:text-ink">← {resume.data?.title ?? "Back to the editor"}</Link>} />
      <p className="mt-2 max-w-xl text-ink-2">Every saved version is kept and never changes. Open one to read it, compare two, or bring one back.</p>
      {versions.error && <ErrorNote error={versions.error} className="mt-6" />}

      <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-8 lg:grid-cols-[minmax(280px,360px)_minmax(0,1fr)]">
        <ol className="relative grid gap-1 lg:sticky lg:top-20" aria-label="Version history">
          <span aria-hidden className="absolute bottom-4 left-[19px] top-4 w-px bg-rule-strong" />
          {versions.isPending &&
            [0, 1, 2].map((i) => (
              <li key={i}>
                <Skeleton className="h-16" />
              </li>
            ))}
          {items.map((v) => {
            const on = v.number === active;
            const picked = compare.includes(v.number);
            return (
              <li key={v.number} className="relative">
                <button
                  type="button"
                  onClick={() => setSelected(v.number)}
                  className={cx("relative flex w-full items-start gap-4 rounded-2xl p-3 text-left transition-colors", on ? "bg-sheet shadow-card" : "hover:bg-[rgb(21_23_28/0.035)]")}
                  aria-current={on || undefined}
                >
                  {/* Version numbers are a real sequence, so they are the marker. */}
                  <span className={cx("relative z-10 grid size-[30px] shrink-0 place-items-center rounded-full text-[12px] font-semibold tabular-nums ring-4 ring-desk", on ? "bg-ink text-white" : "bg-sheet text-ink shadow-card")}>
                    {v.number}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{v.note ?? ORIGIN[v.origin] ?? "Saved"}</span>
                    <span className="block text-[13px] text-ink-3">
                      {v.note ? `${ORIGIN[v.origin]} · ` : ""}
                      {timeAgo(v.created_at)}
                      {v.page_count ? ` · ${v.page_count} ${v.page_count === 1 ? "page" : "pages"}` : ""}
                    </span>
                  </span>
                </button>
                <label className="absolute right-3 top-3.5 flex items-center gap-1.5 text-[12px] text-ink-3" title="Pick two to compare">
                  <input
                    type="checkbox"
                    className="size-3.5 accent-[var(--ink)]"
                    checked={picked}
                    aria-label={`Compare version ${v.number}`}
                    onChange={() => setCompare((c) => (picked ? c.filter((n) => n !== v.number) : [...c.slice(-1), v.number]))}
                  />
                </label>
              </li>
            );
          })}
          {versions.hasNextPage && (
            <li>
              <Button size="sm" variant="ghost" onClick={() => void versions.fetchNextPage()} loading={versions.isFetchingNextPage}>
                Show older versions
              </Button>
            </li>
          )}
        </ol>

        <div className="min-w-0">
          <AnimatePresence mode="wait">
            {compare.length === 2 ? (
              <motion.div key="compare" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
                <Compare resumeId={id} a={Math.min(...compare)} b={Math.max(...compare)} onClose={() => setCompare([])} />
              </motion.div>
            ) : active !== null ? (
              <motion.div key={active} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
                <VersionView resumeId={id} jobId={resume.data?.job?.id} number={active} isLatest={active === items[0]?.number} />
              </motion.div>
            ) : null}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}

function useVersion(resumeId: string, number: number) {
  return useQuery({
    queryKey: ["versions", resumeId, number],
    queryFn: () => api<{ version: Version }>(`/resumes/${resumeId}/versions/${number}`).then((r) => r.version),
    staleTime: Infinity,
  });
}

function VersionView({ resumeId, jobId, number, isLatest }: { resumeId: string; jobId?: string; number: number; isLatest: boolean }) {
  const router = useRouter();
  const { data: v, error } = useVersion(resumeId, number);
  const [restoring, setRestoring] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [pdfTask, setPdfTask] = useState<Task | null>(null);
  const { data: pdf } = useTask(pdfTask?.id, pdfTask ?? undefined);
  const restore = useAction(async () => {
    await api(`/resumes/${resumeId}/versions/${number}/restore`, { method: "POST" });
    toast(`Version ${number} restored`);
    router.push(`/resumes/${resumeId}`);
  });
  // The guide: to show an older version as a PDF, export it and open the file, asking each time.
  const openPdf = useAction(async () => {
    const r = await api<{ task: Task }>(`/resumes/${resumeId}/versions/${number}/exports`, { method: "POST", body: { format: "pdf" } });
    setPdfTask(r.task);
  });
  const pdfUrl = pdf?.status === "succeeded" && pdf.result?.kind === "export" ? pdf.result.file.url : null;

  if (error) return <ErrorNote error={error} />;
  if (!v) return <Skeleton className="aspect-[1/1.294] max-w-2xl" />;
  return (
    <div className="max-w-3xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="display text-[28px]">Version {v.number}</h2>
          <p className="text-[13px] text-ink-3">
            {ORIGIN[v.origin]} · {formatDate(v.created_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {v.available_formats.includes("pdf") &&
            (pdfUrl ? (
              <a href={pdfUrl} target="_blank" rel="noopener noreferrer" className="btn btn-secondary">
                <ExternalLink className="size-4" /> Open PDF
              </a>
            ) : (
              <Button onClick={() => void openPdf.run()} loading={openPdf.busy || (!!pdfTask && pdf?.status !== "failed")}>
                Make PDF
              </Button>
            ))}
          <Button onClick={() => setDownloading(true)}>
            <Download className="size-4" /> Download
          </Button>
          {!isLatest && (
            <Button variant="primary" onClick={() => setRestoring(true)}>
              <RotateCcw className="size-4" /> Restore
            </Button>
          )}
        </div>
      </div>
      {pdf?.status === "failed" && pdf.error && <ErrorNote error={new ApiError(0, pdf.error.code, pdf.error.message, pdf.error.request_id)} className="mb-4" />}
      {v.content && <ResumeSheet content={v.content} />}
      <Dialog
        open={restoring}
        onClose={() => setRestoring(false)}
        title={`Restore version ${number}?`}
        description="The editor will show this version. Anything not yet saved as a version is saved as one first, so nothing is lost."
        footer={
          <>
            <Button onClick={() => setRestoring(false)}>Cancel</Button>
            <Button variant="primary" loading={restore.busy} onClick={() => void restore.run()}>
              Restore version {number}
            </Button>
          </>
        }
      >
        {restore.error && <ErrorNote error={restore.error} />}
      </Dialog>
      <DownloadDialog open={downloading} onClose={() => setDownloading(false)} resumeId={resumeId} jobId={jobId} version={v} />
    </div>
  );
}

function Compare({ resumeId, a, b, onClose }: { resumeId: string; a: number; b: number; onClose: () => void }) {
  const older = useVersion(resumeId, a);
  const newer = useVersion(resumeId, b);
  if (!older.data?.content || !newer.data?.content)
    return (
      <div className="flex items-center gap-3 text-ink-2">
        <Spinner /> Comparing…
      </div>
    );
  const changes = diffContent(older.data.content, newer.data.content);
  return (
    <div className="max-w-3xl">
      <div className="mb-5 flex items-center justify-between gap-3">
        <h2 className="display flex items-center gap-3 text-[28px]">
          <GitCompareArrows className="size-6 text-ink-3" /> Version {a} → {b}
        </h2>
        <Button size="sm" variant="ghost" onClick={onClose}>
          Done comparing
        </Button>
      </div>
      {changes.length === 0 ? (
        <p className="card p-6 text-ink-2">These two versions have the same content.</p>
      ) : (
        <ul className="card divide-y divide-rule">
          {changes.map((c) => (
            <li key={c.id + c.kind} className="grid gap-1 px-6 py-4">
              <span className="text-[12px] font-medium text-ink-3">
                {c.kind === "added" ? "Added" : c.kind === "removed" ? "Removed" : "Changed"} · {c.where}
              </span>
              {c.before && <span className="del text-[14px]">{c.before}</span>}
              {c.after && <span className="ins text-[14px]">{c.after}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
