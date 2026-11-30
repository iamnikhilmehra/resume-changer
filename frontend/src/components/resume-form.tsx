import { AnimatePresence, motion, Reorder, useDragControls } from "motion/react";
import type { Draft } from "immer";
import {
  ArrowDown,
  ArrowUp,
  Bold,
  Check,
  ChevronDown,
  Copy,
  Ellipsis,
  Eye,
  EyeOff,
  GripVertical,
  Highlighter,
  Italic,
  Link2,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { createContext, memo, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import type { Basics, Entry, EntrySection, ResumeContent, ReviewFlag, Section, SkillGroup, SkillSection, TextSection } from "@/lib/api";
import {
  blankBullet,
  blankEntry,
  blankGroup,
  blankSection,
  ENTRY_LABELS,
  entryDates,
  fieldId,
  isEntrySection,
  isSkillSection,
  newId,
  orNull,
  safeHref,
  SECTION_TYPES,
  withNewIds,
} from "@/lib/content";
import { limits } from "@/lib/limits";
import { cx, InlineText, Menu, MenuItem, toast } from "./ui";

export type EditContent = (recipe: (d: Draft<ResumeContent>) => void) => void;
type D = Draft<ResumeContent>;

type FormContext = {
  edit: EditContent;
  flagsAt: (id: string) => ReviewFlag[];
  checked?: Set<string>;
  onChecked?: (flagId: string) => void;
  open: Set<string>;
};
const Ctx = createContext<FormContext | null>(null);
const useForm = () => useContext(Ctx)!;

const sectionOf = (d: D, id: string) => d.sections.find((s) => s.id === id)!;
const entriesOf = (d: D, id: string) => (sectionOf(d, id) as Draft<EntrySection>).entries;
const entryOf = (d: D, sid: string, eid: string) => entriesOf(d, sid).find((e) => e.id === eid)!;
const groupsOf = (d: D, id: string) => (sectionOf(d, id) as Draft<SkillSection>).groups;
function move<T>(list: T[], from: number, to: number) {
  if (to < 0 || to >= list.length) return;
  const [item] = list.splice(from, 1);
  list.splice(to, 0, item);
}
const focusSoon = (id: string, atEnd = false) =>
  setTimeout(() => {
    const el = document.getElementById(id) as HTMLTextAreaElement | HTMLInputElement | null;
    el?.focus();
    if (atEnd && el) el.setSelectionRange(el.value.length, el.value.length);
  }, 0);

export function ResumeForm({
  content,
  edit,
  flags = [],
  checked,
  onChecked,
  openIds,
}: {
  content: ResumeContent;
  edit: EditContent;
  flags?: ReviewFlag[];
  checked?: Set<string>;
  onChecked?: (flagId: string) => void;
  openIds?: string[];
}) {
  const byField = useMemo(() => {
    const map = new Map<string, ReviewFlag[]>();
    for (const f of flags) {
      const k = fieldId(f.target);
      map.set(k, [...(map.get(k) ?? []), f]);
    }
    return map;
  }, [flags]);
  const open = useMemo(
    () => new Set([...flags.map((f) => f.target.entry_id ?? ""), ...(openIds ?? [])].filter(Boolean)),
    [flags, openIds],
  );
  const ctx = useMemo<FormContext>(
    () => ({ edit, flagsAt: (id) => byField.get(id) ?? [], checked, onChecked, open }),
    [edit, byField, checked, onChecked, open],
  );
  return (
    <Ctx.Provider value={ctx}>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
        <BasicsCard basics={content.basics} />
        <Reorder.Group
          axis="y"
          values={content.sections}
          onReorder={(next) =>
            edit((d) => {
              d.sections = next as D["sections"];
            })
          }
          className="grid grid-cols-[minmax(0,1fr)] gap-5"
        >
          {content.sections.map((s, i) => (
            <SectionCard key={s.id} section={s} index={i} count={content.sections.length} />
          ))}
        </Reorder.Group>
        <AddSection count={content.sections.length} />
      </div>
    </Ctx.Provider>
  );
}

// ---------- Flags shown beside the field they point at

function useFlagged(id: string) {
  const { flagsAt, checked } = useForm();
  return flagsAt(id).some((f) => !checked?.has(f.id));
}

function Flags({ id }: { id: string }) {
  const { flagsAt, checked, onChecked } = useForm();
  const list = flagsAt(id);
  if (!list.length) return null;
  return (
    <div className="mt-1.5 grid gap-1.5">
      {list.map((f) => {
        const ok = checked?.has(f.id);
        return (
          <div
            key={f.id}
            data-flag={f.id}
            className={cx("flex items-start gap-2 rounded-xl px-3 py-2 text-[13px]", ok ? "text-ink-3" : "bg-[rgb(255_228_94/0.24)] text-marker-ink")}
          >
            {ok ? <Check className="mt-0.5 size-3.5 shrink-0" /> : <Highlighter className="mt-0.5 size-3.5 shrink-0" />}
            <span className="flex-1">{f.message}</span>
            {onChecked && !ok && (
              <button type="button" onClick={() => onChecked(f.id)} className="shrink-0 font-semibold hover:underline">
                Looks right
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}

function TextField({
  id,
  value,
  onChange,
  placeholder,
  label,
  className,
  type = "text",
  max = limits.field,
}: {
  id: string;
  value: string | null;
  onChange: (v: string) => void;
  placeholder: string;
  label: string;
  className?: string;
  type?: string;
  max?: number;
}) {
  const flagged = useFlagged(id);
  const { flagsAt } = useForm();
  return (
    // In a row of fields, one with a note takes the whole row, so the note isn't squeezed into a column.
    <div className={cx("min-w-0", flagsAt(id).length > 0 && "sm:col-span-full")}>
      <input
        id={id}
        type={type}
        aria-label={label}
        className={cx("quiet", flagged && "flagged", className)}
        value={value ?? ""}
        placeholder={placeholder}
        maxLength={max}
        onChange={(e) => onChange(e.target.value)}
      />
      <Flags id={id} />
    </div>
  );
}

/** A text box for the three inline marks, with a small toolbar while focused. */
function InlineArea({
  id,
  value,
  onChange,
  placeholder,
  label,
  max,
  className,
  onKeyDown,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  label: string;
  max: number;
  className?: string;
  onKeyDown?: (e: React.KeyboardEvent<HTMLTextAreaElement>) => void;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const range = useRef<[number, number]>([0, 0]);
  const [focused, setFocused] = useState(false);
  const [linking, setLinking] = useState<string | null>(null);
  const flagged = useFlagged(id);

  function wrap(before: string, after: string, [s, e] = [ref.current!.selectionStart, ref.current!.selectionEnd]) {
    const selected = value.slice(s, e) || "text";
    onChange(value.slice(0, s) + before + selected + after + value.slice(e));
    setTimeout(() => {
      ref.current?.focus();
      ref.current?.setSelectionRange(s + before.length, s + before.length + selected.length);
    }, 0);
  }

  return (
    <div
      className="relative min-w-0"
      onFocus={() => setFocused(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) {
          setFocused(false);
          setLinking(null);
        }
      }}
    >
      <textarea
        ref={ref}
        id={id}
        rows={1}
        aria-label={label}
        className={cx("quiet", flagged && "flagged", className)}
        value={value}
        placeholder={placeholder}
        maxLength={max}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          const mod = e.metaKey || e.ctrlKey;
          if (mod && (e.key.toLowerCase() === "b" || e.key.toLowerCase() === "i")) {
            e.preventDefault();
            if (e.key.toLowerCase() === "b") wrap("**", "**");
            else wrap("*", "*");
          } else onKeyDown?.(e);
        }}
      />
      <AnimatePresence>
        {focused && (
          <motion.div
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, transition: { duration: 0.1 } }}
            className="frost-white absolute -top-10 right-0 z-10 flex items-center gap-0.5 rounded-full p-1 shadow-float"
            onMouseDown={(e) => linking === null && e.preventDefault()}
          >
            {linking === null ? (
              <>
                <ToolButton label="Bold (Ctrl+B)" onClick={() => wrap("**", "**")}>
                  <Bold />
                </ToolButton>
                <ToolButton label="Italic (Ctrl+I)" onClick={() => wrap("*", "*")}>
                  <Italic />
                </ToolButton>
                <ToolButton
                  label="Link"
                  onClick={() => {
                    range.current = [ref.current!.selectionStart, ref.current!.selectionEnd];
                    setLinking("https://");
                  }}
                >
                  <Link2 />
                </ToolButton>
                <span className="px-2 text-[12px] tabular-nums text-ink-3">
                  {value.length > max * 0.8 ? `${value.length}/${max}` : ""}
                </span>
              </>
            ) : (
              <form
                className="flex items-center gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!safeHref(linking)) return toast("Links must start with https://, http:// or mailto:", { tone: "error" });
                  wrap("[", `](${linking})`, range.current);
                  setLinking(null);
                }}
              >
                <input
                  autoFocus
                  aria-label="Link address"
                  className="h-7 w-52 rounded-full bg-desk px-3 text-[13px] outline-none"
                  value={linking}
                  onChange={(e) => setLinking(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key !== "Escape") return;
                    e.stopPropagation();
                    setLinking(null);
                    ref.current?.focus();
                  }}
                />
                <button type="submit" className="rounded-full bg-ink px-3 py-1 text-[12px] font-semibold text-white">
                  Add link
                </button>
              </form>
            )}
          </motion.div>
        )}
      </AnimatePresence>
      <Flags id={id} />
    </div>
  );
}

function ToolButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" title={label} aria-label={label} onClick={onClick} className="grid grid-cols-[minmax(0,1fr)] size-7 place-items-center rounded-full text-ink-2 hover:bg-desk hover:text-ink [&>svg]:size-3.5">
      {children}
    </button>
  );
}

function IconToggle({ hidden, onToggle, what }: { hidden: boolean; onToggle: () => void; what: string }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-pressed={hidden}
      title={hidden ? `Show ${what} in the PDF` : `Hide ${what} from the PDF`}
      aria-label={hidden ? `Show ${what} in the PDF` : `Hide ${what} from the PDF`}
      className={cx("btn btn-ghost btn-icon", hidden && "text-pencil")}
    >
      {hidden ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
    </button>
  );
}

function Handle({ controls, label }: { controls: ReturnType<typeof useDragControls>; label: string }) {
  return (
    <span
      onPointerDown={(e) => controls.start(e)}
      title={`Drag to reorder ${label}`}
      className="grid grid-cols-[minmax(0,1fr)] size-7 shrink-0 cursor-grab touch-none place-items-center rounded-lg text-ink-3 hover:bg-desk hover:text-ink-2 active:cursor-grabbing"
      aria-hidden
    >
      <GripVertical className="size-4" />
    </span>
  );
}

const dragStyle = { whileDrag: { scale: 1.01, boxShadow: "var(--shadow-float)", zIndex: 5 } } as const;

// ---------- Contact details

const BasicsCard = memo(function BasicsCard({ basics }: { basics: Basics }) {
  const { edit } = useForm();
  const set = (field: keyof Omit<Basics, "links">) => (v: string) =>
    edit((d) => {
      d.basics[field] = orNull(v);
    });
  const f = (field: string) => fieldId({ field });
  return (
    <section className="card p-6 sm:p-7" aria-label="Contact details">
      <TextField id={f("full_name")} label="Full name" placeholder="Your full name" value={basics.full_name} onChange={set("full_name")} className="display !text-[30px] leading-tight" />
      <TextField id={f("headline")} label="Headline" placeholder="Headline, such as Backend Developer" value={basics.headline} onChange={set("headline")} className="text-[16px] text-ink-2" />
      <div className="mt-2 grid grid-cols-[minmax(0,1fr)] gap-x-4 sm:grid-cols-3">
        <TextField id={f("email")} type="email" label="Email" placeholder="Email" value={basics.email} onChange={set("email")} />
        <TextField id={f("phone")} type="tel" label="Phone" placeholder="Phone" value={basics.phone} onChange={set("phone")} />
        <TextField id={f("location")} label="Location" placeholder="City, country" value={basics.location} onChange={set("location")} />
      </div>
      <div className="mt-3 grid grid-cols-[minmax(0,1fr)] gap-1.5" id={f("links")}>
        {basics.links.map((l, i) => (
          <div key={l.id} className="group flex items-start gap-2">
            <div className="w-32 shrink-0 sm:w-40">
              <TextField
                id={`link-label-${l.id}`}
                label="Link label"
                placeholder="Label, such as GitHub"
                value={l.label}
                onChange={(v) =>
                  edit((d) => {
                    d.basics.links[i].label = v;
                  })
                }
              />
            </div>
            <div className="flex-1">
              <LinkUrl
                value={l.url}
                onChange={(v) =>
                  edit((d) => {
                    d.basics.links[i].url = v;
                  })
                }
              />
            </div>
            <button
              type="button"
              aria-label={`Remove link ${l.label}`}
              className="btn btn-ghost btn-icon mt-0.5 opacity-60 group-hover:opacity-100"
              onClick={() =>
                edit((d) => {
                  d.basics.links.splice(i, 1);
                })
              }
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
        <Flags id={f("links")} />
        {basics.links.length < limits.links && (
          <button
            type="button"
            className="btn btn-ghost btn-sm -ml-3 justify-self-start"
            onClick={() => {
              const id = newId();
              edit((d) => {
                d.basics.links.push({ id, label: "", url: "https://" });
              });
              focusSoon(`link-label-${id}`);
            }}
          >
            <Plus className="size-4" /> Add a link
          </button>
        )}
      </div>
    </section>
  );
});

function LinkUrl({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const bad = value !== "" && value !== "https://" && !safeHref(value);
  return (
    <div>
      <input className="quiet" aria-label="Link address" aria-invalid={bad} value={value} placeholder="https://" onChange={(e) => onChange(e.target.value.trim())} />
      {bad && <p className="mt-1 text-[12px] text-danger">Not saved until it starts with https://, http:// or mailto:</p>}
    </div>
  );
}

// ---------- Sections

const SectionCard = memo(function SectionCard({ section, index, count }: { section: Section; index: number; count: number }) {
  const { edit } = useForm();
  const controls = useDragControls();
  const flagged = useFlagged(fieldId({ section_id: section.id }));
  const kind = SECTION_TYPES.find((t) => t.type === section.type)?.title;

  function remove() {
    edit((d) => {
      d.sections.splice(index, 1);
    });
    toast(`${section.title || "Section"} deleted`, {
      action: {
        label: "Undo",
        run: () =>
          edit((d) => {
            d.sections.splice(Math.min(index, d.sections.length), 0, section as D["sections"][number]);
          }),
      },
    });
  }

  return (
    <Reorder.Item
      value={section}
      dragListener={false}
      dragControls={controls}
      {...dragStyle}
      className={cx("card relative p-6 sm:p-7", flagged && "ring-2 ring-marker")}
      id={fieldId({ section_id: section.id })}
    >
      <div className={cx("transition-opacity", section.hidden && "opacity-50")}>
        <div className="-ml-2 mb-3 flex items-center gap-1.5">
          <Handle controls={controls} label="this section" />
          <input
            aria-label="Section title"
            className="quiet inline min-w-0 flex-1 text-[17px] font-semibold"
            value={section.title}
            maxLength={limits.field}
            placeholder={kind}
            onChange={(e) =>
              edit((d) => {
                sectionOf(d, section.id).title = e.target.value;
              })
            }
          />
          {section.hidden && <span className="rounded-full bg-desk px-2.5 py-0.5 text-[12px] text-ink-2">Hidden from PDF</span>}
          <IconToggle
            hidden={section.hidden}
            what="this section"
            onToggle={() =>
              edit((d) => {
                sectionOf(d, section.id).hidden = !section.hidden;
              })
            }
          />
          <Menu label="Section actions" trigger={<Ellipsis className="size-4" />}>
            <MenuItem icon={<ArrowUp />} disabled={index === 0} onClick={() => edit((d) => move(d.sections, index, index - 1))}>
              Move up
            </MenuItem>
            <MenuItem icon={<ArrowDown />} disabled={index === count - 1} onClick={() => edit((d) => move(d.sections, index, index + 1))}>
              Move down
            </MenuItem>
            <MenuItem icon={<Trash2 />} danger onClick={remove}>
              Delete section
            </MenuItem>
          </Menu>
        </div>
        <Flags id={fieldId({ section_id: section.id })} />
        {section.type === "summary" && <SummaryBody section={section as TextSection} />}
        {isEntrySection(section) && <EntryList section={section} />}
        {isSkillSection(section) && <GroupList section={section} />}
      </div>
    </Reorder.Item>
  );
});

function SummaryBody({ section }: { section: TextSection }) {
  const { edit } = useForm();
  return (
    <InlineArea
      id={fieldId({ section_id: section.id, field: "text" })}
      label="Summary"
      placeholder="Two or three sentences about your work"
      value={section.text}
      max={limits.summaryText}
      className="text-[15px] leading-relaxed"
      onChange={(v) =>
        edit((d) => {
          (sectionOf(d, section.id) as Draft<TextSection>).text = v;
        })
      }
    />
  );
}

function AddSection({ count }: { count: number }) {
  const { edit } = useForm();
  if (count >= limits.sections) return <p className="text-center text-[13px] text-ink-3">A resume can have up to {limits.sections} sections.</p>;
  return (
    <div className="flex justify-center">
      <Menu
        label="Add a section"
        triggerClassName="btn btn-secondary"
        trigger={
          <>
            <Plus className="size-4" /> Add a section
          </>
        }
      >
        {SECTION_TYPES.map((t) => (
          <MenuItem
            key={t.type}
            onClick={() => {
              const section = blankSection(t.type);
              edit((d) => {
                d.sections.push(section as D["sections"][number]);
              });
              setTimeout(() => document.getElementById(fieldId({ section_id: section.id }))?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
            }}
          >
            {t.title}
          </MenuItem>
        ))}
      </Menu>
    </div>
  );
}

// ---------- Entries

function EntryList({ section }: { section: EntrySection }) {
  const { edit } = useForm();
  const [fresh, setFresh] = useState<string | null>(null);
  return (
    <div>
      <Reorder.Group
        axis="y"
        values={section.entries}
        onReorder={(next) =>
          edit((d) => {
            (sectionOf(d, section.id) as Draft<EntrySection>).entries = next as Draft<Entry>[];
          })
        }
        className="grid grid-cols-[minmax(0,1fr)] divide-y divide-rule"
      >
        {section.entries.map((e, i) => (
          <EntryCard key={e.id} sectionId={section.id} type={section.type} entry={e} index={i} count={section.entries.length} startOpen={e.id === fresh} onDuplicate={setFresh} />
        ))}
      </Reorder.Group>
      {section.entries.length < limits.entries ? (
        <button
          type="button"
          className="btn btn-ghost btn-sm -ml-3 mt-2"
          onClick={() => {
            const entry = blankEntry();
            setFresh(entry.id);
            edit((d) => {
              entriesOf(d, section.id).push(entry);
            });
            focusSoon(fieldId({ section_id: section.id, entry_id: entry.id, field: "title" }));
          }}
        >
          <Plus className="size-4" /> Add an entry
        </button>
      ) : (
        <p className="mt-2 text-[13px] text-ink-3">Up to {limits.entries} entries in a section.</p>
      )}
    </div>
  );
}

const EntryCard = memo(function EntryCard({
  sectionId,
  type,
  entry,
  index,
  count,
  startOpen,
  onDuplicate,
}: {
  sectionId: string;
  type: string;
  entry: Entry;
  index: number;
  count: number;
  startOpen: boolean;
  onDuplicate: (id: string) => void;
}) {
  const { edit, open: forced } = useForm();
  const controls = useDragControls();
  const [open, setOpen] = useState(startOpen || forced.has(entry.id) || !entry.title);
  const labels = ENTRY_LABELS[type] ?? ENTRY_LABELS.custom;
  const base = { section_id: sectionId, entry_id: entry.id };
  const flagged = useFlagged(fieldId(base));
  const isOpen = open || forced.has(entry.id);
  const set = (field: "title" | "organization" | "location" | "date_text" | "url" | "note") => (v: string) =>
    edit((d) => {
      entryOf(d, sectionId, entry.id)[field] = orNull(v);
    });

  function remove() {
    edit((d) => {
      entriesOf(d, sectionId).splice(index, 1);
    });
    toast("Entry deleted", {
      action: {
        label: "Undo",
        run: () =>
          edit((d) => {
            entriesOf(d, sectionId).splice(index, 0, entry as Draft<Entry>);
          }),
      },
    });
  }

  return (
    <Reorder.Item value={entry} dragListener={false} dragControls={controls} {...dragStyle} className="relative bg-sheet py-3 first:pt-0" id={fieldId(base)}>
      <div className={cx("rounded-xl transition-opacity", entry.hidden && "opacity-50", flagged && "ring-2 ring-marker ring-offset-4")}>
        <div className="-ml-2 flex items-start gap-1.5">
          <Handle controls={controls} label="this entry" />
          <button type="button" onClick={() => setOpen(!isOpen)} aria-expanded={isOpen} className="flex min-w-0 flex-1 items-start gap-3 rounded-lg px-1 py-0.5 text-left hover:bg-desk/60">
            <div className="min-w-0 flex-1">
              <div className="truncate text-[15px] font-semibold">{entry.title || <span className="text-ink-3">{labels.title}</span>}</div>
              <div className="truncate text-[14px] text-ink-2">{[entry.organization, entry.location].filter(Boolean).join(" · ") || " "}</div>
            </div>
            <div className="shrink-0 pt-0.5 text-right text-[13px] tabular-nums text-ink-3">
              {entryDates(entry)}
              <div>{entry.bullets.length ? `${entry.bullets.length} ${entry.bullets.length === 1 ? "bullet" : "bullets"}` : ""}</div>
            </div>
            <ChevronDown className={cx("mt-1 size-4 shrink-0 text-ink-3 transition-transform", isOpen && "rotate-180")} />
          </button>
          <IconToggle
            hidden={entry.hidden}
            what="this entry"
            onToggle={() =>
              edit((d) => {
                entryOf(d, sectionId, entry.id).hidden = !entry.hidden;
              })
            }
          />
          <Menu label="Entry actions" trigger={<Ellipsis className="size-4" />}>
            <MenuItem icon={<ArrowUp />} disabled={index === 0} onClick={() => edit((d) => move(entriesOf(d, sectionId), index, index - 1))}>
              Move up
            </MenuItem>
            <MenuItem icon={<ArrowDown />} disabled={index === count - 1} onClick={() => edit((d) => move(entriesOf(d, sectionId), index, index + 1))}>
              Move down
            </MenuItem>
            <MenuItem
              icon={<Copy />}
              disabled={count >= limits.entries}
              onClick={() => {
                const copy = withNewIds(entry);
                onDuplicate(copy.id);
                edit((d) => {
                  entriesOf(d, sectionId).splice(index + 1, 0, copy);
                });
              }}
            >
              Duplicate
            </MenuItem>
            <MenuItem icon={<Trash2 />} danger onClick={remove}>
              Delete entry
            </MenuItem>
          </Menu>
        </div>
        <Flags id={fieldId(base)} />
        <AnimatePresence initial={false}>
          {isOpen && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ type: "spring", stiffness: 500, damping: 42 }}
              // Widened by the quiet inputs' 8px bleed, so the height animation's clipping doesn't cut them.
              className="-mx-2 overflow-hidden px-2"
            >
              <div className="grid grid-cols-[minmax(0,1fr)] gap-x-4 pt-3 sm:grid-cols-2">
                <TextField id={fieldId({ ...base, field: "title" })} label={labels.title} placeholder={labels.title} value={entry.title} onChange={set("title")} className="font-semibold" />
                <TextField id={fieldId({ ...base, field: "organization" })} label={labels.organization} placeholder={labels.organization} value={entry.organization} onChange={set("organization")} />
                <TextField id={fieldId({ ...base, field: "location" })} label="Location" placeholder="Location" value={entry.location} onChange={set("location")} />
                <div>
                  <TextField id={fieldId({ ...base, field: "url" })} label="Link" placeholder="Link (optional)" value={entry.url} onChange={set("url")} />
                  {entry.url && !safeHref(entry.url) && <p className="mt-1 text-[12px] text-danger">Not saved until it starts with https://, http:// or mailto:</p>}
                </div>
              </div>
              <DatesRow sectionId={sectionId} entry={entry} />
              <div className="mt-1">
                <InlineArea
                  id={fieldId({ ...base, field: "note" })}
                  label={labels.note}
                  placeholder={`${labels.note} (optional)`}
                  value={entry.note ?? ""}
                  max={limits.note}
                  className="text-[14px] text-ink-2"
                  onChange={set("note")}
                />
              </div>
              <BulletList sectionId={sectionId} entry={entry} />
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </Reorder.Item>
  );
});

function DatesRow({ sectionId, entry }: { sectionId: string; entry: Entry }) {
  const { edit } = useForm();
  const base = { section_id: sectionId, entry_id: entry.id };
  const [asText, setAsText] = useState(!!entry.date_text);
  const startFlagged = useFlagged(fieldId({ ...base, field: "start_date" }));
  const endFlagged = useFlagged(fieldId({ ...base, field: "end_date" }));
  const flagged = startFlagged || endFlagged;
  const update = (recipe: (e: Draft<Entry>) => void) => edit((d) => recipe(entryOf(d, sectionId, entry.id)));
  return (
    <div className="mt-1">
      <div className={cx("flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg", flagged && "flagged")}>
        {asText ? (
          <input
            id={fieldId({ ...base, field: "date_text" })}
            aria-label="Dates as text"
            className="quiet inline w-56"
            placeholder="Such as Summer 2022"
            value={entry.date_text ?? ""}
            maxLength={limits.field}
            onChange={(e) => update((x) => void (x.date_text = orNull(e.target.value)))}
          />
        ) : (
          <>
            <DateInput id={fieldId({ ...base, field: "start_date" })} label="Start" value={entry.start_date} onChange={(v) => update((x) => void (x.start_date = v))} />
            <span className="text-ink-3">–</span>
            {entry.is_current ? (
              <span className="px-2 text-[14px] text-ink-2">Present</span>
            ) : (
              <DateInput id={fieldId({ ...base, field: "end_date" })} label="End" value={entry.end_date} onChange={(v) => update((x) => void (x.end_date = v))} />
            )}
            <label className="ml-2 flex cursor-pointer items-center gap-2 text-[13px] text-ink-2">
              <input
                type="checkbox"
                className="size-4 accent-[var(--ink)]"
                checked={entry.is_current}
                onChange={(e) =>
                  update((x) => {
                    x.is_current = e.target.checked;
                    if (e.target.checked) x.end_date = null;
                  })
                }
              />
              I work here now
            </label>
          </>
        )}
        <button
          type="button"
          className="ml-auto text-[13px] text-ink-3 hover:text-ink"
          onClick={() => {
            if (asText) update((x) => void (x.date_text = null));
            setAsText(!asText);
          }}
        >
          {asText ? "Use months and years" : "Write dates as text"}
        </button>
      </div>
      <Flags id={fieldId({ ...base, field: "start_date" })} />
      <Flags id={fieldId({ ...base, field: "end_date" })} />
      <Flags id={fieldId({ ...base, field: "date_text" })} />
    </div>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2024" or "2024-06": a month that can be left out, and a year. */
function DateInput({ id, label, value, onChange }: { id: string; label: string; value: string | null; onChange: (v: string | null) => void }) {
  const [y = "", m = ""] = (value ?? "").split("-");
  const [year, setYear] = useState(y);
  const [month, setMonth] = useState(m);
  const [seen, setSeen] = useState(value);
  const compose = (yy: string, mm: string) => (/^\d{4}$/.test(yy) ? (mm ? `${yy}-${mm}` : yy) : null);
  if (value !== seen) {
    setSeen(value);
    if (value !== compose(year, month)) {
      setYear(y);
      setMonth(m);
    }
  }
  return (
    <span className="inline-flex items-center">
      <select aria-label={`${label} month`} className="quiet inline w-[76px] text-[14px]" value={month} onChange={(e) => (setMonth(e.target.value), onChange(compose(year, e.target.value)))}>
        <option value="">Month</option>
        {MONTHS.map((n, i) => (
          <option key={n} value={String(i + 1).padStart(2, "0")}>
            {n}
          </option>
        ))}
      </select>
      <input
        id={id}
        aria-label={`${label} year`}
        inputMode="numeric"
        placeholder="Year"
        maxLength={4}
        className="quiet inline w-[64px] text-[14px] tabular-nums"
        value={year}
        onChange={(e) => {
          const v = e.target.value.replace(/\D/g, "");
          setYear(v);
          onChange(compose(v, month));
        }}
      />
    </span>
  );
}

// ---------- Bullets

function BulletList({ sectionId, entry }: { sectionId: string; entry: Entry }) {
  const { edit } = useForm();
  const bulletsOf = (d: D) => entryOf(d, sectionId, entry.id).bullets;
  const idOf = (bulletId: string) => fieldId({ section_id: sectionId, entry_id: entry.id, bullet_id: bulletId, field: "text" });

  function addAfter(index: number) {
    if (entry.bullets.length >= limits.bullets) return toast(`An entry can have up to ${limits.bullets} bullets.`);
    const bullet = blankBullet();
    edit((d) => {
      bulletsOf(d).splice(index + 1, 0, bullet);
    });
    focusSoon(idOf(bullet.id));
  }

  return (
    <div className="mt-2">
      <Reorder.Group
        axis="y"
        values={entry.bullets}
        onReorder={(next) =>
          edit((d) => {
            entryOf(d, sectionId, entry.id).bullets = next;
          })
        }
        className="grid grid-cols-[minmax(0,1fr)] gap-0.5"
      >
        {entry.bullets.map((b, i) => (
          <BulletRow
            key={b.id}
            bullet={b}
            id={idOf(b.id)}
            onChange={(v) =>
              edit((d) => {
                bulletsOf(d)[i].text = v;
              })
            }
            onToggle={() =>
              edit((d) => {
                bulletsOf(d)[i].hidden = !b.hidden;
              })
            }
            onRemove={() => {
              edit((d) => {
                bulletsOf(d).splice(i, 1);
              });
              if (i > 0) focusSoon(idOf(entry.bullets[i - 1].id), true);
            }}
            onKeyDown={(e) => {
              const el = e.currentTarget;
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                addAfter(i);
              } else if (e.key === "Backspace" && el.value === "" && entry.bullets.length > 0) {
                e.preventDefault();
                edit((d) => {
                  bulletsOf(d).splice(i, 1);
                });
                if (i > 0) focusSoon(idOf(entry.bullets[i - 1].id), true);
              } else if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
                e.preventDefault();
                edit((d) => move(bulletsOf(d), i, e.key === "ArrowUp" ? i - 1 : i + 1));
                focusSoon(idOf(b.id));
              }
            }}
          />
        ))}
      </Reorder.Group>
      <button type="button" className="btn btn-ghost btn-sm -ml-3 mt-1" onClick={() => addAfter(entry.bullets.length - 1)} disabled={entry.bullets.length >= limits.bullets}>
        <Plus className="size-4" /> Add a bullet
      </button>
    </div>
  );
}

function BulletRow({
  bullet,
  id,
  onChange,
  onToggle,
  onRemove,
  onKeyDown,
}: {
  bullet: { id: string; text: string; hidden: boolean };
  id: string;
  onChange: (v: string) => void;
  onToggle: () => void;
  onRemove: () => void;
  onKeyDown: (e: React.KeyboardEvent<HTMLTextAreaElement>) => void;
}) {
  const controls = useDragControls();
  return (
    <Reorder.Item value={bullet} dragListener={false} dragControls={controls} {...dragStyle} className="group relative flex items-start gap-1 rounded-lg bg-sheet">
      <span className="opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
        <Handle controls={controls} label="this bullet" />
      </span>
      <span className={cx("mt-[15px] size-1.5 shrink-0 rounded-full bg-ink-2", bullet.hidden && "opacity-30")} aria-hidden />
      <div className={cx("min-w-0 flex-1 pl-2", bullet.hidden && "opacity-50")}>
        <InlineArea id={id} label="Bullet" placeholder="What you did and what came of it" value={bullet.text} max={limits.bulletText} onChange={onChange} onKeyDown={onKeyDown} />
      </div>
      <span className="flex opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
        <IconToggle hidden={bullet.hidden} what="this bullet" onToggle={onToggle} />
        <button type="button" aria-label="Delete bullet" title="Delete bullet" className="btn btn-ghost btn-icon" onClick={onRemove}>
          <Trash2 className="size-4" />
        </button>
      </span>
    </Reorder.Item>
  );
}

// ---------- Skill groups

function GroupList({ section }: { section: SkillSection }) {
  const { edit } = useForm();
  return (
    <div>
      <Reorder.Group
        axis="y"
        values={section.groups}
        onReorder={(next) =>
          edit((d) => {
            (sectionOf(d, section.id) as Draft<SkillSection>).groups = next as Draft<SkillGroup>[];
          })
        }
        className="grid grid-cols-[minmax(0,1fr)] gap-2"
      >
        {section.groups.map((g, i) => (
          <GroupRow key={g.id} sectionId={section.id} group={g} index={i} />
        ))}
      </Reorder.Group>
      {section.groups.length < limits.groups && (
        <button
          type="button"
          className="btn btn-ghost btn-sm -ml-3 mt-2"
          onClick={() =>
            edit((d) => {
              groupsOf(d, section.id).push(blankGroup());
            })
          }
        >
          <Plus className="size-4" /> Add a group
        </button>
      )}
    </div>
  );
}

function GroupRow({ sectionId, group, index }: { sectionId: string; group: SkillGroup; index: number }) {
  const { edit } = useForm();
  const controls = useDragControls();
  const base = { section_id: sectionId, group_id: group.id };
  const flagged = useFlagged(fieldId(base));
  const update = (recipe: (g: Draft<SkillGroup>) => void) => edit((d) => recipe(groupsOf(d, sectionId)[index]));
  return (
    <Reorder.Item value={group} dragListener={false} dragControls={controls} {...dragStyle} className="group rounded-xl bg-sheet" id={fieldId(base)}>
      {/* On phones the chips wrap onto their own line under the group name. */}
      <div className={cx("flex flex-wrap items-start gap-1.5 rounded-xl sm:flex-nowrap", group.hidden && "opacity-50", flagged && "flagged")}>
        <span className="-ml-2 pt-1">
          <Handle controls={controls} label="this group" />
        </span>
        <div className="min-w-0 flex-1 sm:w-36 sm:flex-none">
          <input
            aria-label="Group name"
            className="quiet text-[14px] font-medium"
            placeholder="Group name"
            maxLength={limits.field}
            value={group.name ?? ""}
            onChange={(e) => update((g) => void (g.name = orNull(e.target.value)))}
          />
        </div>
        <div className="order-3 basis-full sm:order-none sm:basis-0 sm:flex-1">
          <Chips
            values={group.skills}
            onChange={(skills) => update((g) => void (g.skills = skills))}
            label={group.name ? `Skills in ${group.name}` : "Skills"}
          />
        </div>
        <span className="order-2 flex opacity-100 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 sm:order-none sm:opacity-0">
          <IconToggle hidden={group.hidden} what="this group" onToggle={() => update((g) => void (g.hidden = !group.hidden))} />
          <button
            type="button"
            aria-label="Delete group"
            className="btn btn-ghost btn-icon"
            onClick={() =>
              edit((d) => {
                groupsOf(d, sectionId).splice(index, 1);
              })
            }
          >
            <Trash2 className="size-4" />
          </button>
        </span>
      </div>
      <Flags id={fieldId(base)} />
    </Reorder.Item>
  );
}

function Chips({ values, onChange, label }: { values: string[]; onChange: (v: string[]) => void; label: string }) {
  const [text, setText] = useState("");
  function add(raw: string) {
    const next = [...values];
    for (const part of raw.split(/[,\n]/)) {
      const s = part.trim().slice(0, limits.skillLength);
      if (s && !next.includes(s) && next.length < limits.skills) next.push(s);
    }
    onChange(next);
    setText("");
  }
  return (
    <div className="flex min-h-[38px] min-w-0 flex-1 flex-wrap items-center gap-1.5 rounded-lg px-1 py-1" role="group" aria-label={label}>
      <AnimatePresence initial={false}>
        {values.map((s) => (
          <motion.span
            layout
            key={s}
            initial={{ opacity: 0, scale: 0.85 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.85, transition: { duration: 0.12 } }}
            className="inline-flex items-center gap-1 rounded-full bg-desk py-1 pl-3 pr-1.5 text-[13px]"
          >
            {s}
            <button type="button" aria-label={`Remove ${s}`} className="grid grid-cols-[minmax(0,1fr)] size-4 place-items-center rounded-full text-ink-3 hover:bg-rule hover:text-ink" onClick={() => onChange(values.filter((v) => v !== s))}>
              <X className="size-3" />
            </button>
          </motion.span>
        ))}
      </AnimatePresence>
      <input
        aria-label={`Add to ${label}`}
        className="min-w-[120px] flex-1 bg-transparent px-2 py-1 text-[14px] outline-none placeholder:text-ink-3"
        placeholder={values.length ? "Add more" : "Type a skill, then Enter"}
        value={text}
        onChange={(e) => (e.target.value.includes(",") ? add(e.target.value) : setText(e.target.value))}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add(text);
          } else if (e.key === "Backspace" && !text && values.length) onChange(values.slice(0, -1));
        }}
        onBlur={() => text && add(text)}
        onPaste={(e) => {
          const t = e.clipboardData.getData("text");
          if (/[,\n]/.test(t)) {
            e.preventDefault();
            add(t);
          }
        }}
      />
    </div>
  );
}

// ---------- A read-only page, for versions and suggestion context

export function ResumeSheet({ content, className }: { content: ResumeContent; className?: string }) {
  const b = content.basics;
  return (
    <article className={cx("sheet px-8 py-9 text-[13px] leading-relaxed sm:px-10", className)}>
      <header className="text-center">
        <h2 className="display text-[28px]">{b.full_name || "Your name"}</h2>
        {b.headline && <p className="mt-1 text-ink-2">{b.headline}</p>}
        <p className="mt-1 text-[12px] text-ink-3">{[b.email, b.phone, b.location, ...b.links.map((l) => l.label)].filter(Boolean).join("  ·  ")}</p>
      </header>
      {content.sections
        .filter((s) => !s.hidden)
        .map((s) => (
          <section key={s.id} className="mt-5">
            <h3 className="border-b border-rule pb-1 text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-2">{s.title}</h3>
            {s.type === "summary" && (
              <p className="mt-2">
                <InlineText text={(s as TextSection).text} />
              </p>
            )}
            {isEntrySection(s) &&
              s.entries
                .filter((e) => !e.hidden)
                .map((e) => (
                  <div key={e.id} className="mt-2.5">
                    <div className="flex justify-between gap-4">
                      <span>
                        <span className="font-semibold">{e.title}</span>
                        {e.organization && <span className="text-ink-2">{e.title ? ", " : ""}{e.organization}</span>}
                      </span>
                      <span className="shrink-0 text-ink-3">{entryDates(e)}</span>
                    </div>
                    {e.note && (
                      <p className="text-ink-2">
                        <InlineText text={e.note} />
                      </p>
                    )}
                    <ul className="mt-1 list-disc pl-5">
                      {e.bullets
                        .filter((x) => !x.hidden)
                        .map((x) => (
                          <li key={x.id}>
                            <InlineText text={x.text} />
                          </li>
                        ))}
                    </ul>
                  </div>
                ))}
            {isSkillSection(s) && (
              <div className="mt-2 grid grid-cols-[minmax(0,1fr)] gap-0.5">
                {s.groups
                  .filter((g) => !g.hidden)
                  .map((g) => (
                    <p key={g.id}>
                      {g.name && <span className="font-semibold">{g.name}: </span>}
                      {g.skills.join(", ")}
                    </p>
                  ))}
              </div>
            )}
          </section>
        ))}
    </article>
  );
}
