// Writes src/lib/limits.json from the backend's saved API description, so the UI never
// hard-codes a limit. Run through `npm run types` after docs/openapi.json changes.
import { readFileSync, writeFileSync } from "node:fs";

const { schemas } = JSON.parse(readFileSync(new URL("../../docs/openapi.json", import.meta.url))).components;
const KEYS = ["minLength", "maxLength", "minItems", "maxItems"];
const limits = {};

for (const [schema, { properties = {} }] of Object.entries(schemas)) {
  for (const [prop, spec] of Object.entries(properties)) {
    const found = {};
    for (const part of [spec, ...(spec.anyOf ?? [])]) {
      for (const k of KEYS) if (part[k] !== undefined) found[k] = part[k];
      if (part.items?.maxLength !== undefined) found.itemMaxLength = part.items.maxLength;
    }
    if (Object.keys(found).length) limits[`${schema.replace(/-(Input|Output)$/, "")}.${prop}`] = found;
  }
}

writeFileSync(new URL("../src/lib/limits.json", import.meta.url), JSON.stringify(limits, null, 2) + "\n");
console.log(`limits.json: ${Object.keys(limits).length} fields`);
