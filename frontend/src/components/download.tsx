import { useState } from "react";
import { Briefcase, Download, ExternalLink, FileText, TriangleAlert } from "lucide-react";
import { api, ApiError, type ExportFile, type ExportFormat, type Task, type Version } from "@/lib/api";
import { useTask } from "@/lib/hooks";
import { Button, Dialog, ErrorNote, LinkButton, Spinner } from "./ui";

/** Opens the application tracker's form with the job, resume and version already chosen. */
export function trackHref({ jobId, resumeId, version }: { jobId?: string | null; resumeId: string; version?: number }) {
  const q = new URLSearchParams({ resume: resumeId });
  if (jobId) q.set("job", jobId);
  if (version) q.set("version", String(version));
  return `/applications?${q}`;
}

const FORMAT_LABEL: Record<ExportFormat, { name: string; hint: string }> = {
  pdf: { name: "PDF", hint: "Best for applying online" },
  docx: { name: "Word", hint: "Edit it yourself later" },
  tex: { name: "LaTeX", hint: "For Overleaf" },
};

/**
 * Downloads always come from a saved version. With unsaved changes, `prepare` saves a version
 * first. Warnings are shown before the download button appears.
 */
export function DownloadDialog({
  open,
  onClose,
  resumeId,
  jobId,
  version,
  prepare,
  loadError,
}: {
  open: boolean;
  onClose: () => void;
  resumeId: string;
  /** The job a tailored copy was made for, so the tracker can name it. */
  jobId?: string | null;
  version: Version | null;
  prepare?: () => Promise<Version>;
  loadError?: unknown;
}) {
  const [saved, setSaved] = useState<Version | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [task, setTask] = useState<Task | null>(null);
  const [format, setFormat] = useState<ExportFormat | null>(null);
  const [error, setError] = useState<unknown>(null);
  const { data: polled } = useTask(task?.id, task ?? undefined);
  const current = saved ?? (prepare ? null : version);
  const file = polled?.status === "succeeded" && polled.result?.kind === "export" ? (polled.result.file as ExportFile) : null;
  const failed = polled?.status === "failed" ? polled.error : null;

  // Start fresh each time the dialog closes.
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (!open) {
      setSaved(null);
      setTask(null);
      setFormat(null);
      setError(null);
    }
  }

  async function save() {
    setPreparing(true);
    setError(null);
    try {
      setSaved(await prepare!());
    } catch (e) {
      setError(e);
    } finally {
      setPreparing(false);
    }
  }

  async function make(f: ExportFormat) {
    if (!current) return;
    setFormat(f);
    setError(null);
    try {
      const r = await api<{ task: Task }>(`/resumes/${resumeId}/versions/${current.number}/exports`, { method: "POST", body: { format: f } });
      setTask(r.task);
    } catch (e) {
      setError(e);
      setFormat(null);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Download" description={current ? `Version ${current.number}` : undefined}>
      {!current && !prepare ? (
        loadError ? (
          <ErrorNote error={loadError} />
        ) : (
          <div className="flex items-center gap-3 py-4 text-ink-2">
            <Spinner className="size-5" /> Loading your latest version…
          </div>
        )
      ) : !current ? (
        <div className="grid gap-4">
          <p className="text-ink-2">Your latest changes aren&rsquo;t in a version yet. Downloads always come from a saved version, so save one first.</p>
          <Button variant="primary" onClick={save} loading={preparing} className="justify-self-start">
            Save version and continue
          </Button>
        </div>
      ) : !format ? (
        <div className="grid gap-2 sm:grid-cols-2">
          {current.available_formats.map((f) => (
            <button key={f} type="button" onClick={() => make(f)} className="card flex items-center gap-3 p-4 text-left transition-transform hover:-translate-y-0.5 active:scale-[0.98]">
              <span className="grid size-10 place-items-center rounded-xl bg-desk">
                <FileText className="size-5 text-ink-2" />
              </span>
              <span>
                <span className="block font-semibold">{FORMAT_LABEL[f].name}</span>
                <span className="block text-[13px] text-ink-3">{FORMAT_LABEL[f].hint}</span>
              </span>
            </button>
          ))}
        </div>
      ) : file ? (
        <div className="grid gap-4">
          <div className="flex items-center gap-3 rounded-2xl bg-desk px-4 py-3">
            <FileText className="size-5 shrink-0 text-ink-2" />
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{file.filename}</div>
              {file.page_count !== null && (
                <div className="text-[13px] text-ink-3">
                  {file.page_count} {file.page_count === 1 ? "page" : "pages"}
                </div>
              )}
            </div>
          </div>
          {file.warnings.length > 0 && (
            <div className="grid gap-2">
              {file.warnings.map((w) => (
                <div key={w.code} className="flex gap-3 rounded-2xl bg-[rgb(255_228_94/0.24)] px-4 py-3 text-[14px] text-marker-ink">
                  <TriangleAlert className="mt-0.5 size-4 shrink-0" />
                  {w.message}
                </div>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <a
              href={`${file.url}?download=1`}
              className="btn btn-primary"
              download={file.filename}
              onClick={(e) => {
                // Links expire; past that, make a fresh file instead.
                if (Date.parse(file.expires_at) < Date.now()) {
                  e.preventDefault();
                  void make(file.format);
                }
              }}
            >
              <Download className="size-4" /> Download {FORMAT_LABEL[file.format].name}
            </a>
            {file.format === "pdf" && (
              <a href={file.url} target="_blank" rel="noopener noreferrer" className="btn btn-secondary">
                <ExternalLink className="size-4" /> Open
              </a>
            )}
            {/* Sending it somewhere? Record which version went where. */}
            <LinkButton href={trackHref({ jobId, resumeId, version: current.number })} variant="ghost">
              <Briefcase className="size-4" /> Track this application
            </LinkButton>
          </div>
        </div>
      ) : failed ? (
        <div className="grid gap-4">
          <ErrorNote error={new ApiError(0, failed.code, failed.message, failed.request_id)} />
          <Button onClick={() => setFormat(null)} className="justify-self-start">
            Choose another format
          </Button>
        </div>
      ) : (
        <div className="flex items-center gap-3 py-4 text-ink-2">
          <Spinner className="size-5 text-pencil" /> Making your {FORMAT_LABEL[format].name} file…
        </div>
      )}
      {error !== null && <ErrorNote error={error} className="mt-4" />}
    </Dialog>
  );
}
