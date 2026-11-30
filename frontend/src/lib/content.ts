// Pure helpers for the resume content shape. No React and no imports with side effects,
// so `npm test` can run them under plain Node.
import type { Basics, Entry, EntrySection, ResumeContent, ReviewFlag, Section, SkillGroup, SkillSection, Target, TextSection } from "./api";

// ---------- Inline text: **bold**, *italic*, [label](url). A port of backend/app/content/inline.py.

export type Span = { text: string; bold?: boolean; italic?: boolean; href?: string };

const LINK = /\[((?:\\.|[^[\]\\])+)\]\(([^()\s]+)\)/y;
const ALLOWED_LINK = /^(?:https?:\/\/|mailto:)[^\s<>"\u0000-\u001f\u007f-\u009f]+$/i;
const ESCAPABLE = "\\*[]";
const isSpace = (c: string | undefined) => c !== undefined && /\s/.test(c);
const starRun = (text: string, at: number) => {
  let n = 0;
  while (text[at + n] === "*") n++;
  return n;
};

/** The only way a user-supplied URL may reach an href: https, http and mailto. */
export function safeHref(url: string | null | undefined): string | undefined {
  return url && ALLOWED_LINK.test(url) ? url : undefined;
}

function closing(text: string, start: number, mark: string): number {
  if (start >= text.length || isSpace(text[start])) return -1;
  let at = start;
  while (at < text.length) {
    if (text[at] === "\\") {
      at += 2;
      continue;
    }
    if (text.startsWith(mark, at) && at > start && !isSpace(text[at - 1])) {
      const stars = starRun(text, at);
      if (mark === "**" && stars >= 2) return stars === 3 ? at + stars - 2 : at;
      if (mark === "*" && stars !== 2) return at;
    }
    at += text[at] === "*" ? starRun(text, at) : 1;
  }
  return -1;
}

function same(a: Span, b: Span) {
  return !!a.bold === !!b.bold && !!a.italic === !!b.italic && a.href === b.href;
}

function merge(spans: Span[]): Span[] {
  const out: Span[] = [];
  for (const span of spans) {
    if (!span.text) continue;
    const last = out[out.length - 1];
    if (last && same(last, span)) out[out.length - 1] = { ...last, text: last.text + span.text };
    else out.push(span);
  }
  return out;
}

export function parseInline(text: string, style: Span = { text: "" }): Span[] {
  const spans: Span[] = [];
  let plain = "";
  let at = 0;
  const flush = () => {
    spans.push({ ...style, text: plain });
    plain = "";
  };
  while (at < text.length) {
    const c = text[at];
    if (c === "\\" && at + 1 < text.length && ESCAPABLE.includes(text[at + 1])) {
      plain += text[at + 1];
      at += 2;
      continue;
    }
    if (c === "*") {
      const mark = text.startsWith("**", at) ? "**" : "*";
      const end = closing(text, at + mark.length, mark);
      if (end !== -1) {
        flush();
        spans.push(...parseInline(text.slice(at + mark.length, end), { ...style, [mark === "**" ? "bold" : "italic"]: true }));
        at = end + mark.length;
        continue;
      }
      const run = starRun(text, at);
      plain += "*".repeat(run);
      at += run;
      continue;
    }
    if (c === "[" && !style.href) {
      LINK.lastIndex = at;
      const link = LINK.exec(text);
      if (link && safeHref(link[2])) {
        flush();
        spans.push(...parseInline(link[1], { ...style, href: link[2] }));
        at = LINK.lastIndex;
        continue;
      }
    }
    plain += c;
    at++;
  }
  flush();
  return merge(spans);
}

export const plainText = (text: string | null | undefined) =>
  text ? parseInline(text).map((s) => s.text).join("") : "";

// ---------- Dates

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2024-06" → "Jun 2024". Read from the string: new Date("2024-06") is UTC midnight and shows as May west of UTC. */
export function formatPartialDate(value: string | null | undefined): string {
  if (!value) return "";
  const [year, month] = value.split("-");
  const m = Number(month);
  return m >= 1 && m <= 12 ? `${MONTHS[m - 1]} ${year}` : year;
}

export function entryDates(entry: Pick<Entry, "date_text" | "start_date" | "end_date" | "is_current">): string {
  if (entry.date_text) return entry.date_text;
  const start = formatPartialDate(entry.start_date);
  const end = entry.is_current ? "Present" : formatPartialDate(entry.end_date);
  return start && end ? `${start} – ${end}` : start || end;
}

// ---------- Making new things. IDs are made in the browser, as the guide asks.

export const newId = () => crypto.randomUUID();

export const blankBullet = () => ({ id: newId(), text: "", hidden: false });

export const blankEntry = (): Entry => ({
  id: newId(),
  hidden: false,
  title: null,
  organization: null,
  location: null,
  start_date: null,
  end_date: null,
  is_current: false,
  date_text: null,
  url: null,
  note: null,
  bullets: [],
});

export const blankGroup = (): SkillGroup => ({ id: newId(), name: null, skills: [], hidden: false });

export type SectionType = Section["type"];

export const SECTION_TYPES: { type: SectionType; title: string }[] = [
  { type: "summary", title: "Summary" },
  { type: "experience", title: "Experience" },
  { type: "education", title: "Education" },
  { type: "projects", title: "Projects" },
  { type: "skills", title: "Skills" },
  { type: "languages", title: "Languages" },
  { type: "certifications", title: "Certifications" },
  { type: "awards", title: "Awards" },
  { type: "publications", title: "Publications" },
  { type: "volunteering", title: "Volunteering" },
  { type: "custom", title: "Other" },
];

export function blankSection(type: SectionType): Section {
  const title = SECTION_TYPES.find((t) => t.type === type)!.title;
  const base = { id: newId(), title, hidden: false };
  if (type === "summary") return { ...base, type, text: "" };
  if (type === "skills" || type === "languages") return { ...base, type, groups: [blankGroup()] };
  return { ...base, type, entries: [blankEntry()] } as EntrySection;
}

/** A deep copy with fresh IDs everywhere, because no ID may appear twice in one resume. */
export function withNewIds<T>(value: T): T {
  if (Array.isArray(value)) return value.map(withNewIds) as T;
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value).map(([k, v]) => [k, k === "id" ? newId() : withNewIds(v)]),
    ) as T;
  }
  return value;
}

export const isEntrySection = (s: Section): s is EntrySection => "entries" in s;
export const isSkillSection = (s: Section): s is SkillSection => "groups" in s;
export const isTextSection = (s: Section): s is TextSection => s.type === "summary";

/** What title, organization and note mean in each kind of section (from the project guide). */
export const ENTRY_LABELS: Record<string, { title: string; organization: string; note: string }> = {
  experience: { title: "Job title", organization: "Company", note: "Note" },
  education: { title: "Degree", organization: "School", note: "Grade or GPA" },
  projects: { title: "Project name", organization: "Organization", note: "Tools used" },
  certifications: { title: "Certificate", organization: "Issuer", note: "Credential ID" },
  awards: { title: "Award", organization: "Given by", note: "Note" },
  publications: { title: "Title", organization: "Publisher", note: "Co-authors" },
  volunteering: { title: "Role", organization: "Organization", note: "Note" },
  custom: { title: "Title", organization: "Organization", note: "Note" },
};

/** Empty text in a field that can be null is stored as null, never as "" or placeholder text. */
export const orNull = (value: string) => (value.trim() === "" ? null : value);

/**
 * The content as it is sent to the server. A link still being typed ("https://" or "github.com")
 * stays on screen but is left out, so one unfinished link never blocks saving everything else.
 */
export function forSave(content: ResumeContent): ResumeContent {
  return {
    ...content,
    basics: { ...content.basics, links: content.basics.links.filter((l) => safeHref(l.url)) },
    sections: content.sections.map((s) =>
      isEntrySection(s) ? { ...s, entries: s.entries.map((e) => (e.url && !safeHref(e.url) ? { ...e, url: null } : e)) } : s,
    ),
  };
}

// ---------- Targets: pointers into the content, used by flags, evidence and suggestions.

export const BASICS_FIELDS = ["full_name", "headline", "email", "phone", "location", "links"] as const;

/** A DOM id for the field a target points at. Field components use the same function. */
export function fieldId(t: Partial<Target>): string {
  return ["f", t.section_id ?? "basics", t.entry_id ?? "", t.bullet_id ?? "", t.group_id ?? "", t.field ?? ""].join("~");
}

export const isGeneralNote = (t: Target) =>
  !t.section_id && !t.entry_id && !t.bullet_id && !t.group_id && !t.field;

/** Where a target sits in reading order, for sorting flags into page order. */
export function position(content: ResumeContent, t: Target): number[] {
  if (isGeneralNote(t)) return [-1];
  if (!t.section_id) {
    const i = BASICS_FIELDS.indexOf((t.field ?? "full_name") as (typeof BASICS_FIELDS)[number]);
    return [0, Math.max(i, 0)];
  }
  const s = content.sections.findIndex((x) => x.id === t.section_id);
  const section = content.sections[s];
  if (!section) return [9999];
  let inner = 0;
  let deeper = 0;
  if (isEntrySection(section) && t.entry_id) {
    inner = section.entries.findIndex((e) => e.id === t.entry_id) + 1;
    const entry = section.entries[inner - 1];
    if (entry && t.bullet_id) deeper = entry.bullets.findIndex((b) => b.id === t.bullet_id) + 1;
  }
  if (isSkillSection(section) && t.group_id) inner = section.groups.findIndex((g) => g.id === t.group_id) + 1;
  return [1, s, inner, deeper];
}

const compare = (a: number[], b: number[]) => {
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const d = (a[i] ?? -1) - (b[i] ?? -1);
    if (d) return d;
  }
  return 0;
};

/** Flags come in no particular order; the check screen walks them in page order. */
export function sortFlags(content: ResumeContent, flags: ReviewFlag[]): ReviewFlag[] {
  return [...flags].sort((a, b) => compare(position(content, a.target), position(content, b.target)));
}

/** Short readable text for what a target points at, for suggestion review and evidence. */
export function describeTarget(content: ResumeContent | null | undefined, t: Target): string {
  if (!content) return "";
  if (!t.section_id) {
    const field = (t.field ?? "") as keyof Basics;
    const value = content.basics[field];
    return typeof value === "string" ? value : "Contact details";
  }
  const section = content.sections.find((s) => s.id === t.section_id);
  if (!section) return "";
  if (isEntrySection(section) && t.entry_id) {
    const entry = section.entries.find((e) => e.id === t.entry_id);
    if (!entry) return section.title;
    if (t.bullet_id) return plainText(entry.bullets.find((b) => b.id === t.bullet_id)?.text);
    return [entry.title, entry.organization].filter(Boolean).join(", ") || section.title;
  }
  if (isSkillSection(section) && t.group_id) {
    const group = section.groups.find((g) => g.id === t.group_id);
    return group?.name || group?.skills.join(", ") || section.title;
  }
  if (isTextSection(section) && t.field === "text") return plainText(section.text);
  return section.title;
}

/** Labels for the children of a target, by ID, so a reorder suggestion can be read. */
export function childLabels(content: ResumeContent | null | undefined): Record<string, string> {
  const labels: Record<string, string> = {};
  if (!content) return labels;
  for (const section of content.sections) {
    labels[section.id] = section.title;
    if (isEntrySection(section))
      for (const entry of section.entries) {
        labels[entry.id] = [entry.title, entry.organization].filter(Boolean).join(", ") || "Untitled entry";
        for (const b of entry.bullets) labels[b.id] = plainText(b.text);
      }
    if (isSkillSection(section)) for (const g of section.groups) labels[g.id] = g.name || g.skills.join(", ");
  }
  return labels;
}

// ---------- Comparing two versions by ID

export type Change = { id: string; kind: "added" | "removed" | "changed"; where: string; before?: string; after?: string };

function flatten(content: ResumeContent): Map<string, { where: string; text: string }> {
  const map = new Map<string, { where: string; text: string }>();
  const b = content.basics;
  // One entry per contact field, so a new headline reads as that, not as the whole contact line changing.
  const basics = { full_name: "Name", headline: "Headline", email: "Email", phone: "Phone", location: "Location" } as const;
  for (const [field, where] of Object.entries(basics) as [keyof typeof basics, string][]) if (b[field]) map.set(`basics.${field}`, { where, text: b[field] });
  for (const l of b.links) map.set(`link.${l.id}`, { where: "Link", text: `${l.label} ${l.url}` });
  for (const s of content.sections) {
    const hidden = s.hidden ? " (hidden)" : "";
    if (isTextSection(s)) map.set(s.id, { where: s.title, text: plainText(s.text) + hidden });
    else map.set(s.id, { where: "Section", text: s.title + hidden });
    if (isEntrySection(s))
      for (const e of s.entries) {
        map.set(e.id, {
          where: s.title,
          text: [e.title, e.organization, e.location, entryDates(e), plainText(e.note)].filter(Boolean).join(" · ") + (e.hidden ? " (hidden)" : ""),
        });
        for (const bl of e.bullets)
          map.set(bl.id, { where: `${s.title} · ${e.title ?? e.organization ?? "entry"}`, text: plainText(bl.text) + (bl.hidden ? " (hidden)" : "") });
      }
    if (isSkillSection(s))
      for (const g of s.groups)
        map.set(g.id, { where: s.title, text: `${g.name ? g.name + ": " : ""}${g.skills.join(", ")}${g.hidden ? " (hidden)" : ""}` });
  }
  return map;
}

export function diffContent(before: ResumeContent, after: ResumeContent): Change[] {
  const a = flatten(before);
  const b = flatten(after);
  const changes: Change[] = [];
  for (const [id, x] of b) {
    const old = a.get(id);
    if (!old) changes.push({ id, kind: "added", where: x.where, after: x.text });
    else if (old.text !== x.text) changes.push({ id, kind: "changed", where: x.where, before: old.text, after: x.text });
  }
  for (const [id, x] of a) if (!b.has(id)) changes.push({ id, kind: "removed", where: x.where, before: x.text });
  return changes;
}
