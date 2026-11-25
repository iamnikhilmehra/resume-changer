"use client";

import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import { Check, Highlighter, X } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";
import { useMe, useTemplates } from "@/lib/hooks";
import { PublicHeader, Wordmark } from "@/components/shell";
import { TemplateCredit } from "@/components/templates";
import { LinkButton, Skeleton } from "@/components/ui";

export default function LandingPage() {
  const { data: me } = useMe();
  const start = me ? "/new" : "/signup?next=/new";
  return (
    <>
      <PublicHeader />
      <main>
        <section className="mx-auto grid max-w-[1200px] items-center gap-14 overflow-x-clip px-5 pb-20 pt-14 sm:px-8 lg:grid-cols-[1.05fr_1fr] lg:pt-24">
          <div>
            <motion.h1 initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="display text-[52px] sm:text-[72px] lg:text-[80px]">
              Fit your resume to the job. Keep every word <em className="marker marker-swipe">true</em>.
            </motion.h1>
            <motion.p initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.08 }} className="mt-6 max-w-xl text-[18px] leading-relaxed text-ink-2">
              Upload your resume, paste a job post, and review suggested edits one by one. Anything that wasn&rsquo;t in your resume is flagged before you accept it.
            </motion.p>
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.14 }} className="mt-9 flex flex-wrap gap-3">
              <LinkButton href={start} variant="primary" size="lg">
                Upload your resume
              </LinkButton>
              <LinkButton href="/templates" size="lg">
                See the templates
              </LinkButton>
            </motion.div>
            <p className="mt-5 text-[13px] text-ink-3">Word, PDF or LaTeX. Free to start, five tailorings a month.</p>
          </div>
          <Demo />
        </section>

        <section className="border-y border-rule/80 bg-sheet">
          <div className="mx-auto grid max-w-[1200px] gap-12 px-5 py-20 sm:px-8 md:grid-cols-3">
            <Principle title="Nothing changes until you accept it" body="Every edit is a suggestion. Accept it, change it, or reject it; your resume stays yours.">
              <span className="inline-flex gap-1.5">
                <span className="inline-flex items-center gap-1 rounded-full bg-ink px-3 py-1 text-[12px] font-semibold text-white">
                  <Check className="size-3" /> Accept
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-desk px-3 py-1 text-[12px] font-semibold text-ink-2">
                  <X className="size-3" /> Reject
                </span>
              </span>
            </Principle>
            <Principle title="New facts get flagged" body="A number, skill or company that wasn't in your resume is marked, so nothing untrue slips in.">
              <span className="text-[15px]">
                Improved <mark className="marker">PostgreSQL</mark> queries
              </span>
            </Principle>
            <Principle title="Every version is kept" body="Go back to any saved version, and see which one went to which company.">
              <span className="inline-flex -space-x-1.5">
                {[1, 2, 3].map((n) => (
                  <span key={n} className="grid size-7 place-items-center rounded-full bg-sheet text-[12px] font-semibold tabular-nums shadow-card ring-2 ring-sheet">
                    {n}
                  </span>
                ))}
              </span>
            </Principle>
          </div>
        </section>

        <Templates />

        <section className="mx-auto max-w-[1200px] px-5 pb-24 sm:px-8">
          <div className="card flex flex-col items-start gap-6 px-8 py-12 sm:flex-row sm:items-center sm:justify-between sm:px-12">
            <h2 className="display max-w-lg text-[38px] sm:text-[44px]">Start with the resume you already have.</h2>
            <LinkButton href={start} variant="primary" size="lg">
              Upload your resume
            </LinkButton>
          </div>
        </section>
      </main>
      <footer className="border-t border-rule/80">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-5 py-8 text-[13px] text-ink-3 sm:px-8">
          <Wordmark />
          <span>Open source under the MIT license.</span>
        </div>
      </footer>
    </>
  );
}

function Principle({ title, body, children }: { title: string; body: string; children: React.ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-80px" }}>
      <div className="flex h-10 items-center">{children}</div>
      <h3 className="mt-5 text-[19px] font-semibold tracking-[-0.01em]">{title}</h3>
      <p className="mt-2 text-ink-2">{body}</p>
    </motion.div>
  );
}

/** The thesis, played out: a bullet is rewritten, a new fact is flagged, and the person decides. */
// Read through useSyncExternalStore so the server render (motion allowed) hydrates without a mismatch.
const reducedQuery = "(prefers-reduced-motion: reduce)";
function usePrefersReducedMotion() {
  return useSyncExternalStore(
    (onChange) => {
      const m = matchMedia(reducedQuery);
      m.addEventListener("change", onChange);
      return () => m.removeEventListener("change", onChange);
    },
    () => matchMedia(reducedQuery).matches,
    () => false,
  );
}

function Demo() {
  const reduce = usePrefersReducedMotion();
  const [tick, setStep] = useState(0);
  const step = reduce ? 4 : tick;
  useEffect(() => {
    if (reduce) return;
    const times = [900, 900, 1100, 2000, 2600];
    const t = setTimeout(() => setStep((s) => (s + 1) % 5), times[tick]);
    return () => clearTimeout(t);
  }, [tick, reduce]);

  return (
    <motion.div initial={{ opacity: 0, y: 20, rotate: 0.6 }} animate={{ opacity: 1, y: 0, rotate: 0 }} transition={{ type: "spring", stiffness: 90, damping: 16 }} className="relative mx-auto w-full max-w-[520px]">
      <div aria-hidden className="sheet absolute inset-0 translate-x-4 translate-y-4 rotate-[2.5deg] opacity-60" />
      <div className="sheet relative px-8 pb-10 pt-9 sm:px-10" aria-label="Example: a suggested edit with a flagged new skill">
        <div className="text-center">
          <div className="display text-[26px]">Asha Rao</div>
          <div className="text-[13px] text-ink-3">Backend Developer · Pune, India</div>
        </div>
        <div className="mt-6 border-b border-rule pb-1 text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-2">Experience</div>
        <div className="mt-3 flex justify-between text-[14px]">
          <span>
            <b className="font-semibold">Software Engineer</b>, Brightpath Systems
          </span>
          <span className="text-ink-3">Jul 2023 – Present</span>
        </div>
        <ul className="mt-2 grid gap-1.5 text-[14px] leading-relaxed">
          <li className="flex gap-2.5">
            <span className="mt-[9px] size-1 shrink-0 rounded-full bg-ink-2" />
            Built the order service in FastAPI, handling 2M requests a day
          </li>
          <li className="flex gap-2.5">
            <span className="mt-[9px] size-1 shrink-0 rounded-full bg-ink-2" />
            <span>
              <AnimatePresence initial={false}>
                {step < 4 && (
                  <motion.span key="old" exit={{ opacity: 0, height: 0 }} className="relative block overflow-hidden">
                    <span className={step >= 1 ? "text-ink-3" : ""}>Worked on database performance</span>
                    <motion.span aria-hidden className="absolute left-0 top-1/2 h-[1.5px] w-full origin-left bg-ink-3" initial={false} animate={{ scaleX: step >= 1 ? 1 : 0 }} />
                  </motion.span>
                )}
              </AnimatePresence>
              <AnimatePresence>
                {step >= 2 && (
                  <motion.span initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="ins block">
                    Improved {step >= 3 ? <mark className="marker marker-swipe">PostgreSQL</mark> : "PostgreSQL"} query performance for the order service
                  </motion.span>
                )}
              </AnimatePresence>
            </span>
          </li>
          <li className="flex gap-2.5">
            <span className="mt-[9px] size-1 shrink-0 rounded-full bg-ink-2" />
            Organised the team&rsquo;s weekly demo
          </li>
        </ul>
      </div>

      <AnimatePresence>
        {step === 3 && (
          <motion.div
            initial={{ opacity: 0, y: 10, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.98 }}
            className="frost-white absolute -bottom-10 right-2 w-[290px] rounded-2xl p-4 shadow-float sm:-right-8"
          >
            <p className="flex gap-2 text-[13px] text-marker-ink">
              <Highlighter className="mt-0.5 size-3.5 shrink-0" />
              PostgreSQL wasn&rsquo;t in your resume. Accept only if it&rsquo;s true.
            </p>
            <div className="mt-3 flex gap-1.5">
              <motion.span animate={{ scale: [1, 1, 0.94, 1] }} transition={{ duration: 1.6, times: [0, 0.7, 0.8, 1] }} className="inline-flex items-center gap-1 rounded-full bg-ink px-3 py-1.5 text-[12px] font-semibold text-white">
                <Check className="size-3" /> Accept, it&rsquo;s true
              </motion.span>
              <span className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[12px] font-semibold text-ink-2">
                <X className="size-3" /> Reject
              </span>
            </div>
          </motion.div>
        )}
        {step === 4 && (
          <motion.div initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }} className="absolute -bottom-5 right-6 inline-flex items-center gap-1.5 rounded-full bg-covered px-3.5 py-1.5 text-[13px] font-semibold text-white shadow-float">
            <Check className="size-3.5" /> Accepted by you
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  );
}

function Templates() {
  const { data: templates, isPending } = useTemplates();
  return (
    <section className="mx-auto max-w-[1200px] px-5 py-24 sm:px-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="display text-[40px] sm:text-[48px]">Templates that read cleanly</h2>
          <p className="mt-2 max-w-lg text-ink-2">One column, clear headings, and text that hiring systems can read in order. Or keep your own Word design.</p>
        </div>
        <Link href="/templates" className="text-[15px] font-semibold hover:underline">
          All templates →
        </Link>
      </div>
      <div className="mt-10 grid grid-cols-2 gap-6 sm:grid-cols-3">
        {isPending
          ? [0, 1, 2].map((i) => <Skeleton key={i} className="aspect-[1/1.294]" />)
          : templates?.slice(0, 3).map((t, i) => (
              <motion.div key={t.id} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.06 }}>
                <Link href="/templates" className="sheet block aspect-[1/1.294] overflow-hidden transition-transform duration-300 hover:-translate-y-1">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={t.thumbnail_url} alt={`${t.name} template`} className="size-full object-cover object-top" loading="lazy" />
                </Link>
                <div className="mt-3 font-medium">{t.name}</div>
                <TemplateCredit template={t} />
              </motion.div>
            ))}
      </div>
    </section>
  );
}
