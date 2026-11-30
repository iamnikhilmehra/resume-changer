"use client";

import Link from "next/link";
import { AnimatePresence, motion, useMotionValue, useScroll, useSpring, useTransform, type MotionValue } from "motion/react";
import { Check, Highlighter, X } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useMe, useTemplates } from "@/lib/hooks";
import { PublicHeader, Wordmark } from "@/components/shell";
import { TemplateCredit } from "@/components/templates";
import { cx, LinkButton, Skeleton } from "@/components/ui";

export default function LandingPage() {
  const { data: me } = useMe();
  const start = me ? "/new" : "/signup?next=/new";
  return (
    <>
      <title>Resume Changer · Fit your resume to the job</title>
      <PublicHeader />
      <main>
        <section className="mx-auto grid max-w-[1200px] items-center gap-14 overflow-x-clip px-5 pb-20 pt-14 sm:px-8 lg:grid-cols-[1.05fr_1fr] lg:pt-24">
          <div>
            <motion.h1 initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="display text-[52px] sm:text-[72px] lg:text-[80px]">
              Fit your resume to the job. Keep every word <Swipe em>true</Swipe>.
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

        <Fan />

        <section className="border-y border-rule/80 bg-sheet">
          <div className="mx-auto grid max-w-[1200px] gap-12 px-5 py-20 sm:px-8 md:grid-cols-3">
            <Principle title="Nothing changes until you accept it" body="Every edit is a suggestion. Accept it, change it, or reject it; your resume stays yours.">
              <Choice />
            </Principle>
            <Principle title="New facts get flagged" body="A number, skill or company that wasn't in your resume is marked, so nothing untrue slips in.">
              <span className="text-[15px]">
                Improved <Swipe>PostgreSQL</Swipe> queries
              </span>
            </Principle>
            <Principle title="Every version is kept" body="Go back to any saved version, and see which one went to which company.">
              <motion.span initial="rest" animate="rest" whileHover="open" whileTap="open" tabIndex={-1} className="inline-flex cursor-default -space-x-1.5">
                {[1, 2, 3].map((n, i) => (
                  <motion.span
                    key={n}
                    custom={i}
                    variants={{ rest: { x: 0, y: 0 }, open: (i: number) => ({ x: i * 14, y: i === 2 ? -5 : 0 }) }}
                    className={cx("grid size-7 place-items-center rounded-full text-[12px] font-semibold tabular-nums shadow-card ring-2 ring-sheet", i === 2 ? "bg-ink text-white" : "bg-sheet")}
                  >
                    {n}
                  </motion.span>
                ))}
              </motion.span>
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

/** A highlighter mark that swipes in again on hover, tap, or (for marks further down) when scrolled into view. */
function Swipe({ children, em = false }: { children: React.ReactNode; em?: boolean }) {
  const [n, setN] = useState(0);
  const replay = () => setN((k) => k + 1);
  const Tag = em ? "em" : "mark";
  return (
    // Pointer enter fires for a mouse hover and for a touch tap; onTap would make this decoration a Tab stop.
    <motion.span onPointerEnter={replay} onViewportEnter={em ? undefined : replay} viewport={{ once: true }}>
      <Tag key={n} className="marker marker-swipe">
        {children}
      </Tag>
    </motion.span>
  );
}

function Choice() {
  const [pick, setPick] = useState<"accept" | "reject">("accept");
  const options = [
    { id: "accept", label: "Accept", Icon: Check },
    { id: "reject", label: "Reject", Icon: X },
  ] as const;
  return (
    <span className="inline-flex rounded-full bg-desk p-0.5">
      {options.map(({ id, label, Icon }) => (
        <motion.button
          key={id}
          type="button"
          whileTap={{ scale: 0.94 }}
          onClick={() => setPick(id)}
          aria-pressed={pick === id}
          className={cx("relative inline-flex items-center gap-1 rounded-full px-3 py-1 text-[12px] font-semibold transition-colors", pick === id ? "text-white" : "text-ink-2 hover:text-ink")}
        >
          {pick === id && <motion.span layoutId="choice-pill" className="absolute inset-0 rounded-full bg-ink" />}
          <Icon className="relative size-3" />
          <span className="relative">{label}</span>
        </motion.button>
      ))}
    </span>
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

/** Tilts toward a mouse pointer around a resting angle. Touch and reduced motion keep the resting angle. */
function useTilt(max: number, rest = { x: 0, y: 0 }) {
  const reduce = usePrefersReducedMotion();
  const px = useMotionValue(0);
  const py = useMotionValue(0);
  const spring = { stiffness: 140, damping: 18, mass: 0.6 };
  const rotateX = useSpring(useTransform(py, (v) => rest.x - v * max * 2), spring);
  const rotateY = useSpring(useTransform(px, (v) => rest.y + v * max * 2), spring);
  const bind = reduce
    ? {}
    : {
        onPointerMove: (e: React.PointerEvent<HTMLElement>) => {
          if (e.pointerType !== "mouse") return;
          const r = e.currentTarget.getBoundingClientRect();
          px.set((e.clientX - r.left) / r.width - 0.5);
          py.set((e.clientY - r.top) / r.height - 0.5);
        },
        onPointerLeave: () => {
          px.set(0);
          py.set(0);
        },
      };
  return { style: { rotateX, rotateY, transformStyle: "preserve-3d" as const }, bind };
}

/** How long the demo shows each step; the flag waits longest, for the visitor to choose. */
const DECIDE_MS = 5000;
const STEP_MS = [900, 900, 1100, DECIDE_MS, 2600];

function Demo() {
  const reduce = usePrefersReducedMotion();
  const [tick, setStep] = useState(0);
  const [choice, setChoice] = useState<"accept" | "reject" | null>(null); // null: nobody chose, so the demo accepted
  const [hover, setHover] = useState(false); // pointer on the flag
  const [focus, setFocus] = useState(false); // keyboard focus inside the demo (mouse focus never sets it)
  const focusResult = useRef(false);
  const result = useRef<HTMLDivElement>(null);
  const kept = choice === "reject";
  const paused = hover || focus;
  // Without motion the demo skips the animation and waits on the flag for the visitor's choice.
  const step = reduce ? Math.max(tick, 3) : tick;
  const struck = step >= 1 && !(step === 4 && kept);
  // The fading flag keeps the handlers from its last render, so they read the step from here.
  const liveStep = useRef(step);
  useEffect(() => {
    liveStep.current = step;
  }, [step]);
  useEffect(() => {
    // The flag waits while the visitor is on it; if nobody chooses, the demo accepts and loops.
    if (paused || (reduce && tick !== 4)) return;
    const t = setTimeout(() => {
      if (tick === 4) setChoice(null);
      setStep((s) => (s + 1) % 5);
    }, STEP_MS[tick]);
    return () => clearTimeout(t);
  }, [tick, reduce, paused]);
  useEffect(() => {
    // A keyboard choice removes the focused button, so focus moves to the result.
    if (step === 4 && focusResult.current) result.current?.focus();
    focusResult.current = false;
  }, [step]);
  const decide = (c: "accept" | "reject", e: React.MouseEvent) => {
    if (liveStep.current !== 3) return; // the flag is fading out
    setChoice(c);
    setHover(false); // the flag leaves without a pointerleave
    focusResult.current = e.detail === 0; // detail is 0 for Enter or Space
    setStep(4);
  };
  // The page lies a little back on the desk; the flag and the decision float above it.
  const tilt = useTilt(5, { x: 9, y: -11 });

  return (
    <motion.div
      initial={{ opacity: 0, y: 40, rotateX: 30, transformPerspective: 1600 }}
      animate={{ opacity: 1, y: 0, rotateX: 0 }}
      transition={{ type: "spring", stiffness: 70, damping: 16 }}
      className="relative mx-auto w-full max-w-[520px] [perspective:1600px]"
      {...tilt.bind}
      // Only keyboard focus holds the demo; a mouse click on the result would freeze it with no sign why.
      onFocus={(e) => e.target.matches(":focus-visible") && setFocus(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setFocus(false)}
    >
      <motion.div style={tilt.style} className="relative">
      {/* Earlier versions, further back on the desk. */}
      <div aria-hidden className="sheet absolute inset-0 opacity-50" style={{ transform: "translate3d(30px, 26px, -110px) rotate(3deg)" }} />
      <div aria-hidden className="sheet absolute inset-0 opacity-80" style={{ transform: "translate3d(15px, 13px, -55px) rotate(1.5deg)" }} />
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
                {(step < 4 || kept) && (
                  <motion.span key="old" exit={{ opacity: 0, height: 0 }} className="relative block overflow-hidden">
                    <span className={cx("transition-colors", struck && "text-ink-3")}>Worked on database performance</span>
                    <motion.span aria-hidden className="absolute left-0 top-1/2 h-[1.5px] w-full origin-left bg-ink-3" initial={false} animate={{ scaleX: struck ? 1 : 0 }} />
                  </motion.span>
                )}
              </AnimatePresence>
              <AnimatePresence>
                {step >= 2 && !(step === 4 && kept) && (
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
            style={{ z: 90 }}
            onPointerEnter={() => setHover(true)}
            onPointerLeave={() => setHover(false)}
            className="frost-white absolute -bottom-10 right-2 w-[290px] rounded-2xl p-4 shadow-float sm:-right-8"
          >
            <p className="flex gap-2 text-[13px] text-marker-ink">
              <Highlighter className="mt-0.5 size-3.5 shrink-0" />
              PostgreSQL wasn&rsquo;t in your resume. Accept only if it&rsquo;s true.
            </p>
            <div className="mt-3 flex gap-1.5">
              <motion.button type="button" whileHover={{ scale: 1.04 }} whileTap={{ scale: 0.94 }} onClick={(e) => decide("accept", e)} className="inline-flex items-center gap-1 rounded-full bg-ink px-3 py-1.5 text-[12px] font-semibold text-white">
                <Check className="size-3" /> Accept, it&rsquo;s true
              </motion.button>
              <motion.button type="button" whileHover={{ scale: 1.04 }} whileTap={{ scale: 0.94 }} onClick={(e) => decide("reject", e)} className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[12px] font-semibold text-ink-2 hover:bg-desk hover:text-ink">
                <X className="size-3" /> Reject
              </motion.button>
            </div>
            {/* Time left before the demo chooses for you; it starts over after a pause. */}
            {!reduce && (
              <motion.span
                aria-hidden
                className="absolute inset-x-4 bottom-0 h-[2px] origin-left rounded-full bg-ink/15"
                initial={{ scaleX: 0 }}
                animate={{ scaleX: paused ? 0 : 1 }}
                transition={paused ? { duration: 0.2 } : { duration: DECIDE_MS / 1000, ease: "linear" }}
              />
            )}
          </motion.div>
        )}
        {step === 4 && (
          <motion.div
            key={choice ?? "auto"}
            ref={result}
            tabIndex={-1}
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0 }}
            style={{ z: 110 }}
            className={cx("absolute -bottom-5 right-6 inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-semibold text-white shadow-float outline-none focus-visible:ring-2 focus-visible:ring-ink/40", kept ? "bg-ink" : "bg-covered")}
          >
            {kept ? <X className="size-3.5" /> : <Check className="size-3.5" />} {kept ? "Rejected. Your words stay." : choice ? "Accepted by you" : "Accepted"}
          </motion.div>
        )}
      </AnimatePresence>
      </motion.div>
    </motion.div>
  );
}

/** One resume, and a tailored copy per job fanning out from behind it as the page scrolls. */
const COPIES = [
  { company: "Kestrel Labs", role: "Platform Engineer", x: -118, turn: 34, z: -170, rotate: -4 },
  { company: "Orbit Freight", role: "Software Engineer", x: 118, turn: -34, z: -170, rotate: 4 },
  { company: "Lumen Health", role: "Backend Developer", x: -62, turn: 18, z: -85, rotate: -2 },
  { company: "Fernhill Pay", role: "API Engineer", x: 62, turn: -18, z: -85, rotate: 2 },
];

function Fan() {
  const ref = useRef<HTMLDivElement>(null);
  const reduce = usePrefersReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "center center"] });
  const smooth = useSpring(scrollYProgress, { stiffness: 110, damping: 22 });
  const fanned = useMotionValue(1);
  const spread = reduce ? fanned : smooth;
  return (
    <section className="overflow-x-clip px-5 py-24 sm:px-8">
      <div className="mx-auto max-w-2xl text-center">
        <h2 className="display text-[40px] sm:text-[52px]">One resume. A tailored copy for every job.</h2>
        <p className="mt-3 text-[17px] text-ink-2">Each tailoring makes a new copy for one job post. Your original stays as it is, and every copy keeps its own versions.</p>
      </div>
      <div ref={ref} aria-hidden className="relative mx-auto mt-16 aspect-[1/1.294] w-[clamp(110px,30vw,240px)] [perspective:1200px]">
        {COPIES.map((c) => (
          <FanSheet key={c.company} spread={spread} {...c} />
        ))}
        <div className="sheet absolute inset-0 flex flex-col p-[10%]">
          <span className="w-fit rounded-full bg-ink px-2 py-0.5 text-[10px] font-semibold text-white sm:text-[11px]">Your resume</span>
          <Lines />
        </div>
      </div>
    </section>
  );
}

function FanSheet({ spread, company, role, x, turn, z, rotate }: (typeof COPIES)[number] & { spread: MotionValue<number> }) {
  const style = {
    x: useTransform(spread, (p) => `${x * p}%`),
    rotateY: useTransform(spread, (p) => turn * p),
    z: useTransform(spread, (p) => z * p),
    rotate: useTransform(spread, (p) => rotate * p),
    zIndex: 0,
  };
  return (
    // Labels sit on the edge that shows past the sheets in front.
    // Hover pulls a copy out of the fan, in front of the others.
    <motion.div style={style} whileHover={{ y: -20, zIndex: 10 }} className={cx("sheet absolute inset-0 flex flex-col p-[10%]", x > 0 && "items-end text-right")}>
      <span className="truncate text-[10px] font-semibold sm:text-[12px]">{company}</span>
      <span className="truncate text-[9px] text-ink-3 sm:text-[11px]">{role}</span>
      <Lines tailored />
    </motion.div>
  );
}

/** Text lines on a small sheet; tailored copies show their changed lines in suggestion blue. */
function Lines({ tailored = false }: { tailored?: boolean }) {
  return (
    <div className="mt-[12%] flex flex-1 flex-col justify-between self-stretch">
      {[92, 76, 88, 64, 84, 70, 90, 58].map((w, i) => (
        <span key={i} className={cx("h-[5px] rounded-full sm:h-[7px]", tailored && (i === 2 || i === 5) ? "bg-pencil/45" : "bg-ink/10")} style={{ width: `${w}%` }} />
      ))}
    </div>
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
          : templates?.slice(0, 3).map((t, i) => <TemplateCard key={t.id} template={t} delay={i * 0.06} />)}
      </div>
    </section>
  );
}

function TemplateCard({ template: t, delay }: { template: NonNullable<ReturnType<typeof useTemplates>["data"]>[number]; delay: number }) {
  const tilt = useTilt(7);
  return (
    <motion.div initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay }}>
      <div className="[perspective:900px]" {...tilt.bind}>
        <motion.div style={tilt.style}>
          <Link href="/templates" className="sheet block aspect-[1/1.294] overflow-hidden">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={t.thumbnail_url} alt={`${t.name} template`} className="size-full object-cover object-top" loading="lazy" />
          </Link>
        </motion.div>
      </div>
      <div className="mt-3 font-medium">{t.name}</div>
      <TemplateCredit template={t} />
    </motion.div>
  );
}
