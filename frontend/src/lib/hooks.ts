import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, type Me, type Page, type Task, type Template } from "./api";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/me"), staleTime: 60_000, retry: false });
}

export function useTemplates() {
  return useQuery({
    queryKey: ["templates", "builtin"],
    queryFn: () => api<Page<Template>>("/templates?scope=builtin").then((p) => p.items),
    staleTime: 10 * 60_000,
  });
}

const done = (t: Task | undefined) => t?.status === "succeeded" || t?.status === "failed";
export const isSlow = (t: Task | undefined) => !!t && !done(t) && Date.now() - Date.parse(t.created_at) > 120_000;

/** Polls a background task: every 2 s, then every 10 s after 2 minutes, until it ends. */
export function useTask(id: string | null | undefined, initial?: Task) {
  return useQuery({
    queryKey: ["task", id],
    queryFn: () => api<{ task: Task }>(`/tasks/${id}`).then((r) => r.task),
    enabled: !!id,
    initialData: initial?.id === id ? initial : undefined,
    staleTime: 0,
    refetchInterval: (q) => (done(q.state.data) ? false : isSlow(q.state.data) ? 10_000 : 2_000),
  });
}

export const STEP_LABELS: Record<string, string> = {
  reading_file: "Reading your file",
  extracting_fields: "Finding each section and entry",
  checking_fields: "Checking what was read",
  reading_job: "Reading the job description",
  matching: "Matching requirements to your resume",
  writing_suggestions: "Writing suggestions",
  checking_facts: "Checking facts against your resume",
};

export const IMPORT_STEPS = ["reading_file", "extracting_fields", "checking_fields"];
export const TAILORING_STEPS = ["reading_job", "matching", "writing_suggestions", "checking_facts"];

/** "2 hours ago" style, for timestamps from the API (UTC). */
export function timeAgo(iso: string) {
  const s = (Date.now() - Date.parse(iso)) / 1000;
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  if (s < 45) return "just now";
  if (s < 3600) return rtf.format(-Math.round(s / 60), "minute");
  if (s < 86400) return rtf.format(-Math.round(s / 3600), "hour");
  if (s < 86400 * 30) return rtf.format(-Math.round(s / 86400), "day");
  return new Intl.DateTimeFormat("en", { day: "numeric", month: "short", year: "numeric" }).format(new Date(iso));
}

export const formatDate = (iso: string) =>
  new Intl.DateTimeFormat("en", { day: "numeric", month: "short", year: "numeric" }).format(new Date(iso));

/** Runs an async action with busy and error state; the error is an ApiError for the form to show. */
export function useAction<A extends unknown[], R>(fn: (...args: A) => Promise<R>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const run = async (...args: A): Promise<R | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await fn(...args);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "unknown", "Something went wrong. Try again."));
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  return { run, busy, error, setError };
}
