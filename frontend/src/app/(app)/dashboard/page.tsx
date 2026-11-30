"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { motion } from "motion/react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Copy, Ellipsis, FileUp, Pencil, Plus, Sparkles, Trash2, X } from "lucide-react";
import { useState } from "react";
import { api, type Import, type Page, type ResumeSummary } from "@/lib/api";
import { formatDate, timeAgo, useAction, useMe } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, cx, Dialog, ErrorNote, Field, LinkButton, Menu, MenuItem, PageHeader, Segmented, Skeleton, toast } from "@/components/ui";

export default function DashboardPage() {
  const [view, setView] = useState<"active" | "archived">("active");
  const { data: me } = useMe();
  const resumes = useInfiniteQuery({
    queryKey: ["resumes", view],
    queryFn: ({ pageParam }) => api<Page<ResumeSummary>>(`/resumes?archived=${view === "archived"}&limit=100${pageParam ? `&cursor=${pageParam}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (p) => p.next_cursor ?? undefined,
  });
  const imports = useQuery({ queryKey: ["imports", "needs_review"], queryFn: () => api<Page<Import>>("/imports?status=needs_review&limit=100") });

  const all = resumes.data?.pages.flatMap((p) => p.items) ?? [];
  const ids = new Set(all.map((r) => r.id));
  const copies = new Map<string, ResumeSummary[]>();
  for (const r of all) if (r.kind === "tailored" && r.base_resume_id && ids.has(r.base_resume_id)) copies.set(r.base_resume_id, [...(copies.get(r.base_resume_id) ?? []), r]);
  const shown = all.filter((r) => !(r.kind === "tailored" && r.base_resume_id && ids.has(r.base_resume_id)));
  const uploadsLeft = me ? me.usage.imports.limit - me.usage.imports.used : null;

  return (
    <div>
      <title>Your resumes · Resume Changer</title>
      <PageHeader
        title="Your resumes"
        eyebrow={
          me && (
            <>
              {uploadsLeft} of {me.usage.imports.limit} uploads left · resets {formatDate(me.usage.resets_at)}
            </>
          )
        }
      >
        <LinkButton href="/new" variant="primary">
          <Plus className="size-4" /> New resume
        </LinkButton>
      </PageHeader>

      {!!imports.data?.items.length && <WaitingImports items={imports.data.items} />}

      <div className="mt-10 flex items-center justify-between">
        <Segmented
          id="dash"
          value={view}
          onChange={setView}
          options={[
            { value: "active", label: "Active" },
            { value: "archived", label: "Archived" },
          ]}
        />
      </div>

      {resumes.error && <ErrorNote error={resumes.error} className="mt-6" />}

      {resumes.isPending ? (
        <div className="mt-8 grid grid-cols-2 gap-x-6 gap-y-10 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
          {Array.from({ length: 4 }, (_, i) => (
            <div key={i}>
              <Skeleton className="aspect-[1/1.294] w-full" />
              <Skeleton className="mt-4 h-4 w-2/3" />
            </div>
          ))}
        </div>
      ) : shown.length === 0 ? (
        view === "active" ? <Empty /> : <p className="mt-16 text-center text-ink-2">Nothing archived. Archive a resume to keep it out of the way without deleting it.</p>
      ) : (
        <motion.div
          className="mt-8 grid grid-cols-2 gap-x-6 gap-y-12 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5"
          initial="hidden"
          animate="shown"
          variants={{ shown: { transition: { staggerChildren: 0.04 } } }}
        >
          {shown.map((r) => (
            <ResumeCard key={r.id} resume={r} copies={copies.get(r.id) ?? []} />
          ))}
        </motion.div>
      )}
      {resumes.hasNextPage && (
        <div className="mt-10 text-center">
          <Button onClick={() => void resumes.fetchNextPage()} loading={resumes.isFetchingNextPage}>
            Show more
          </Button>
        </div>
      )}
    </div>
  );
}

function WaitingImports({ items }: { items: Import[] }) {
  const client = useQueryClient();
  return (
    <section className="mt-8" aria-label="Uploads waiting to be checked">
      <h2 className="text-[13px] font-medium text-ink-2">Waiting for you to check</h2>
      <div className="mt-3 flex gap-3 overflow-x-auto pb-2">
        {items.map((i) => (
          <div key={i.id} className="card flex min-w-[280px] items-center gap-3 p-3 pr-2">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[rgb(255_228_94/0.3)] text-marker-ink">
              <FileUp className="size-5" />
            </span>
            <Link href={`/imports/${i.id}`} className="min-w-0 flex-1">
              <div className="truncate font-medium">{i.source.filename ?? "From your summary"}</div>
              <div className="text-[13px] text-ink-2">Finish checking · {timeAgo(i.created_at)}</div>
            </Link>
            <button
              type="button"
              aria-label="Discard this upload"
              className="btn btn-ghost btn-icon"
              onClick={async () => {
                await api(`/imports/${i.id}`, { method: "DELETE" }).catch(() => toast("Couldn't discard it. Try again.", { tone: "error" }));
                void client.invalidateQueries({ queryKey: ["imports"] });
              }}
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}

function Empty() {
  return (
    <div className="mx-auto mt-16 grid max-w-lg justify-items-center text-center">
      <div className="relative mb-10 h-44 w-36">
        <motion.div className="sheet absolute inset-0" initial={{ rotate: 0 }} animate={{ rotate: -6, x: -18 }} transition={{ type: "spring", stiffness: 90, damping: 14 }} />
        <motion.div className="sheet absolute inset-0" initial={{ rotate: 0 }} animate={{ rotate: 5, x: 16 }} transition={{ type: "spring", stiffness: 90, damping: 14, delay: 0.05 }} />
        <div className="sheet absolute inset-0 p-4">
          <div className="mx-auto h-2 w-14 rounded bg-ink/80" />
          <div className="mt-4 grid gap-1.5">
            {[90, 70, 80, 55, 75].map((w, i) => (
              <div key={i} className="h-1.5 rounded bg-desk" style={{ width: `${w}%` }} />
            ))}
          </div>
        </div>
      </div>
      <h2 className="display text-[32px]">Start with the resume you have</h2>
      <p className="mt-2 text-ink-2">Upload a Word or PDF file and we&rsquo;ll read it into fields you can check. No resume yet? Describe your work and pick a template.</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <LinkButton href="/new" variant="primary" size="lg">
          Upload your resume
        </LinkButton>
        <LinkButton href="/new/summary" size="lg">
          Describe your work
        </LinkButton>
      </div>
    </div>
  );
}

function ResumeCard({ resume, copies }: { resume: ResumeSummary; copies: ResumeSummary[] }) {
  const router = useRouter();
  const client = useQueryClient();
  const [renaming, setRenaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ["resumes"] });

  const patch = async (body: object, done: string) => {
    try {
      await api(`/resumes/${resume.id}`, { method: "PATCH", body });
      toast(done);
      void refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't save that.", { tone: "error" });
    }
  };
  const duplicate = async () => {
    try {
      const r = await api<{ resume: ResumeSummary }>(`/resumes/${resume.id}/duplicate`, { method: "POST", body: { title: `${resume.title} (copy)`.slice(0, limits.resumeTitle.max) } });
      toast("Duplicated");
      void refresh();
      router.push(`/resumes/${r.resume.id}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't duplicate it.", { tone: "error" });
    }
  };

  return (
    <motion.div variants={{ hidden: { opacity: 0, y: 12 }, shown: { opacity: 1, y: 0 } }} className="group min-w-0">
      <Link href={`/resumes/${resume.id}`} className="relative block" aria-label={`Open ${resume.title}`}>
        {copies.slice(0, 2).map((c, i) => (
          <div
            key={c.id}
            aria-hidden
            className="sheet absolute inset-0 transition-transform duration-500 ease-[var(--ease-out)]"
            style={{ transform: `translate(${(i + 1) * 7}px, ${(i + 1) * -7}px) rotate(${(i + 1) * 1.5}deg)` }}
          />
        ))}
        <motion.div whileHover={{ y: -4 }} className="sheet relative aspect-[1/1.294] overflow-hidden">
          {resume.thumbnail_url ? (
            // Plain img: the image optimizer would fetch it without the login cookie.
            // eslint-disable-next-line @next/next/no-img-element
            <img src={resume.thumbnail_url} alt="" className="size-full object-cover object-top" />
          ) : (
            <div className="p-[12%]">
              <div className="display truncate text-center text-[15px]">{resume.title}</div>
              <div className="mt-[10%] grid gap-[6px]">
                {[100, 82, 90, 64, 0, 100, 76, 88, 58].map((w, i) => (
                  <div key={i} className="h-[5px] rounded-full bg-desk" style={{ width: `${w}%`, opacity: w ? 1 : 0 }} />
                ))}
              </div>
            </div>
          )}
        </motion.div>
      </Link>
      <div className="mt-4 flex items-start gap-1">
        <div className="min-w-0 flex-1">
          <Link href={`/resumes/${resume.id}`} className="block truncate font-semibold hover:underline">
            {resume.title}
          </Link>
          {/* Two lines, so the version at the end still shows on a narrow phone card. */}
          <div className="line-clamp-2 text-[13px] text-ink-3">
            {resume.kind === "tailored" && resume.job ? `For ${resume.job.company ?? resume.job.role_title ?? "a job"} · ` : ""}
            Edited {timeAgo(resume.updated_at)} · v{resume.latest_version}
          </div>
        </div>
        <Menu label={`Actions for ${resume.title}`} trigger={<Ellipsis className="size-4" />}>
          <MenuItem icon={<Sparkles />} onClick={() => router.push(`/resumes/${resume.id}/tailor`)}>
            Tailor to a job
          </MenuItem>
          <MenuItem icon={<Pencil />} onClick={() => setRenaming(true)}>
            Rename
          </MenuItem>
          <MenuItem icon={<Copy />} onClick={duplicate}>
            Duplicate
          </MenuItem>
          {resume.archived ? (
            <MenuItem icon={<ArchiveRestore />} onClick={() => patch({ archived: false }, "Moved back to your resumes")}>
              Unarchive
            </MenuItem>
          ) : (
            <MenuItem icon={<Archive />} onClick={() => patch({ archived: true }, "Archived")}>
              Archive
            </MenuItem>
          )}
          <MenuItem icon={<Trash2 />} danger onClick={() => setDeleting(true)}>
            Delete
          </MenuItem>
        </Menu>
      </div>
      {copies.length > 0 && (
        <ul className="mt-2 grid gap-1">
          {copies.map((c) => (
            <li key={c.id}>
              <Link href={`/resumes/${c.id}`} className={cx("flex items-center gap-2 rounded-lg px-2 py-1 text-[13px] text-ink-2 hover:bg-sheet hover:text-ink", "-mx-2")}>
                <span className="size-1.5 shrink-0 rounded-full bg-pencil" />
                <span className="truncate">
                  For {c.job?.company ?? "a job"}
                  {c.job?.role_title ? ` · ${c.job.role_title}` : ""}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <RenameDialog open={renaming} onClose={() => setRenaming(false)} resume={resume} onSaved={refresh} />
      <DeleteDialog open={deleting} onClose={() => setDeleting(false)} resume={resume} onDeleted={refresh} />
    </motion.div>
  );
}

function RenameDialog({ open, onClose, resume, onSaved }: { open: boolean; onClose: () => void; resume: ResumeSummary; onSaved: () => void }) {
  const [title, setTitle] = useState(resume.title);
  const save = useAction(async () => {
    await api(`/resumes/${resume.id}`, { method: "PATCH", body: { title: title.trim() } });
    onSaved();
    onClose();
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Rename"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={save.busy} onClick={() => void save.run()} disabled={!title.trim()}>
            Save name
          </Button>
        </>
      }
    >
      <Field label="Name" htmlFor={`rename-${resume.id}`} error={save.error?.fields.title}>
        <input id={`rename-${resume.id}`} className="input" value={title} maxLength={limits.resumeTitle.max} onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void save.run()} />
      </Field>
      {save.error && !save.error.fields.title && <ErrorNote error={save.error} className="mt-3" />}
    </Dialog>
  );
}

function DeleteDialog({ open, onClose, resume, onDeleted }: { open: boolean; onClose: () => void; resume: ResumeSummary; onDeleted: () => void }) {
  const remove = useAction(async () => {
    await api(`/resumes/${resume.id}`, { method: "DELETE" });
    toast(`${resume.title} deleted`);
    onDeleted();
    onClose();
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Delete ${resume.title}?`}
      description={`This deletes the resume and all ${resume.latest_version} of its versions. It can't be undone. To keep it out of the way instead, archive it.`}
      footer={
        <>
          <Button onClick={onClose}>Keep it</Button>
          <Button variant="danger" loading={remove.busy} onClick={() => void remove.run()}>
            Delete resume
          </Button>
        </>
      }
    >
      {remove.error && <ErrorNote error={remove.error} />}
    </Dialog>
  );
}
