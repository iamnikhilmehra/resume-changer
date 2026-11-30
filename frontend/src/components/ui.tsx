import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import { Check, CircleAlert, X } from "lucide-react";
import { Fragment, useEffect, useId, useRef, useSyncExternalStore, type ReactNode } from "react";
import { ApiError, type Task } from "@/lib/api";
import { parseInline } from "@/lib/content";
import { isSlow, STEP_LABELS, useTask } from "@/lib/hooks";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

// ---------- Buttons

type Variant = "primary" | "secondary" | "ghost" | "danger" | "pencil";
type Size = "sm" | "md" | "lg" | "icon";
const btnClass = (variant: Variant = "secondary", size: Size = "md", className?: string) =>
  cx("btn", `btn-${variant}`, size !== "md" && `btn-${size}`, className);

export function Button({
  variant,
  size,
  loading,
  className,
  children,
  disabled,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; loading?: boolean }) {
  return (
    <button type="button" className={btnClass(variant, size, className)} disabled={disabled || loading} aria-busy={loading || undefined} {...props}>
      {loading && <Spinner className="size-4" />}
      {children}
    </button>
  );
}

export function LinkButton({ href, variant, size, className, children, ...props }: React.ComponentProps<typeof Link> & { variant?: Variant; size?: Size }) {
  return (
    <Link href={href} className={btnClass(variant, size, className)} {...props}>
      {children}
    </Link>
  );
}

export function Spinner({ className = "size-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={cx("animate-spin", className)} aria-hidden>
      <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity="0.18" strokeWidth="2.5" />
      <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}

// ---------- Fields

export function Field({
  label,
  hint,
  error,
  children,
  className,
  htmlFor,
  aside,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: string;
  children: ReactNode;
  className?: string;
  htmlFor?: string;
  aside?: ReactNode;
}) {
  return (
    <div className={cx("grid gap-1.5", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={htmlFor} className="text-[13px] font-medium text-ink-2">
          {label}
        </label>
        {aside}
      </div>
      {children}
      {error ? (
        <p className="text-[13px] text-danger" role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="text-[13px] text-ink-3">{hint}</p>
      )}
    </div>
  );
}

/** Shows "540 / 600" once the text is near its limit. */
export function Counter({ value, max, min }: { value: number; max: number; min?: number }) {
  const near = value > max * 0.8;
  const short = min !== undefined && value > 0 && value < min;
  if (!near && !short && min === undefined) return null;
  return (
    <span className={cx("text-[12px] tabular-nums", value > max ? "text-danger" : near || short ? "text-partial" : "text-ink-3")}>
      {value.toLocaleString()} / {max.toLocaleString()}
      {short && ` · at least ${min!.toLocaleString()}`}
    </span>
  );
}

/** The error, unless every field it names is already shown beside its input. */
export function unshown(error: ApiError | null | undefined, shownFields: string[]) {
  if (!error) return null;
  const named = Object.keys(error.fields);
  return named.length && named.every((k) => shownFields.includes(k)) ? null : error;
}

export function ErrorNote({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  return (
    <div role="alert" className={cx("flex gap-3 rounded-2xl bg-danger-soft px-4 py-3 text-[14px] text-danger", className)}>
      <CircleAlert className="mt-0.5 size-4 shrink-0" />
      <div>
        {e && Object.keys(e.fields).length ? (
          Object.values(e.fields).map((m) => <p key={m}>{m}</p>)
        ) : (
          <p>{e?.message ?? "Something went wrong. Try again."}</p>
        )}
        {e?.requestId && (e.status >= 500 || e.status === 0) && (
          <p className="mt-1 text-[12px] opacity-80">If you report this, mention request {e.requestId}.</p>
        )}
      </div>
    </div>
  );
}

// ---------- Dialog: the native element, so focus trapping and Escape come for free.

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  wide,
  required,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  /** A choice is needed: no close button, and Escape or a click outside does nothing. */
  required?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className="modal"
      style={wide ? { maxWidth: "min(880px, calc(100vw - 32px))" } : undefined}
      onCancel={(e) => {
        e.preventDefault();
        if (!required) onClose();
      }}
      onClick={(e) => !required && e.target === ref.current && onClose()}
    >
      <div className="card max-h-[calc(100dvh-48px)] overflow-y-auto p-6 sm:p-7">
        <div className="flex items-start justify-between gap-4">
          <h2 className="display text-[26px]">{title}</h2>
          {!required && (
            <button type="button" onClick={onClose} className="btn btn-ghost btn-icon -mr-2 -mt-1" aria-label="Close">
              <X className="size-4" />
            </button>
          )}
        </div>
        {description && <div className="mt-2 text-ink-2">{description}</div>}
        {children && <div className="mt-5">{children}</div>}
        {footer && <div className="mt-6 flex flex-wrap justify-end gap-2">{footer}</div>}
      </div>
    </dialog>
  );
}

// ---------- Menu: the native popover, placed under its button.

export function Menu({ label, trigger, children, triggerClassName }: { label: string; trigger: ReactNode; children: ReactNode; triggerClassName?: string }) {
  const id = useId();
  const btn = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  return (
    <>
      <button ref={btn} type="button" popoverTarget={id} aria-label={label} className={triggerClassName ?? "btn btn-ghost btn-icon"}>
        {trigger}
      </button>
      <div
        ref={pop}
        id={id}
        popover="auto"
        role="menu"
        className="menu"
        style={{ position: "fixed" }}
        onBeforeToggle={(e) => {
          if (e.newState !== "open" || !btn.current || !pop.current) return;
          const r = btn.current.getBoundingClientRect();
          pop.current.style.top = `${Math.min(r.bottom + 6, innerHeight - 80)}px`;
          pop.current.style.right = `${Math.max(8, innerWidth - r.right)}px`;
        }}
        onClick={(e) => (e.target as HTMLElement).closest("button,a") && pop.current?.hidePopover()}
      >
        {children}
      </div>
    </>
  );
}

export function MenuItem({ icon, children, danger, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { icon?: ReactNode; danger?: boolean }) {
  return (
    <button type="button" role="menuitem" className="menu-item" data-danger={danger || undefined} {...props}>
      {icon && <span className="text-ink-3 [&>svg]:size-4">{icon}</span>}
      {children}
    </button>
  );
}

// ---------- Segmented control with a sliding pill

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  id,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: ReactNode }[];
  id: string;
  className?: string;
}) {
  return (
    <div role="tablist" className={cx("inline-flex rounded-full bg-[rgb(21_23_28/0.06)] p-1", className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={o.value === value}
          onClick={() => onChange(o.value)}
          className={cx("relative h-8 flex-1 whitespace-nowrap rounded-full px-3.5 text-[13px] font-medium transition-colors", o.value === value ? "text-ink" : "text-ink-2 hover:text-ink")}
        >
          {o.value === value && <motion.span layoutId={`seg-${id}`} className="absolute inset-0 rounded-full bg-white shadow-card" />}
          <span className="relative">{o.label}</span>
        </button>
      ))}
    </div>
  );
}

// ---------- Toasts

type ToastItem = { id: number; message: string; tone?: "error"; action?: { label: string; run: () => void } };
let toasts: ToastItem[] = [];
let nextId = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const none: ToastItem[] = [];

export function toast(message: string, options: Omit<ToastItem, "id" | "message"> = {}) {
  const item = { id: ++nextId, message, ...options };
  toasts = [...toasts, item].slice(-3);
  emit();
  setTimeout(() => dismissToast(item.id), options.action ? 6500 : 3800);
}

function dismissToast(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

export function Toaster() {
  const items = useSyncExternalStore(
    (l) => (listeners.add(l), () => void listeners.delete(l)),
    () => toasts,
    () => none,
  );
  return (
    // Toasts sit under the header, clear of the floating bars at the bottom of the editor and review screens.
    <div className="pointer-events-none fixed inset-x-0 top-[68px] z-[60] flex flex-col items-center gap-2 px-4" aria-live="polite">
      <AnimatePresence initial={false}>
        {items.map((t) => (
          <motion.div
            key={t.id}
            layout
            initial={{ opacity: 0, y: -12, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -8, scale: 0.98, transition: { duration: 0.15 } }}
            className={cx(
              "pointer-events-auto flex items-center gap-3 rounded-full py-2.5 pl-5 pr-2.5 text-[14px] shadow-float",
              t.tone === "error" ? "bg-danger text-white" : "bg-ink text-white",
            )}
          >
            <span>{t.message}</span>
            {t.action ? (
              <button
                type="button"
                className="rounded-full bg-white/15 px-3 py-1 text-[13px] font-semibold hover:bg-white/25"
                onClick={() => {
                  t.action!.run();
                  dismissToast(t.id);
                }}
              >
                {t.action.label}
              </button>
            ) : (
              <span className="w-1" />
            )}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

// ---------- Text with the three inline marks. Never HTML: every span becomes a React element.

export function InlineText({ text, marks }: { text: string | null | undefined; marks?: string[] }) {
  if (!text) return null;
  return (
    <>
      {parseInline(text).map((s, i) => {
        let node: ReactNode = marks?.length ? <Marked text={s.text} words={marks} /> : s.text;
        if (s.bold) node = <strong className="font-semibold">{node}</strong>;
        if (s.italic) node = <em>{node}</em>;
        if (s.href)
          node = (
            <a href={s.href} target="_blank" rel="noopener noreferrer" className="underline decoration-rule-strong underline-offset-2 hover:decoration-ink">
              {node}
            </a>
          );
        return <Fragment key={i}>{node}</Fragment>;
      })}
    </>
  );
}

/** Wraps each occurrence of `words` in the highlighter swipe. */
export function Marked({ text, words, swipe = true }: { text: string; words: string[]; swipe?: boolean }) {
  const wanted = words.filter(Boolean);
  if (!wanted.length) return <>{text}</>;
  const escaped = wanted.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).sort((a, b) => b.length - a.length);
  const parts = text.split(new RegExp(`(${escaped.join("|")})`, "g"));
  return (
    <>
      {parts.map((p, i) =>
        i % 2 ? (
          <mark key={i} className={cx("marker", swipe && "marker-swipe")}>
            {p}
          </mark>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  );
}

// ---------- Background task progress

export function TaskWait({
  taskId,
  initial,
  steps,
  title,
  onDone,
}: {
  taskId: string;
  initial?: Task;
  steps: string[];
  title: string;
  onDone?: (task: Task) => void;
}) {
  const { data: task, error } = useTask(taskId, initial);
  const finished = task?.status === "succeeded" || task?.status === "failed";
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  useEffect(() => {
    if (finished && task) done.current?.(task);
  }, [finished, task]);

  const at = task?.status === "succeeded" ? steps.length : task?.step ? steps.indexOf(task.step) : -1;
  return (
    <div className="mx-auto w-full max-w-md">
      <div className="sheet relative overflow-hidden px-8 pb-8 pt-10">
        <div className="absolute inset-x-0 top-0 h-1 overflow-hidden bg-pencil-soft">
          <motion.div
            className="h-full bg-pencil"
            initial={{ width: "8%" }}
            animate={{ width: `${Math.max(8, ((at + 1) / (steps.length + 1)) * 100)}%` }}
            transition={{ type: "spring", stiffness: 80, damping: 20 }}
          />
        </div>
        <h1 className="display text-[30px]">{title}</h1>
        <ol className="mt-6 grid gap-3.5">
          {steps.map((step, i) => {
            const state = i < at ? "done" : i === at ? "now" : "later";
            return (
              <li key={step} className={cx("flex items-center gap-3 text-[15px] transition-colors duration-300", state === "later" ? "text-ink-3" : "text-ink")}>
                <span className="grid size-6 place-items-center">
                  {state === "done" ? (
                    <motion.span initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="grid size-5 place-items-center rounded-full bg-ink text-white">
                      <Check className="size-3" strokeWidth={3} />
                    </motion.span>
                  ) : state === "now" ? (
                    <Spinner className="size-5 text-pencil" />
                  ) : (
                    <span className="size-2 rounded-full bg-rule-strong" />
                  )}
                </span>
                {STEP_LABELS[step] ?? step}
              </li>
            );
          })}
        </ol>
        {task?.status === "queued" && <p className="mt-6 text-[13px] text-ink-3">Waiting to start…</p>}
        {isSlow(task) && (
          <p className="mt-6 rounded-xl bg-desk px-4 py-3 text-[13px] text-ink-2">
            This is taking longer than usual. You can leave this page; the work carries on and will be here when you come back.
          </p>
        )}
        {error && <ErrorNote error={error} className="mt-6" />}
      </div>
    </div>
  );
}

// ---------- Small pieces

export function Avatar({ name, className }: { name: string; className?: string }) {
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join("");
  return (
    <span className={cx("grid size-8 place-items-center rounded-full bg-ink text-[12px] font-semibold tracking-wide text-white", className)} aria-hidden>
      {initials || "?"}
    </span>
  );
}

export function PageHeader({ title, children, eyebrow }: { title: ReactNode; children?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && <div className="mb-2 text-[13px] text-ink-2">{eyebrow}</div>}
        <h1 className="display text-[40px] sm:text-[46px]">{title}</h1>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} />;
}

export function Notice({ children, tone = "neutral", icon, className }: { children: ReactNode; tone?: "neutral" | "marker" | "pencil"; icon?: ReactNode; className?: string }) {
  return (
    <div
      className={cx(
        "flex gap-3 rounded-2xl px-4 py-3 text-[14px]",
        tone === "marker" && "bg-[rgb(255_228_94/0.22)] text-marker-ink",
        tone === "pencil" && "bg-pencil-soft text-[#1a3bb8]",
        tone === "neutral" && "bg-sheet text-ink-2 shadow-card",
        className,
      )}
    >
      {icon && <span className="mt-0.5 shrink-0 [&>svg]:size-4">{icon}</span>}
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export function NotFound({ what = "page" }: { what?: string }) {
  return (
    <div className="mx-auto grid max-w-md place-items-center py-24 text-center">
      <title>{`${what[0].toUpperCase()}${what.slice(1)} not found · Resume Changer`}</title>
      <div className="sheet mb-8 h-40 w-32 rotate-[-4deg] p-4">
        <div className="h-2 w-16 rounded bg-rule" />
        <div className="mt-3 grid gap-1.5">
          {[80, 64, 72, 40].map((w) => (
            <div key={w} className="h-1.5 rounded bg-desk" style={{ width: `${w}%` }} />
          ))}
        </div>
      </div>
      <h1 className="display text-[34px]">This {what} isn&rsquo;t here</h1>
      <p className="mt-2 text-ink-2">It may have been deleted, or the link is wrong.</p>
      <LinkButton href="/dashboard" variant="primary" className="mt-6">
        Go to your resumes
      </LinkButton>
    </div>
  );
}
