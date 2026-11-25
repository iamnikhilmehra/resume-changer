"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Suspense, useEffect, useState } from "react";
import { api, forgetKey, hashOf, idempotencyKey, type Me, type Task } from "@/lib/api";
import { formatDate, useAction, useMe, useTemplates } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, Counter, ErrorNote, PageHeader, Skeleton } from "@/components/ui";
import { TemplatePicker } from "@/components/templates";

// The draft is kept per account, so a shared browser never shows one person's text to another.
function SummaryForm() {
  const { data: me } = useMe();
  if (!me)
    return (
      <div className="mx-auto grid max-w-3xl gap-6">
        <Skeleton className="h-14 w-2/3" />
        <Skeleton className="h-80" />
      </div>
    );
  return <SummaryEditor me={me} />;
}

function SummaryEditor({ me }: { me: Me }) {
  const DRAFT = `rc-summary-draft:${me.user.id}`;
  const router = useRouter();
  const client = useQueryClient();
  const wanted = useSearchParams().get("template");
  const { data: templates } = useTemplates();
  const [text, setText] = useState(() => {
    try {
      return localStorage.getItem(DRAFT) ?? "";
    } catch {
      return "";
    }
  });
  const [template, setTemplate] = useState<string | null>(wanted);
  const chosen = template ?? templates?.[0]?.id ?? null;
  const left = me.usage.imports.limit - me.usage.imports.used;

  useEffect(() => {
    try {
      localStorage.setItem(DRAFT, text);
    } catch {}
  }, [DRAFT, text]);

  const start = useAction(async () => {
    // Keyed on the body: after a lost response, an edited summary is a new request, not a reused key.
    const action = `summary:${hashOf(`${text}\u0000${chosen}`)}`;
    const r = await api<{ import_id: string; task: Task }>("/imports/from-summary", {
      method: "POST",
      body: { summary_text: text, template_id: chosen },
      headers: { "Idempotency-Key": idempotencyKey(action) },
    });
    forgetKey(action);
    void client.invalidateQueries({ queryKey: ["me"] });
    try {
      localStorage.removeItem(DRAFT);
    } catch {}
    router.push(`/imports/${r.import_id}`);
  });

  const length = text.trim().length;
  const ok = length >= limits.summary.min && length <= limits.summary.max && !!chosen && (left === null || left > 0);
  return (
    <div className="mx-auto max-w-3xl">
      <title>Describe your work · Resume Changer</title>
      <PageHeader title="Describe your work" eyebrow={<Link href="/new" className="hover:text-ink">← Start a resume</Link>} />
      <p className="mt-3 max-w-xl text-ink-2">
        Write the way you&rsquo;d explain it to a friend: jobs, dates, what you built or ran, schools, skills. We turn it into fields and ask about anything missing. Nothing you didn&rsquo;t write gets added.
      </p>

      <div className="card mt-8 p-2">
        <textarea
          aria-label="About your work"
          className="min-h-[320px] w-full resize-none rounded-2xl bg-transparent p-5 text-[16px] leading-relaxed outline-none placeholder:text-ink-3"
          style={{ fieldSizing: "content" } as React.CSSProperties}
          placeholder={"For example: I've been a software engineer at Brightpath Systems in Pune since July 2023. I built the order service in FastAPI, which handles about 2 million requests a day…"}
          value={text}
          maxLength={limits.summary.max}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="flex items-center justify-between px-5 pb-3">
          <span className="text-[13px] text-ink-3">Saved on this device as you type.</span>
          <Counter value={length} min={limits.summary.min} max={limits.summary.max} />
        </div>
      </div>

      <h2 className="mt-10 text-[17px] font-semibold">Pick a template</h2>
      <p className="mt-1 text-[14px] text-ink-2">You can change it later.</p>
      <div className="mt-4">
        <TemplatePicker value={chosen} onChange={setTemplate} />
      </div>

      {start.error && <ErrorNote error={start.error} className="mt-6" />}
      <div className="mt-8 flex flex-wrap items-center gap-4">
        <Button variant="primary" size="lg" disabled={!ok} loading={start.busy} onClick={() => void start.run()}>
          Turn this into a resume
        </Button>
        {left !== null && me && (
          <span className="text-[13px] text-ink-3">
            {left > 0 ? `Uses 1 of your ${left} uploads left this month.` : `No uploads left this month. More on ${formatDate(me.usage.resets_at)}.`}
          </span>
        )}
      </div>
    </div>
  );
}

export default function SummaryPage() {
  return (
    <Suspense>
      <SummaryForm />
    </Suspense>
  );
}
