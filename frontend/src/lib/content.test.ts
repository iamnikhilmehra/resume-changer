// npm test. Checks the helpers whose mistakes would reach users: the inline parser (which must
// read text exactly as the backend does), link safety, partial dates, flag order and fresh IDs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { formatPartialDate, parseInline, safeHref, sortFlags, withNewIds, entryDates } from "./content.ts";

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

test("copies get fresh IDs everywhere", () => {
  const entry = { id: "e1", bullets: [{ id: "b1", text: "x" }], title: "id" };
  const copy = withNewIds(entry);
  assert.notEqual(copy.id, "e1");
  assert.notEqual(copy.bullets[0].id, "b1");
  assert.equal(copy.bullets[0].text, "x");
  assert.equal(copy.title, "id");
});
