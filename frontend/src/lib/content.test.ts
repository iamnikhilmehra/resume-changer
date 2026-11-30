// npm test. Checks the helpers whose mistakes would reach users: the inline parser (which must
// read text exactly as the backend does), link safety, partial dates, flag order and fresh IDs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { diffContent, entryDates, formatPartialDate, forSave, parseInline, safeHref, sortFlags, withNewIds } from "./content.ts";

const CASES = [
  "Built the order service in **FastAPI**, handling 2M requests a day",
  "4* rated on the store",
  "\\*not italic\\* and \\[not a link\\]",
  "***both***",
  "**bold *and italic* inside**",
  "*italic* then **bold**",
  "[GitHub](https://github.com/example) and [mail](mailto:a@example.com)",
  "[bad](javascript:alert)",
  "[bad](javascript:alert(1))",
  "** not bold **",
  "a * b * c",
  "**unclosed bold",
  "[**bold label**](https://x.io)",
  "back\\\\slash",
  "",
];

test("parser matches the backend's inline.py on every case", (t) => {
  const backend = fileURLToPath(new URL("../../../backend/", import.meta.url));
  const python = `${backend}.venv/Scripts/python.exe`;
  if (!existsSync(python)) return t.skip("backend .venv not installed");
  const script =
    "import json,sys\nfrom app.content.inline import parse\n" +
    "print(json.dumps([[{k:v for k,v in s.__dict__.items() if v not in (False,None)} for s in parse(c)] for c in json.load(sys.stdin)]))";
  const out = execFileSync(python, ["-c", script], { cwd: backend, input: JSON.stringify(CASES) }).toString();
  const expected: object[][] = JSON.parse(out);
  CASES.forEach((c, i) => {
    const ours = parseInline(c).map(({ text, bold, italic, href }) => ({ text, ...(bold && { bold }), ...(italic && { italic }), ...(href && { href }) }));
    assert.deepEqual(ours, expected[i], `case ${JSON.stringify(c)}`);
  });
});

test("only https, http and mailto links pass", () => {
  assert.equal(safeHref("https://a.io"), "https://a.io");
  assert.equal(safeHref("mailto:a@b.io"), "mailto:a@b.io");
  assert.equal(safeHref("javascript:alert(1)"), undefined);
  assert.equal(safeHref("data:text/html,hi"), undefined);
  assert.equal(safeHref(" https://a.io"), undefined);
});

test("partial dates read from the string, not through Date", () => {
  assert.equal(formatPartialDate("2024-06"), "Jun 2024");
  assert.equal(formatPartialDate("2024-01"), "Jan 2024");
  assert.equal(formatPartialDate("2024"), "2024");
  assert.equal(formatPartialDate(null), "");
  assert.equal(entryDates({ date_text: null, start_date: "2023-07", end_date: null, is_current: true }), "Jul 2023 – Present");
  assert.equal(entryDates({ date_text: "Summer 2022", start_date: "2022", end_date: null, is_current: false }), "Summer 2022");
});

test("flags sort into page order, general notes first", () => {
  const t = (s: string | null, e: string | null, b: string | null, field: string | null) => ({ section_id: s, entry_id: e, bullet_id: b, group_id: null, field });
  const content = {
    schema_version: 1,
    basics: { full_name: null, headline: null, email: null, phone: null, location: null, links: [] },
    sections: [
      { id: "s1", type: "summary", title: "Summary", hidden: false, text: "" },
      { id: "s2", type: "experience", title: "Experience", hidden: false, entries: [
        { id: "e1", bullets: [{ id: "b1" }, { id: "b2" }] },
        { id: "e2", bullets: [] },
      ] },
    ],
  } as never;
  const flags = [
    { id: "late", target: t("s2", "e2", null, "start_date") },
    { id: "bullet2", target: t("s2", "e1", "b2", "text") },
    { id: "email", target: t(null, null, null, "email") },
    { id: "general", target: t(null, null, null, null) },
    { id: "bullet1", target: t("s2", "e1", "b1", "text") },
    { id: "summary", target: t("s1", null, null, "text") },
  ] as never[];
  assert.deepEqual(sortFlags(content, flags).map((f: { id: string }) => f.id), ["general", "email", "summary", "bullet1", "bullet2", "late"]);
});

const entry = (id: string, title: string, bullets: string[], url: string | null = null) => ({
  id,
  title,
  organization: "Brightpath",
  location: null,
  start_date: null,
  end_date: null,
  date_text: null,
  is_current: false,
  note: null,
  url,
  hidden: false,
  bullets: bullets.map((text, i) => ({ id: `${id}-b${i}`, text, hidden: false })),
});
const resume = (summary: string, entries: ReturnType<typeof entry>[], links: { id: string; label: string; url: string }[] = []) =>
  ({
    schema_version: 1,
    basics: { full_name: "Asha Rao", headline: null, email: null, phone: null, location: null, links },
    sections: [
      { id: "s1", type: "summary", title: "Summary", hidden: false, text: summary },
      { id: "s2", type: "experience", title: "Experience", hidden: false, entries },
    ],
  }) as never;

test("saving leaves out unfinished or unsafe links and changes nothing else", () => {
  const links = [
    { id: "l1", label: "GitHub", url: "https://github.com/example" },
    { id: "l2", label: "Site", url: "https://" },
    { id: "l3", label: "Blog", url: "blog.example" },
    { id: "l4", label: "Bad", url: "javascript:alert(1)" },
  ];
  const content = resume("Backend developer.", [entry("e1", "Engineer", ["Built it"], "javascript:alert(1)"), entry("e2", "Intern", [], "https://ok.example")], links);
  type Shape = { basics: { links: { id: string }[] }; sections: { entries?: { url: string | null }[] }[] };
  const before = JSON.stringify(content);
  const saved = forSave(content) as unknown as Shape;
  assert.deepEqual(saved.basics.links.map((l) => l.id), ["l1"]);
  assert.deepEqual(saved.sections[1].entries!.map((e) => e.url), [null, "https://ok.example"]);
  assert.equal(JSON.stringify(content), before, "the screen's copy is not changed");
  // Apart from links, nothing is filled in or dropped (rule 3: empty stays empty).
  const rest = (c: unknown): Shape => {
    const o = JSON.parse(JSON.stringify(c)) as Shape;
    o.basics.links = [];
    o.sections = o.sections.map((s) => ({ ...s, entries: s.entries?.map((e) => ({ ...e, url: null })) }));
    return o;
  };
  assert.deepEqual(rest(saved), rest(content));
});

test("differences between two copies name what changed, was added and was removed", () => {
  const theirs = resume("Backend developer.", [entry("e1", "Engineer", ["Built the order service"]), entry("e2", "Intern", [])]);
  const mine = resume("Backend developer. Mentors two engineers.", [entry("e1", "Engineer", ["Built the order service", "Cut costs 20%"])]);
  const changes = diffContent(theirs, mine);
  const by = (kind: string) => changes.filter((c) => c.kind === kind).map((c) => [c.where, c.before ?? c.after]);
  assert.deepEqual(by("changed"), [["Summary", "Backend developer."]]);
  assert.deepEqual(by("added"), [["Experience · Engineer", "Cut costs 20%"]]);
  assert.deepEqual(by("removed"), [["Experience", "Intern · Brightpath"]]);
  assert.deepEqual(diffContent(mine, mine), []);
  // Contact details compare field by field: a new headline is one added line, not the whole block.
  const withHeadline = JSON.parse(JSON.stringify(mine));
  withHeadline.basics.headline = "Backend Developer";
  assert.deepEqual(diffContent(mine, withHeadline).map((c) => [c.kind, c.where, c.after]), [["added", "Headline", "Backend Developer"]]);
});

test("copies get fresh IDs everywhere", () => {
  const entry = { id: "e1", bullets: [{ id: "b1", text: "x" }], title: "id" };
  const copy = withNewIds(entry);
  assert.notEqual(copy.id, "e1");
  assert.notEqual(copy.bullets[0].id, "b1");
  assert.equal(copy.bullets[0].text, "x");
  assert.equal(copy.title, "id");
});
