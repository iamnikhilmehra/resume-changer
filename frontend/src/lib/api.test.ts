// npm test. safeNext decides where people land after signing in, so it must refuse every address
// off this site, and agree with the backend's safe_next, which guards the Google sign-in route.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { safeNext } from "./api.ts";

const CASES = [
  "/dashboard",
  "/resumes/abc/versions?v=2",
  "/",
  "//evil.example",
  "/\\evil.example",
  "\\\\evil.example",
  "https://evil.example",
  "javascript:alert(1)",
  "/with space",
  "/tab\there",
  "dashboard",
  "",
];

test("only paths on this site are kept", () => {
  assert.equal(safeNext("/resumes/abc/versions?v=2"), "/resumes/abc/versions?v=2");
  assert.equal(safeNext("//evil.example"), "/dashboard");
  assert.equal(safeNext("/\\evil.example"), "/dashboard");
  assert.equal(safeNext("https://evil.example"), "/dashboard");
  assert.equal(safeNext(null), "/dashboard");
  assert.equal(safeNext("//evil.example", "/new"), "/new");
});

test("safeNext matches the backend's safe_next on every case", (t) => {
  const backend = fileURLToPath(new URL("../../../backend/", import.meta.url));
  const python = `${backend}.venv/Scripts/python.exe`;
  if (!existsSync(python)) return t.skip("backend .venv not installed");
  const script = "import json,sys\nfrom app.api.account_routes import safe_next\nprint(json.dumps([safe_next(c) for c in json.load(sys.stdin)]))";
  const expected: string[] = JSON.parse(execFileSync(python, ["-c", script], { cwd: backend, input: JSON.stringify(CASES) }).toString());
  CASES.forEach((c, i) => assert.equal(safeNext(c), expected[i], `case ${JSON.stringify(c)}`));
});
