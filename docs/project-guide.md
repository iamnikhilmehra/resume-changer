# Resume Changer project guide

**Draft 5, 25 November 2026**

This guide is for the frontend developer. It covers what the app does, which screens it needs, and how the frontend talks to the backend.

The backend for most of this guide is built and tested, so you can develop against the real API. If something is awkward to use, raise it now, while it is still cheap to change.

## What we are building

Resume Changer helps people adapt their resume to a specific job. A user uploads a resume, pastes a job description, and gets suggested edits. They accept, change or reject each one, then download the result.

Most users will upload a Word or PDF file. Some will upload LaTeX, including projects exported from Overleaf. Users with no resume can pick a template and describe their work, and AI fills in the fields.

Three things make it different from a generic resume builder:

- **The AI only suggests.** Nothing changes until the user accepts it.
- **The AI does not invent facts.** Any number, skill or company that was not in the original is flagged.
- **Nothing is lost.** Every saved version can be restored, and users can see which version went to which company.

Not in the first release: payments, automatic job applications, and reading job descriptions from a link.

## Where things stand

Status is one of: Not started, In progress, Ready to integrate, Done.

| # | Milestone | Backend delivers | Frontend delivers | Backend status | Frontend status |
|---|---|---|---|---|---|
| 1 | Reading test | Proof that fields come out correctly from about 10 real Word and PDF resumes | Nothing | Not started: needs real resumes and an AI key | None needed |
| 2 | Accounts and editor | Sign-up, login, Word and PDF upload, field extraction, one template, PDF preview and download, versions | Login pages, dashboard, upload, check screen, editor, version history | Ready to integrate | Not started |
| 3 | Tailoring | Job description reading, requirement coverage, suggestions | Job description form, suggestion review | Ready to integrate | Not started |
| 4 | Word files keep their look | Editing text inside the uploaded Word file, Word download | "Keep my design" choice, page count warning | Ready to integrate | Not started |
| 5 | Templates and summary | More templates, resume from a written summary, Word download for template resumes | Template gallery, summary form | Ready to integrate | Not started |
| 6 | LaTeX and Overleaf | `.tex` and Overleaf zip upload, private templates, source editing | LaTeX upload, source editor, "Open in Overleaf" | In progress: upload works, keeping the design and source editing do not | Not started |
| 7 | Application tracker | Applications API | Tracker screen | Ready to integrate | Not started |

## Start here

The backend runs on your machine with no keys and no cost. Follow [backend/README.md](../backend/README.md), then open `http://localhost:8000/docs` to try every endpoint.

It starts with a stand-in AI made of simple rules. Results are rough, but every screen can be built and tested with it. Sign-up links are printed in the backend log.

A good order to build in:

1. **Login and sign-up pages.** Small, and needed first.
2. **The resume editor.** The largest piece of UI. The [sample resume](#sample-resume) shows the data.
3. **The check screen.** It reuses the editor's field components.
4. **The suggestion review screen.** The [sample tailoring](#sample-tailoring) shows the data.

Generate your types instead of copying them from here. This needs no running backend:

```bash
npx openapi-typescript docs/openapi.json -o src/types/api.ts
```

For tests, make accounts that can sign in at once, from the `backend` folder. The password is printed:

```bash
uv run python -m scripts.create_test_user tester@example.com
```

Two things to know when testing:

- **Address.** If your app does not run on `http://localhost:3000`, set `RC_APP_URL` in `backend/.env` to its address. Otherwise every change is refused with `forbidden_origin`.
- **Same input, same result.** The stand-in AI uses fixed rules, so tests can rely on what it returns.

There is no staging server yet.

## How it fits together

```text
Browser
   |   pages, plus /api/* calls to the same address
Frontend server
   |   forwards /api/* to the backend
Backend (Python, FastAPI)
   |-- PostgreSQL        users, resumes, versions, suggestions
   |-- File storage      uploads, PDFs, thumbnails
   |-- Background worker reads files, runs the AI, makes PDFs
```

What this means for the frontend:

- **Same address.** The browser only talks to the frontend's own address, and `/api/*` is forwarded to the backend. There is no cross-origin setup.
- **No tokens to handle.** Login sets a cookie that JavaScript cannot read. Requests send it automatically.
- **Slow work runs in the background.** Reading a file, tailoring and making a PDF return a task that you poll.

The stack is your choice. The suggestion is Next.js, TypeScript, Tailwind, shadcn/ui, TanStack Query, React Hook Form, CodeMirror for LaTeX, and pdf.js for previews. The one requirement is that `/api/*` is served from the same address as the pages. In Next.js:

```js
// next.config.mjs
const apiOrigin = process.env.API_ORIGIN ?? "http://localhost:8000";

export default {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};
```

## Words we use

| Word | Meaning |
|---|---|
| Resume | One document the user owns. It is either a **base** resume or a **tailored** copy made for one job. |
| Working copy | The current editable state of a resume. The editor saves it automatically. |
| Version | A saved snapshot of a resume. Versions are numbered from 1 and never change. |
| Template | A design that turns resume fields into a PDF. Built-in, or private to one user. |
| Import | An uploaded file or written summary that AI has turned into fields, waiting for the user to check it. |
| Job description | The text of a job posting the user pasted in. |
| Requirement | One thing the job asks for, taken from the job description. |
| Tailoring | One AI run that compares a resume with a job description and produces suggestions. |
| Suggestion | One proposed edit that the user accepts, edits or rejects. |
| Flag | A note that something needs a human look. |
| Task | A piece of background work that the frontend polls. |

## User journeys

**Upload a resume and tailor it (the main one)**

1. `/new`: choose a Word or PDF file.
2. `/imports/[id]`: wait while it is read, then compare the fields with the original and fix mistakes.
3. Confirm. The resume is created and opens at `/resumes/[id]`.
4. `/resumes/[id]/tailor`: paste a job description.
5. `/tailorings/[id]`: review the suggestions.
6. Apply. A tailored copy is created. The base resume stays as it was.
7. Download the file.

**Start without a resume**

1. `/templates`: pick a template.
2. `/new/summary`: describe their work in their own words.
3. `/imports/[id]`: the same check screen, with questions about anything missing.

**Edit by hand:** open `/resumes/[id]`, change fields, watch the preview, save a version.

**Go back:** open `/resumes/[id]/versions`, look at an older version, restore it.

**Track applications:** open `/applications`, record which version went to which company, update the status.

## Screens

| Route | Purpose | Main calls | Milestone |
|---|---|---|---|
| `/` | Landing page | `GET /templates` | 2 |
| `/signup`, `/login` | Account access, including Google | `/auth/*` | 2 |
| `/verify-email`, `/reset-password` | Opened from email links with `?token=`. Both ask for a password: the one chosen at sign-up, or a new one | `/auth/*` | 2 |
| `/forgot-password` | Ask for a reset link | `/auth/forgot-password` | 2 |
| `/dashboard` | Resumes, uploads waiting to be checked, usage left this month | `GET /resumes`, `GET /imports?status=needs_review`, `GET /me` | 2 |
| `/new` | Choose: upload, summary, or blank | `POST /imports`, `POST /resumes` | 2 |
| `/imports/[id]` | Check what was read | `GET /imports/{id}` | 2 |
| `/resumes/[id]` | Editor with live preview | `GET /resumes/{id}`, `PUT .../working`, `POST .../preview` | 2 |
| `/resumes/[id]/versions` | History, compare, restore, download | `GET .../versions` | 2 |
| `/settings` | Name, usage, delete account | `GET`, `PATCH`, `DELETE /me` | 2 |
| `/resumes/[id]/tailor` | Choose or paste a job description | `POST /job-descriptions`, `POST .../tailorings` | 3 |
| `/tailorings/[id]` | Review suggestions | `GET /tailorings/{id}` | 3 |
| `/templates` | Gallery | `GET /templates` | 5 |
| `/new/summary` | Describe your work | `POST /imports/from-summary` | 5 |
| `/applications` | Tracker | `GET /applications` | 7 |

Layout and visual design are yours. The three screens below have behavior that must be right.

### Check screen

Shown at `/imports/[id]`, after an upload or a summary.

- While `status` is `processing`, poll the task and show its `step` in plain words.
- When `status` is `needs_review`, show the original (`original_preview_url`, a PDF) beside the editable fields. On phones, use two tabs.
- `flags` mark fields that need a look. Highlight the field, show `message`, and offer a "Next thing to check" button that jumps to the next one. It needs no API call. Flags are not in page order, so sort them by where their field is. A flag whose `target` is all null is a general note: show it at the top. The backend does not record which flags are done, so keep that in the browser.
- Save edits with `PUT /imports/{id}/content` so a refresh loses nothing.
- `original_preview_url` is null for summaries and LaTeX, and for Word files when the backend has no LibreOffice. Show the fields at full width then.
- If `keep_look.available` is true, let the user choose between keeping their own design and using a template. If it is false, show `keep_look.reason` when there is one, and ask for a template.
- For PDF uploads, say clearly that the design will change because a PDF cannot be edited directly.
- The user can confirm with flags still open, but ask first.

### Editor

Shown at `/resumes/[id]`. Fields on one side, PDF preview on the other.

- Save the working copy automatically about 1 second after the last change, with `PUT /resumes/{id}/working`.
- After a successful save, request a preview. Ignore any preview whose `rev` is older than the one on screen.
- "Save version" creates a snapshot. Show "Unsaved changes" when `has_unsaved_changes` is true.
- If a save returns `409 stale_rev`, the resume was changed in another tab. Offer "Load the newer copy" and "Keep mine". For "Keep mine", send the save again with the `rev` from `details.current`.
- Downloads always use a saved version. If there are unsaved changes, offer "Save and download".
- Users can add, remove, reorder and hide sections, entries, bullets and skill groups.
- Hiding keeps the content but leaves it out of the PDF. It is different from deleting.

### Suggestion review

Shown at `/tailorings/[id]`.

- Show coverage as "9 of 14 requirements covered", with the list of requirements and their evidence. Do not turn it into a percentage or an ATS score.
- For each suggestion show the before and after text, the `reason`, and which requirements it helps.
- Actions: Accept, Edit, Reject. Each one saves immediately.
- "Accept all" uses `POST .../accept-unflagged`, which skips suggestions with flags.
- A suggestion with flags needs its own click. Show each flag's `message` beside the new text, for example: "PostgreSQL was not in your resume. Accept only if it is true."
- `gaps` are requirements with nothing to support them. Show the question and a link to the editor, so the user can add the experience themselves if they have it.
- "Apply" creates the tailored copy. Suggestions still pending count as rejected, so say so before applying.

## Resume data

Every resume, import and version uses the same content shape. IDs are UUID strings. When the user adds a section, entry, bullet, group or link, create the ID in the browser with `crypto.randomUUID()`.

IDs stay the same across versions and tailored copies, so you can compare two versions by ID. No ID may appear twice in one resume.

In inline text, a backslash before `*`, `[`, `]` or `\` makes it a plain character. An asterisk that does not close, as in "4* rated", is already plain.

```ts
type ID = string; // UUID
type PartialDate = string; // "2024" or "2024-06"
type InlineText = string; // plain text plus **bold**, *italic* and [label](https://url)

type ResumeContent = {
  schema_version: 1;
  basics: Basics;
  sections: Section[]; // in display order
};

type Basics = {
  full_name: string | null;
  headline: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  links: { id: ID; label: string; url: string }[];
};

type Section = TextSection | EntrySection | SkillSection;

type TextSection = {
  id: ID;
  type: "summary";
  title: string;
  hidden: boolean;
  text: InlineText;
};

type EntrySection = {
  id: ID;
  type:
    | "experience"
    | "education"
    | "projects"
    | "certifications"
    | "awards"
    | "publications"
    | "volunteering"
    | "custom";
  title: string;
  hidden: boolean;
  entries: Entry[];
};

type SkillSection = {
  id: ID;
  type: "skills" | "languages";
  title: string;
  hidden: boolean;
  groups: SkillGroup[];
};

type Entry = {
  id: ID;
  hidden: boolean;
  title: string | null;
  organization: string | null;
  location: string | null;
  start_date: PartialDate | null;
  end_date: PartialDate | null; // null when is_current is true
  is_current: boolean;
  date_text: string | null; // for dates like "Summer 2022"; shown instead of the dates when set
  url: string | null;
  note: InlineText | null;
  bullets: Bullet[];
};

type Bullet = { id: ID; text: InlineText; hidden: boolean };

type SkillGroup = { id: ID; name: string | null; skills: string[]; hidden: boolean };
```

What the entry fields mean in each kind of section:

| Section | `title` | `organization` | `note` |
|---|---|---|---|
| `experience` | Job title | Company | Usually empty |
| `education` | Degree | School | Grade or GPA |
| `projects` | Project name | Usually empty | Tools used |
| `certifications` | Certificate | Issuer | Credential ID |
| `awards` | Award | Given by | Usually empty |
| `publications` | Title | Publisher | Co-authors |
| `volunteering` | Role | Organization | Usually empty |
| `custom` | Anything | Anything | Anything |

Limits:

| Item | Limit |
|---|---|
| Sections in a resume | 20 |
| Entries in a section | 30 |
| Bullets in an entry | 20 |
| Bullet text | 600 characters |
| Summary section text | 1,500 characters |
| Skill groups in a section | 20 |
| Skills in a group | 50, each up to 100 characters |
| Links in basics | 10 |
| Other text fields | 200 characters, or 600 for `note` |
| Resume title | 1 to 120 characters |

### Sample resume

IDs are shortened here to make it easier to read.

```json
{
  "schema_version": 1,
  "basics": {
    "full_name": "Asha Rao",
    "headline": "Backend Developer",
    "email": "asha@example.com",
    "phone": null,
    "location": "Pune, India",
    "links": [{ "id": "l1", "label": "GitHub", "url": "https://github.com/example" }]
  },
  "sections": [
    {
      "id": "s1",
      "type": "summary",
      "title": "Summary",
      "hidden": false,
      "text": "Backend developer with three years of experience in **Python** services."
    },
    {
      "id": "s2",
      "type": "experience",
      "title": "Experience",
      "hidden": false,
      "entries": [
        {
          "id": "e1",
          "hidden": false,
          "title": "Software Engineer",
          "organization": "Brightpath Systems",
          "location": "Pune",
          "start_date": "2023-07",
          "end_date": null,
          "is_current": true,
          "date_text": null,
          "url": null,
          "note": null,
          "bullets": [
            { "id": "b1", "text": "Built the order service in **FastAPI**, handling 2M requests a day", "hidden": false },
            { "id": "b2", "text": "Worked on database performance", "hidden": false },
            { "id": "b3", "text": "Organised the team's weekly demo", "hidden": false }
          ]
        }
      ]
    },
    {
      "id": "s3",
      "type": "skills",
      "title": "Skills",
      "hidden": false,
      "groups": [{ "id": "k1", "name": "Languages", "skills": ["Python", "SQL"], "hidden": false }]
    }
  ]
}
```

## API conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Paths below leave it out. |
| Format | JSON with `snake_case` names. File upload uses `multipart/form-data`. |
| Unknown fields | Rejected with `validation_error`. |
| Dates and times | ISO 8601 in UTC, such as `2026-11-24T10:15:00Z`. |
| Login | An `rc_session` cookie set by the backend. On `401 not_signed_in`, go to `/login?next=...`. |
| Cookie | HttpOnly, SameSite Lax, path `/`, no domain, and Secure in production only. It lasts 30 days from login and is not extended by use. |
| Someone else's data | Returns `404`, never `403`. |
| Changes from another site | Refused with `forbidden_origin`. The browser's `Origin` must be the app's own address. |
| Size | JSON bodies can be up to 1 MB. |
| Work at once | Up to 20 unfinished tasks per person, then `rate_limited`. |
| Lists | `{ "items": [...], "next_cursor": "..." }`. Send `?limit=` and `?cursor=`. The default limit is 20, the maximum 100. |
| Repeat protection | Send an `Idempotency-Key` header (a new UUID per user action) on `POST /imports`, `POST /imports/from-summary` and `POST /resumes/{id}/tailorings`. Retrying with the same key does not start a second run. |
| File links | `GET /files/{id}`. Every `*_url` for a user's file is such a path, starting with `/api/v1/files/`. It needs the login cookie. Add `?download=1` to download it. Pictures and previews of built-in templates need no login. |

### Errors

Every error response has this body. `message` is safe to show to the user.

```ts
type ApiError = {
  code: string;
  message: string;
  fields?: Record<string, string>; // per-field messages, for validation_error
  details?: Record<string, unknown>;
  request_id: string; // show this when asking the user to report a problem
};

type ErrorResponse = { error: ApiError };
```

| HTTP | Code | When | What the UI should do |
|---|---|---|---|
| 401 | `not_signed_in` | No session, or it expired | Go to login, keep unsaved text |
| 401 | `invalid_credentials` | Wrong email or password, also when confirming an email | Show the message on the form |
| 400 | `bad_request` | The request could not be read | Treat as a bug |
| 403 | `forbidden_origin` | The change came from another site's address | Treat as a bug |
| 403 | `email_not_verified` | Right password, email not confirmed | Offer to resend the email |
| 404 | `not_found` | Missing, or not theirs | Show a not-found page |
| 405 | `method_not_allowed` | Wrong method for this path | Treat as a bug |
| 409 | `stale_rev` | Changed elsewhere. `details.current` holds the newer `WorkingCopy` or `Import` | Offer load or keep |
| 409 | `wrong_state` | Action does not fit the current status | Reload the item |
| 413 | `file_too_large` | Over 8 MB | Say the limit |
| 415 | `unsupported_file` | Not an accepted type, or the file has macros | List accepted types |
| 422 | `validation_error` | Bad input. See `fields` | Show messages beside the fields |
| 422 | `link_expired` | Email link is old or already used | Offer a new link |
| 422 | `file_unreadable` | Damaged or password-protected file | Ask for another file |
| 422 | `keep_look_unavailable` | Asked to keep a design we cannot edit | Ask for a template |
| 429 | `rate_limited` | Too many requests. See the `Retry-After` header | Wait, then allow retry |
| 429 | `usage_limit_reached` | Monthly limit used up. See `details.resets_at` | Say when it resets |
| 500 | `server_error` | Our fault | Offer retry, show `request_id` |
| 503 | `ai_unavailable` | The AI service is down | Offer retry |

A failed task can also have `not_found`, `file_unreadable`, `unsupported_file`, `ai_unavailable` or `server_error`, and these, which appear only there:

| Code | When | What the UI should do |
|---|---|---|
| `superseded` | A newer preview replaced this one | Ignore it |
| `pdf_unavailable` | This backend cannot make PDFs at all | Offer the Word download |
| `no_requirements` | The job description lists nothing to match | Ask for a fuller text |

Work that fails because of us or the file gives the monthly use back, up to five times a month of each kind. Deleting something while it is being worked on does not.

### Tasks

Slow endpoints return `202` with a task. Poll `GET /tasks/{id}` every 2 seconds until `status` is `succeeded` or `failed`. A task can already be `succeeded` in the first response, for example when a preview is cached.

After 2 minutes, tell the user it is taking longer than usual, and poll every 10 seconds. Tasks keep running if the user closes the page.

```ts
type Task = {
  id: ID;
  kind: "import" | "tailoring" | "preview" | "export";
  status: "queued" | "running" | "succeeded" | "failed";
  step: TaskStep | null;
  result: TaskResult | null; // set when succeeded
  error: ApiError | null; // set when failed
  created_at: string;
};

type TaskStep =
  // import
  | "reading_file"
  | "extracting_fields"
  | "checking_fields"
  // tailoring
  | "reading_job"
  | "matching"
  | "writing_suggestions"
  | "checking_facts";

type TaskResult =
  | { kind: "import"; import_id: ID }
  | { kind: "tailoring"; tailoring_id: ID }
  | { kind: "preview"; preview: Preview }
  | { kind: "export"; file: ExportFile };
```

| Method | Path | Returns |
|---|---|---|
| GET | `/tasks/{id}` | `{ task }` |

## API reference

### Account

Email links open frontend pages: `/verify-email?token=...` and `/reset-password?token=...`. The page reads the token, asks for the password, and sends both to the API. Confirming needs the password because anyone can sign up with someone else's address, and all the links reach the owner's mailbox. A wrong password gives `invalid_credentials` and does not use up the link. In local development the backend prints these links in its log.

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/auth/signup` | `{ name, email, password }` | `202`, always. Show "Check your email". |
| POST | `/auth/verify-email` | `{ token, password }`, the password chosen at sign-up | `{ user }` and signs in |
| POST | `/auth/resend-verification` | `{ email }` | `202`, always |
| POST | `/auth/login` | `{ email, password }` | `{ user }` |
| POST | `/auth/logout` | None | `204` |
| POST | `/auth/forgot-password` | `{ email }` | `202`, always |
| POST | `/auth/reset-password` | `{ token, password }` | `204`, then go to login |
| GET | `/auth/google/start?next=/dashboard` | None | Open as a normal link, not with fetch. Ends at `next`, or at `/login?error=google_failed`. |
| GET | `/me` | None | `{ user, usage }` |
| PATCH | `/me` | `{ name }` | `{ user }` |
| DELETE | `/me` | `{ confirm_email }` | `204`. Deletes the account and all its data. |

"Always" means the response is the same whether or not the email has an account, so nobody can use it to find out who has signed up. Passwords are 10 to 128 characters. Names are 1 to 100 characters, without links or the symbols `< > @ / \`.

Google sign-in works for Gmail addresses and for companies that use Google. Other addresses end at `google_failed`, so suggest signing up with a password there.

```ts
type User = {
  id: ID;
  name: string;
  email: string;
  has_password: boolean; // false for Google-only accounts
  created_at: string;
};

type Usage = {
  resets_at: string;
  tailorings: { used: number; limit: number };
  imports: { used: number; limit: number }; // uploads and summaries together
};
```

### Templates

Built-in templates are visible without login.

| Method | Path | Returns |
|---|---|---|
| GET | `/templates?scope=builtin` | List of `Template`. Use `scope=mine` for private ones. |
| GET | `/templates/{id}` | `{ template }` |

```ts
type Template = {
  id: ID;
  name: string;
  description: string;
  kind: "builtin" | "private";
  thumbnail_url: string;
  preview_pdf_url: string;
  author: string | null;
  license: string | null; // such as "MIT"
  source_url: string | null;
};
```

### Imports

Files can be up to 8 MB: `.docx`, `.doc`, `.pdf`, `.tex`, or a `.zip` from Overleaf. Files with macros, a password, or content that loads from elsewhere are refused. `.doc` needs LibreOffice on the backend.

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/imports` | Form data: `file` | `202 { import_id, task }` |
| POST | `/imports/from-summary` | `{ summary_text, template_id }` | `202 { import_id, task }` |
| GET | `/imports?status=needs_review` | None | List of `Import` with `content` set to null |
| GET | `/imports/{id}` | None | `{ import }` |
| PUT | `/imports/{id}/content` | `{ content, rev }` | `{ rev }` |
| POST | `/imports/{id}/confirm` | `{ title, render_mode, template_id }` | `201 { resume }` |
| DELETE | `/imports/{id}` | None | `204` |

`summary_text` is 100 to 10,000 characters. When `render_mode` is `original_file`, send `template_id` as null.

```ts
type RenderMode = "template" | "original_file";

type Import = {
  id: ID;
  status: "processing" | "needs_review" | "confirmed" | "failed";
  source: {
    kind: "docx" | "doc" | "pdf" | "tex" | "zip" | "summary";
    filename: string | null;
    size_bytes: number | null;
  };
  task_id: ID; // poll this after a refresh
  content: ResumeContent | null; // null while processing
  rev: number;
  flags: ReviewFlag[];
  original_preview_url: string | null; // PDF; null for summaries
  keep_look: { available: boolean; reason: string | null };
  resume_id: ID | null; // set after confirm
  error: ApiError | null;
  created_at: string;
};

type ReviewFlag = {
  id: ID;
  target: Target;
  reason: "unsure" | "missing" | "unreadable";
  message: string;
};

// Points at one place in the content. section_id is null for basics.
type Target = {
  section_id: ID | null;
  entry_id: ID | null;
  bullet_id: ID | null;
  group_id: ID | null;
  field: string | null; // such as "start_date" or "text"
};
```

### Resumes and versions

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/resumes?archived=false&kind=base` | None | List of `ResumeSummary`. Both filters are optional. |
| POST | `/resumes` | `{ title, template_id }` | `201 { resume }`, blank |
| GET | `/resumes/{id}` | None | `{ resume }` |
| PATCH | `/resumes/{id}` | `{ title, archived }`, either or both | `{ resume }` |
| DELETE | `/resumes/{id}` | None | `204`. Deletes its versions too. |
| POST | `/resumes/{id}/duplicate` | `{ title }` | `201 { resume }` |
| PUT | `/resumes/{id}/working` | `{ content, template_id, render_mode, rev }` | `{ working }` with the new `rev` |
| POST | `/resumes/{id}/preview` | `{ rev }` | `202 { task }` with a `Preview` |
| POST | `/resumes/{id}/versions` | `{ note }`, can be null | `201 { version }` |
| GET | `/resumes/{id}/versions` | None | List of `Version` with `content` set to null, newest first |
| GET | `/resumes/{id}/versions/{number}` | None | `{ version }` with content |
| POST | `/resumes/{id}/versions/{number}/restore` | None | `{ resume }`. Unsaved changes are saved as a version first. |
| POST | `/resumes/{id}/versions/{number}/exports` | `{ format }` | `202 { task }` with an `ExportFile` |

Send the `rev` you last received, for both saves and previews. If the server's copy has moved on, you get `409 stale_rev`. Saving exactly what is already stored is never a conflict, so a save can be retried safely. Every new resume, including a tailored copy, starts with version 1 already saved.

```ts
type ResumeSummary = {
  id: ID;
  title: string;
  kind: "base" | "tailored";
  base_resume_id: ID | null; // set on tailored copies
  job: JobRef | null; // set on tailored copies
  latest_version: number;
  thumbnail_url: string | null;
  archived: boolean;
  created_at: string;
  updated_at: string;
};

type Resume = ResumeSummary & { working: WorkingCopy };

type WorkingCopy = {
  content: ResumeContent;
  render_mode: RenderMode;
  template_id: ID | null;
  keep_look: { available: boolean; reason: string | null };
  rev: number;
  has_unsaved_changes: boolean; // differs from the latest version
  updated_at: string;
};

type Version = {
  number: number;
  origin: "import" | "manual" | "tailoring" | "restore";
  note: string | null;
  render_mode: RenderMode;
  template_id: ID | null;
  available_formats: ExportFormat[]; // only offer these
  page_count: number | null;
  content: ResumeContent | null;
  created_at: string;
};

type ExportFormat = "pdf" | "docx" | "tex";

type Preview = { rev: number; pdf_url: string; page_count: number; warnings: Warning[] };

type ExportFile = {
  url: string;
  filename: string;
  format: ExportFormat;
  page_count: number | null;
  warnings: Warning[];
  expires_at: string;
};

type Warning = {
  code:
    | "page_count_increased"
    | "text_order_suspect"
    | "characters_replaced"
    | "change_not_placed"
    | "design_replaced";
  message: string;
};

type JobRef = { id: ID; company: string | null; role_title: string | null };
```

Every resume can be downloaded as PDF and as Word. Show a button for each entry in `available_formats`, so a backend that cannot make one does not offer it.

To show an older version as a PDF, ask for a `pdf` export and open the file's `url` without `?download=1`. Offer it only when `available_formats` includes `pdf`; otherwise show the fields. Ask again each time instead of storing the `url`. An unchanged version reuses its finished file.

| Warning | Meaning |
|---|---|
| `page_count_increased` | More pages than the version before |
| `text_order_suspect` | Text read back from the PDF came out in the wrong order, so an employer's system may misread it |
| `characters_replaced` | Some characters, such as emoji, could not be printed |
| `change_not_placed` | A change could not be put into the user's own Word file. The message lists which |
| `design_replaced` | The PDF uses a template, because this backend has no LibreOffice to turn the user's own Word design into a PDF. The Word download has their design. Show this before the download |

In the user's own Word file, these changes cannot be placed: dates, links, a new entry or section, and a new order of entries or sections. Text edits, hiding, and adding or reordering bullets work.

### Job descriptions

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/job-descriptions` | None | List of `JobDescription` |
| POST | `/job-descriptions` | `{ text, company, role_title, source_url }` | `201 { job_description }` |
| GET | `/job-descriptions/{id}` | None | `{ job_description }` |
| PATCH | `/job-descriptions/{id}` | `{ company, role_title, source_url }`, any of them | `{ job_description }` |
| DELETE | `/job-descriptions/{id}` | None | `204` |

Only `text` is required (200 to 20,000 characters). A job description that an application uses cannot be deleted (`wrong_state`). If the company or role is left empty, the first tailoring fills it in from the text.

```ts
type JobDescription = JobRef & {
  text: string;
  source_url: string | null;
  requirements: Requirement[] | null; // null until the first tailoring
  created_at: string;
};

type Requirement = {
  id: ID;
  text: string;
  kind: "must" | "nice";
  category: "skill" | "experience" | "education" | "other";
};
```

### Tailoring

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/resumes/{id}/tailorings` | `{ job_description_id }` | `202 { tailoring_id, task }`. Unsaved changes are saved as a version first. |
| GET | `/resumes/{id}/tailorings` | None | List of `Tailoring` with empty `suggestions` |
| GET | `/tailorings/{id}` | None | `{ tailoring }` |
| PATCH | `/tailorings/{id}/suggestions/{suggestion_id}` | `{ decision, edited_text }` | `{ suggestion }` |
| POST | `/tailorings/{id}/accept-unflagged` | None | `{ tailoring }` |
| POST | `/tailorings/{id}/apply` | `{ title }` | `201 { resume }`, the tailored copy |
| POST | `/tailorings/{id}/discard` | None | `204` |

Send `edited_text` only when `decision` is `edited`, and only for `rewrite` and `add_skill`. Text the user types is their own, so it is not flagged.

```ts
type Tailoring = {
  id: ID;
  resume_id: ID;
  base_version: number;
  job_description_id: ID;
  status: "processing" | "ready" | "applied" | "discarded" | "failed";
  task_id: ID;
  coverage: Coverage | null; // null while processing
  suggestions: Suggestion[];
  gaps: Gap[];
  result_resume_id: ID | null; // set after apply
  error: ApiError | null;
  created_at: string;
};

type Coverage = {
  covered: number; // items with status "covered"
  total: number; // all requirements, must and nice
  items: {
    requirement_id: ID;
    status: "covered" | "partial" | "missing";
    evidence: Target[];
    note: string | null;
  }[];
};

type Gap = { requirement_id: ID; question: string };

type SuggestionBase = {
  id: ID;
  target: Target;
  reason: string;
  requirement_ids: ID[];
  flags: SuggestionFlag[];
  decision: "pending" | "accepted" | "edited" | "rejected";
  edited_text: string | null;
};

type Suggestion = SuggestionBase &
  (
    | { type: "rewrite"; before: string; after: string }
    | { type: "reorder"; before: ID[]; after: ID[] } // order of the target's children
    | { type: "hide" }
    | { type: "add_skill"; after: string } // target is a skill group
  );

type SuggestionFlag = {
  code: "new_number" | "new_skill" | "new_organization" | "new_claim";
  text: string; // the words to highlight in "after"; show the flag even if they are not found there
  message: string;
};
```

### Sample tailoring

This goes with the sample resume above. The job asks for Python APIs (`q1`), PostgreSQL tuning (`q2`) and Kubernetes (`q3`).

```json
{
  "id": "t1",
  "resume_id": "r1",
  "base_version": 3,
  "job_description_id": "j1",
  "status": "ready",
  "task_id": "x1",
  "coverage": {
    "covered": 1,
    "total": 3,
    "items": [
      {
        "requirement_id": "q1",
        "status": "covered",
        "evidence": [{ "section_id": "s2", "entry_id": "e1", "bullet_id": "b1", "group_id": null, "field": "text" }],
        "note": null
      },
      {
        "requirement_id": "q2",
        "status": "partial",
        "evidence": [{ "section_id": "s2", "entry_id": "e1", "bullet_id": "b2", "group_id": null, "field": "text" }],
        "note": "Mentions database performance but not which database."
      },
      { "requirement_id": "q3", "status": "missing", "evidence": [], "note": null }
    ]
  },
  "suggestions": [
    {
      "id": "g1",
      "type": "rewrite",
      "target": { "section_id": "s2", "entry_id": "e1", "bullet_id": "b2", "group_id": null, "field": "text" },
      "before": "Worked on database performance",
      "after": "Improved PostgreSQL query performance for the order service",
      "reason": "Names the database the job asks for.",
      "requirement_ids": ["q2"],
      "flags": [
        {
          "code": "new_skill",
          "text": "PostgreSQL",
          "message": "PostgreSQL was not in your resume. Accept only if it is true."
        }
      ],
      "decision": "pending",
      "edited_text": null
    },
    {
      "id": "g2",
      "type": "reorder",
      "target": { "section_id": "s2", "entry_id": "e1", "bullet_id": null, "group_id": null, "field": null },
      "before": ["b1", "b2", "b3"],
      "after": ["b2", "b1", "b3"],
      "reason": "Puts database work first, which the job stresses.",
      "requirement_ids": ["q2"],
      "flags": [],
      "decision": "pending",
      "edited_text": null
    },
    {
      "id": "g3",
      "type": "hide",
      "target": { "section_id": "s2", "entry_id": "e1", "bullet_id": "b3", "group_id": null, "field": null },
      "reason": "Not related to this job.",
      "requirement_ids": [],
      "flags": [],
      "decision": "rejected",
      "edited_text": null
    },
    {
      "id": "g4",
      "type": "add_skill",
      "target": { "section_id": "s3", "entry_id": null, "bullet_id": null, "group_id": "k1", "field": null },
      "after": "FastAPI",
      "reason": "Already in your experience, but missing from your skills.",
      "requirement_ids": ["q1"],
      "flags": [],
      "decision": "accepted",
      "edited_text": null
    }
  ],
  "gaps": [
    { "requirement_id": "q3", "question": "Have you used Kubernetes? If so, add where and how in the editor." }
  ],
  "result_resume_id": null,
  "error": null,
  "created_at": "2026-11-24T10:15:00Z"
}
```

### Applications

Milestone 7.

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/applications?status=applied` | None | List of `Application`. The filter is optional. |
| POST | `/applications` | `{ job_description_id, resume_id, version_number, status, applied_on, notes }` | `201 { application }` |
| PATCH | `/applications/{id}` | `{ status, applied_on, notes }`, any of them | `{ application }` |
| DELETE | `/applications/{id}` | None | `204` |

```ts
type Application = {
  id: ID;
  job: JobRef;
  resume: { id: ID; title: string } | null; // null if the resume was deleted
  version_number: number | null;
  status: "saved" | "applied" | "interviewing" | "offer" | "rejected" | "withdrawn";
  applied_on: string | null; // "2026-11-24"
  notes: string | null;
  updated_at: string;
};
```

### LaTeX source

Milestone 6. These endpoints will be added here before that milestone starts. The source editor appears only for resumes that came from a LaTeX upload.

## Rules the UI must follow

1. Never apply an AI edit without the user's action.
2. Never accept a flagged suggestion as part of a bulk action.
3. Leave empty fields empty. Do not save placeholder text such as "Your name" into the content.
4. Show requirement coverage as a count, never as an ATS score.
5. Treat all text as plain text apart from the three inline marks. Do not put resume or job description text into raw HTML.
6. Only allow `https://`, `http://` and `mailto:` in links.
7. Show the author and license on every built-in template.
8. Show page count and text order warnings before the download starts.
9. Keep what the user typed when a request fails.
10. Read limits and available formats from the API instead of writing them into the UI.

## Decisions

**Agreed**

- The API in this guide.
- The backend is Python. Frontend and backend are built by different people.
- Word and PDF are the main upload types. LaTeX is also accepted.
- Users can tailor to a job description, start from a template and a summary, and edit every field by hand.
- FastAPI and PostgreSQL for the backend.
- Applying a tailoring creates a separate tailored copy, so the base resume stays as it was.
- Login uses cookies, and the editor saves a working copy by itself.
- Every resume can be downloaded as PDF and as Word. A Word upload can keep its own design, and users who prefer a template can choose one.
- Five tailorings per user per month.
- The code is under the MIT license, and so is anything added to the repository.

**Assumed, and built this way**

- Ten uploads and summaries per user per month.
- Google sign-in is available once its keys are set.

**Still open**

| Question | Who decides | What to do meanwhile |
|---|---|---|
| Which frontend stack? | Frontend | Use whatever you prefer, as long as `/api/*` is on the same address |
| One repository or two? | Both | One repository with `frontend/` and `backend/` is suggested |
| Which templates come next? | Both | Three of our own are there: Classic, Modern and Compact. Overleaf's gallery cannot be copied in bulk, so others are picked by hand and their license checked. |

## Keeping this guide current

- This file, `docs/project-guide.md`, is the master copy.
- Agree an API change here first, then build it.
- `docs/openapi.json` is the authority on exact request and response shapes. A test keeps it in step with the code. This guide is the authority on screens, behavior and progress.
- Update the status table when a piece is ready to integrate or done.

| Date | Change |
|---|---|
| 24 November 2026 | Draft 1 |
| 24 November 2026 | Draft 2: backend built for milestones 2 to 5 and 7, and LaTeX reading. New error and warning codes. LaTeX uploads accepted |
| 24 November 2026 | Draft 3: confirming an email needs the password. Google sign-in only for addresses Google runs. Names cannot hold links |
| 24 November 2026 | Draft 4: saved API description, test accounts, cookie details, and how to show an older version |
| 25 November 2026 | Draft 5: every resume offers PDF and Word. New warning `design_replaced`. MIT license |
