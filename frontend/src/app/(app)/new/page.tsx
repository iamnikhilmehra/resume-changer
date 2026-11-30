"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { motion } from "motion/react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FilePlus2, PenLine, Upload, Zap } from "lucide-react";
import { useRef, useState } from "react";
import { api, ApiError, forgetKey, idempotencyKey, upload, type Resume } from "@/lib/api";
import { formatDate, useAction, useMe, useTemplates } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, cx, Dialog, ErrorNote, Field, PageHeader } from "@/components/ui";
import { TemplatePicker } from "@/components/templates";

const ACCEPT = ".docx,.doc,.pdf,.tex,.zip";

export default function NewResumePage() {
  const router = useRouter();
  const client = useQueryClient();
  const { data: me } = useMe();
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [blank, setBlank] = useState(false);
  const left = me ? me.usage.imports.limit - me.usage.imports.used : null;
  const outOfUploads = left !== null && left <= 0;

  async function send(f: File) {
    setError(null);
    setFile(f);
    if (f.size > limits.uploadBytes) {
      setError(new ApiError(413, "file_too_large", `This file is ${(f.size / 1024 / 1024).toFixed(1)} MB. Files can be up to ${limits.uploadBytes / 1024 / 1024} MB.`));
      return;
    }
    const action = `upload:${f.name}:${f.size}:${f.lastModified}`;
    setProgress(0);
    try {
      const r = await upload(f, idempotencyKey(action), setProgress);
      forgetKey(action);
      void client.invalidateQueries({ queryKey: ["me"] });
      router.push(`/imports/${r.import_id}`);
    } catch (e) {
      setProgress(null);
      setError(e);
    }
  }

  const uploading = progress !== null;
  return (
    <div className="mx-auto max-w-4xl">
      <title>New resume · Resume Changer</title>
      <PageHeader title="Start a resume" eyebrow={<Link href="/dashboard" className="hover:text-ink">← Your resumes</Link>} />

      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className={cx(
          "card relative mt-8 grid place-items-center overflow-hidden px-6 py-14 text-center transition-shadow sm:py-20",
          drag && "ring-2 ring-pencil ring-offset-4 ring-offset-desk",
          outOfUploads && "opacity-60",
        )}
        onDragOver={(e) => {
          e.preventDefault();
          if (!outOfUploads && !uploading) setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          const f = e.dataTransfer.files[0];
          if (f && !outOfUploads && !uploading) void send(f);
        }}
      >
        <motion.div animate={drag ? { y: -6, rotate: -3 } : { y: 0, rotate: 0 }} className="sheet mb-6 grid h-24 w-[74px] place-items-center">
          <Upload className={cx("size-6", drag ? "text-pencil" : "text-ink-3")} />
        </motion.div>
        {uploading ? (
          <div className="w-full max-w-xs">
            <p className="font-medium">Uploading {file?.name}</p>
            <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-desk">
              <motion.div className="h-full rounded-full bg-pencil" animate={{ width: `${Math.round((progress ?? 0) * 100)}%` }} />
            </div>
            <p className="mt-2 text-[13px] tabular-nums text-ink-3">{progress! >= 1 ? "Starting to read it…" : `${Math.round(progress! * 100)}%`}</p>
          </div>
        ) : (
          <>
            <h2 className="display text-[30px]">Upload your resume</h2>
            <p className="mt-2 max-w-md text-ink-2">
              Drop a Word, PDF or LaTeX file here. We read it into fields, then you check them against your original before anything is saved.
            </p>
            <Button variant="primary" size="lg" className="mt-6" onClick={() => input.current?.click()} disabled={outOfUploads}>
              Choose a file
            </Button>
            <p className="mt-3 text-[13px] text-ink-3">.docx, .doc, .pdf, .tex, or an Overleaf .zip · up to {limits.uploadBytes / 1024 / 1024} MB</p>
            {outOfUploads && me && <p className="mt-3 text-[14px] text-partial">You&rsquo;ve used this month&rsquo;s uploads. More on {formatDate(me.usage.resets_at)}.</p>}
          </>
        )}
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          tabIndex={-1}
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void send(f);
          }}
        />
      </motion.div>
      {error !== null && <UploadError error={error} />}

      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        <Link
          href="/new/direct"
          className={cx("card group flex items-start gap-4 p-6 transition-transform hover:-translate-y-0.5 sm:col-span-2", outOfUploads && "pointer-events-none opacity-60")}
        >
          <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-ink text-white">
            <Zap className="size-5" />
          </span>
          <span className="flex-1">
            <span className="flex items-center gap-1.5 font-semibold">
              Tailor in one step <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
            </span>
            <span className="mt-1 block text-[14px] text-ink-2">
              Add your resume and a job description, and get a tailored copy back with no reviewing. Edits that would add something new are left out and shown to you.
            </span>
          </span>
        </Link>
        <Link href="/new/summary" className={cx("card group flex items-start gap-4 p-6 transition-transform hover:-translate-y-0.5", outOfUploads && "pointer-events-none opacity-60")}>
          <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-pencil-soft text-pencil">
            <PenLine className="size-5" />
          </span>
          <span className="flex-1">
            <span className="flex items-center gap-1.5 font-semibold">
              Describe your work <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
            </span>
            <span className="mt-1 block text-[14px] text-ink-2">No resume yet? Write about your jobs in your own words and pick a template. We turn it into fields.</span>
          </span>
        </Link>
        <button type="button" onClick={() => setBlank(true)} className="card group flex items-start gap-4 p-6 text-left transition-transform hover:-translate-y-0.5">
          <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-desk text-ink-2">
            <FilePlus2 className="size-5" />
          </span>
          <span className="flex-1">
            <span className="flex items-center gap-1.5 font-semibold">
              Start blank <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
            </span>
            <span className="mt-1 block text-[14px] text-ink-2">Choose a template and fill in every field yourself. Doesn&rsquo;t use an upload.</span>
          </span>
        </button>
      </div>
      <BlankDialog open={blank} onClose={() => setBlank(false)} />
    </div>
  );
}

function UploadError({ error }: { error: unknown }) {
  const code = error instanceof ApiError ? error.code : "";
  const extra: Record<string, string> = {
    unsupported_file: "Accepted: .docx, .doc, .pdf, .tex, and Overleaf .zip files. Files with macros are refused.",
    file_unreadable: "If it's password-protected, save a copy without the password, or export it as PDF.",
  };
  return (
    <div className="mt-4">
      <ErrorNote error={error} />
      {extra[code] && <p className="mt-2 px-4 text-[13px] text-ink-2">{extra[code]}</p>}
    </div>
  );
}

function BlankDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const { data: templates } = useTemplates();
  const [title, setTitle] = useState("My resume");
  const [template, setTemplate] = useState<string | null>(null);
  const chosen = template ?? templates?.[0]?.id ?? null;
  const create = useAction(async () => {
    const r = await api<{ resume: Resume }>("/resumes", { method: "POST", body: { title: title.trim(), template_id: chosen } });
    router.push(`/resumes/${r.resume.id}`);
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title="Start blank"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.busy} disabled={!title.trim() || !chosen} onClick={() => void create.run()}>
            Create resume
          </Button>
        </>
      }
    >
      <Field label="Name it" htmlFor="blank-title" hint="Only you see this name." error={create.error?.fields.title}>
        <input id="blank-title" className="input" value={title} maxLength={limits.resumeTitle.max} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <div className="mt-5">
        <p className="mb-2 text-[13px] font-medium text-ink-2">Template</p>
        <TemplatePicker value={chosen} onChange={setTemplate} />
      </div>
      {create.error && !create.error.fields.title && <ErrorNote error={create.error} className="mt-4" />}
    </Dialog>
  );
}
