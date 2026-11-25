import type { components } from "./api-types";

type S = components["schemas"];
export type ResumeContent = S["ResumeContent-Output"];
export type Section = ResumeContent["sections"][number];
export type TextSection = S["TextSection"];
export type EntrySection = S["EntrySection"];
export type SkillSection = S["SkillSection"];
export type Entry = S["Entry"];
export type Bullet = S["Bullet"];
export type SkillGroup = S["SkillGroup"];
export type Basics = S["Basics-Output"];
export type Target = S["Target"];
export type ReviewFlag = S["ReviewFlag"];
export type Import = S["ImportOut"];
export type Resume = S["ResumeOut"];
export type ResumeSummary = S["ResumeSummary"];
export type WorkingCopy = S["WorkingCopy"];
export type RenderMode = WorkingCopy["render_mode"];
export type Version = S["VersionOut"];
export type ExportFormat = Version["available_formats"][number];
export type ExportFile = S["ExportFile"];
export type Preview = S["Preview"];
export type Warning = S["WarningOut"];
export type Task = S["TaskOut"];
export type Template = S["TemplateOut"];
export type Tailoring = S["TailoringOut"];
export type Suggestion = Tailoring["suggestions"][number];
export type Coverage = S["Coverage"];
export type Job = S["JobOut"];
export type Requirement = S["Requirement"];
export type Application = S["ApplicationOut"];
export type ApplicationStatus = Application["status"];
export type User = S["UserOut"];
export type Usage = S["Usage"];
export type Me = S["MeResponse"];
export type Page<T> = { items: T[]; next_cursor: string | null };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId = "",
    public fields: Record<string, string> = {},
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

type Body = { error?: { code: string; message: string; request_id?: string; fields?: Record<string, string>; details?: Record<string, unknown> } };

function toError(status: number, data: unknown): ApiError {
  const e = (data as Body | null)?.error;
  if (!e) return new ApiError(status, "server_error", "Something went wrong on our side. Try again.");
  return new ApiError(status, e.code, e.message, e.request_id, e.fields, e.details);
}

const offline = () => new ApiError(0, "network", "Can't reach Resume Changer. Check your connection, then try again.");

// Pages a signed-out visitor may see. Everywhere else, an expired session goes to login.
const PUBLIC = /^\/($|login|signup|verify-email|forgot-password|reset-password|templates)/;

function signedOut() {
  if (typeof window === "undefined" || PUBLIC.test(location.pathname)) return;
  // Outside React, and a full reload is wanted: it drops every cached query of the old session.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
}

export async function api<T>(
  path: string,
  { method = "GET", body, headers }: { method?: string; body?: unknown; headers?: Record<string, string> } = {},
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, {
      method,
      cache: "no-store",
      headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw offline();
  }
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const error = toError(res.status, data);
    if (error.code === "not_signed_in") signedOut();
    throw error;
  }
  return data as T;
}

/** Upload with progress, which fetch cannot report. */
export function upload(file: File, idempotencyKey: string, onProgress: (share: number) => void) {
  return new Promise<{ import_id: string; task: Task }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/imports");
    xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onerror = () => reject(offline());
    xhr.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {}
      if (xhr.status >= 200 && xhr.status < 300) return resolve(data as { import_id: string; task: Task });
      const error = toError(xhr.status, data);
      if (error.code === "not_signed_in") signedOut();
      reject(error);
    };
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

/** Only paths on this site, mirroring the backend's safe_next. */
export function safeNext(value: string | null, fallback = "/dashboard") {
  return value && /^\/(?![/\\])[^\s\\]*$/.test(value) ? value : fallback;
}

/** Message for an error, for places that show one line. */
export function messageOf(error: unknown) {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}

/** A short stable hash, so a repeat-protection key changes whenever the request body does. */
export function hashOf(text: string) {
  let h = 5381;
  for (let i = 0; i < text.length; i++) h = ((h << 5) + h + text.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}

// Requests that start paid work carry a key, so a retry of the same click never starts a second run.
const keys = new Map<string, string>();
export function idempotencyKey(action: string) {
  if (!keys.has(action)) keys.set(action, crypto.randomUUID());
  return keys.get(action)!;
}
export function forgetKey(action: string) {
  keys.delete(action);
}
