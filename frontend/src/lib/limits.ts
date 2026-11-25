import fromApi from "./limits.json";

type Limit = { minLength?: number; maxLength?: number; minItems?: number; maxItems?: number; itemMaxLength?: number };
const L = fromApi as Record<string, Limit>;

/** Content limits, read from docs/openapi.json by `npm run types`. */
export const limits = {
  sections: L["ResumeContent.sections"]?.maxItems ?? 20,
  entries: L["EntrySection.entries"]?.maxItems ?? 30,
  bullets: L["Entry.bullets"]?.maxItems ?? 20,
  bulletText: L["Bullet.text"]?.maxLength ?? 600,
  summaryText: L["TextSection.text"]?.maxLength ?? 1500,
  groups: L["SkillSection.groups"]?.maxItems ?? 20,
  skills: L["SkillGroup.skills"]?.maxItems ?? 50,
  skillLength: L["SkillGroup.skills"]?.itemMaxLength ?? 100,
  links: L["Basics.links"]?.maxItems ?? 10,
  note: L["Entry.note"]?.maxLength ?? 600,
  field: L["Entry.title"]?.maxLength ?? 200,
  // ponytail: openapi.json carries only outer caps for these four; the backend checks the real
  // ranges in validators. Ask Nikhil to put them in the schema, then read them like the rest.
  resumeTitle: { min: 1, max: 120 },
  password: { min: L["SignupBody.password"]?.minLength ?? 10, max: L["SignupBody.password"]?.maxLength ?? 128 },
  summary: { min: 100, max: 10_000 },
  jobText: { min: 200, max: 20_000 },
  uploadBytes: 8 * 1024 * 1024,
};
