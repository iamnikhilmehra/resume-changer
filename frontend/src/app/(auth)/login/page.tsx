"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { api, safeNext } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { Button, ErrorNote, Field, Notice } from "@/components/ui";

function LoginForm() {
  const params = useSearchParams();
  const router = useRouter();
  const client = useQueryClient();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [resent, setResent] = useState(false);
  const login = useAction(async () => {
    await api("/auth/login", { method: "POST", body: { email, password } });
    await client.invalidateQueries({ queryKey: ["me"] });
    router.replace(next);
  });
  const resend = useAction(async () => {
    await api("/auth/resend-verification", { method: "POST", body: { email } });
    setResent(true);
  });

  const code = login.error?.code;
  return (
    <>
      <title>Sign in · Resume Changer</title>
      <h1 className="display text-[34px]">Welcome back</h1>
      <p className="mt-1.5 text-ink-2">Sign in to pick up where you left off.</p>

      {params.get("error") === "google_failed" && (
        <Notice tone="marker" className="mt-5">
          Google sign-in didn&rsquo;t work. It works for Gmail and for companies that use Google; for other addresses, sign in with your password.
        </Notice>
      )}
      {params.get("reset") && <Notice tone="pencil" className="mt-5">Password changed. Sign in with your new password.</Notice>}

      <form
        className="mt-6 grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void login.run();
        }}
      >
        <Field label="Email" htmlFor="email">
          <input id="email" className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field
          label="Password"
          htmlFor="password"
          aside={
            <Link href="/forgot-password" className="text-[13px] text-ink-2 hover:text-ink">
              Forgot it?
            </Link>
          }
        >
          <input id="password" className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} aria-invalid={code === "invalid_credentials"} />
        </Field>

        {code === "email_not_verified" ? (
          <Notice tone="marker">
            <p>{login.error!.message}</p>
            {resent ? (
              <p className="mt-1 font-medium">We sent a new link to {email}.</p>
            ) : (
              <button type="button" className="mt-1 font-semibold underline-offset-2 hover:underline" onClick={() => void resend.run()}>
                {resend.busy ? "Sending…" : "Send the confirmation email again"}
              </button>
            )}
          </Notice>
        ) : (
          login.error && <ErrorNote error={login.error} />
        )}

        <Button type="submit" variant="primary" size="lg" loading={login.busy} className="mt-1 w-full">
          Sign in
        </Button>
      </form>

      <div className="my-6 flex items-center gap-3 text-[12px] text-ink-3">
        <span className="h-px flex-1 bg-rule" /> or <span className="h-px flex-1 bg-rule" />
      </div>
      <a href={`/api/v1/auth/google/start?next=${encodeURIComponent(next)}`} className="btn btn-secondary btn-lg w-full">
        Continue with Google
      </a>
      <p className="mt-7 text-center text-[14px] text-ink-2">
        New here?{" "}
        <Link href={`/signup${next !== "/dashboard" ? `?next=${encodeURIComponent(next)}` : ""}`} className="font-semibold text-ink hover:underline">
          Create an account
        </Link>
      </p>
    </>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
