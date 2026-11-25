"use client";

import { motion } from "motion/react";
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import type { Template } from "@/lib/api";
import { useMe, useTemplates } from "@/lib/hooks";
import { PdfSheet } from "@/components/pdf-view";
import { AppHeader, PublicHeader } from "@/components/shell";
import { TemplateCredit } from "@/components/templates";
import { Dialog, ErrorNote, LinkButton, PageHeader, Skeleton } from "@/components/ui";

export default function TemplatesPage() {
  const { data: me, isPending } = useMe();
  const templates = useTemplates();
  const [preview, setPreview] = useState<Template | null>(null);
  const use = (t: Template) => (me ? `/new/summary?template=${t.id}` : `/signup?next=${encodeURIComponent(`/new/summary?template=${t.id}`)}`);

  return (
    <>
      <title>Templates · Resume Changer</title>
      {isPending ? <div className="h-14" /> : me ? <AppHeader /> : <PublicHeader />}
      <main className="mx-auto max-w-[1200px] px-5 pb-24 pt-10 sm:px-8">
        <PageHeader title="Templates" />
        <p className="mt-2 max-w-xl text-ink-2">Each one is a single column with clear headings, so hiring systems read your text in order. Pick one now; you can switch any time.</p>
        {templates.error && <ErrorNote error={templates.error} className="mt-6" />}
        <div className="mt-10 grid gap-x-8 gap-y-14 sm:grid-cols-2 lg:grid-cols-3">
          {templates.isPending
            ? [0, 1, 2].map((i) => <Skeleton key={i} className="aspect-[1/1.294]" />)
            : templates.data?.map((t, i) => (
                <motion.article key={t.id} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}>
                  <button type="button" onClick={() => setPreview(t)} className="sheet group relative block aspect-[1/1.294] w-full overflow-hidden" aria-label={`Preview ${t.name}`}>
                    {/* Built-in template pictures need no login. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={t.thumbnail_url} alt="" className="size-full object-cover object-top transition-transform duration-500 group-hover:scale-[1.02]" />
                    <span className="frost-white absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full px-4 py-1.5 text-[13px] font-medium opacity-0 shadow-card transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                      Preview
                    </span>
                  </button>
                  <div className="mt-4 flex items-start justify-between gap-3">
                    <div>
                      <h2 className="text-[17px] font-semibold">{t.name}</h2>
                      <p className="mt-0.5 text-[14px] text-ink-2">{t.description}</p>
                      <div className="mt-1 flex items-center gap-2">
                        <TemplateCredit template={t} />
                        {t.source_url && (
                          <a href={t.source_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-[12px] text-ink-3 hover:text-ink">
                            Source <ExternalLink className="size-3" />
                          </a>
                        )}
                      </div>
                    </div>
                    <LinkButton href={use(t)} size="sm" variant="primary" className="shrink-0">
                      Use this
                    </LinkButton>
                  </div>
                </motion.article>
              ))}
        </div>
      </main>
      <Dialog open={!!preview} onClose={() => setPreview(null)} wide title={preview?.name ?? ""} description={preview && <TemplateCredit template={preview} />}>
        {preview && (
          <div className="mx-auto max-w-[560px]">
            <PdfSheet url={preview.preview_pdf_url} label={`${preview.name} example`} />
            <div className="mt-5 flex justify-end">
              <LinkButton href={use(preview)} variant="primary">
                Use {preview.name}
              </LinkButton>
            </div>
          </div>
        )}
      </Dialog>
    </>
  );
}
