"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { MailCheck } from "lucide-react";
import { Suspense, useState } from "react";
import { api, safeNext } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, ErrorNote, Field, unshown } from "@/components/ui";

function SignupForm() {
  const next = safeNext(useSearchParams().get("next"));
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const [resent, setResent] = useState(false);
  const signup = useAction(async () => {
    await api("/auth/signup", { method: "POST", body: { name: name.trim(), email: email.trim(), password } });
    setSent(true);
  });
  const resend = useAction(async () => {
    await api("/auth/resend-verification", { method: "POST", body: { email } });
    setResent(true);
  });
  const fields = signup.error?.fields ?? {};

  return (
    <AnimatePresence mode="wait" initial={false}>
      {sent ? (
        <motion.div key="sent" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
          <title>Check your email · Resume Changer</title>
          <span className="grid size-12 place-items-center rounded-2xl bg-pencil-soft text-pencil">
            <MailCheck className="size-6" />
          </span>
          <h1 className="display mt-5 text-[34px]">Check your email</h1>
          <p className="mt-2 text-ink-2">
            If <span className="font-medium text-ink">{email}</span> can be used, a link to confirm it is on its way. Open it and enter the password you just chose.
          </p>
          <div className="mt-6 text-[14px] text-ink-2">
            {resent ? (
              "Sent again. It can take a minute to arrive."
            ) : (
              <button type="button" className="font-semibold text-ink hover:underline" onClick={() => void resend.run()}>
                {resend.busy ? "Sending…" : "Send it again"}
              </button>
            )}
          </div>
        </motion.div>
      ) : (
        <motion.div key="form" exit={{ opacity: 0, y: -8, transition: { duration: 0.15 } }}>
          <title>Create an account · Resume Changer</title>
          <h1 className="display text-[34px]">Make your resume fit</h1>
          <p className="mt-1.5 text-ink-2">Free to start. Five tailorings a month.</p>
          <form
            className="mt-6 grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void signup.run();
            }}
          >
            <Field label="Your name" htmlFor="name" error={fields.name}>
              <input id="name" className="input" autoComplete="name" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} aria-invalid={!!fields.name} />
            </Field>
            <Field label="Email" htmlFor="email" error={fields.email}>
              <input id="email" className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} aria-invalid={!!fields.email} />
            </Field>
            <Field label="Password" htmlFor="password" error={fields.password} hint={`At least ${limits.password.min} characters.`}>
              <input
                id="password"
                className="input"
                type="password"
                autoComplete="new-password"
                required
                minLength={limits.password.min}
                maxLength={limits.password.max}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-invalid={!!fields.password}
              />
            </Field>
            <ErrorNote error={unshown(signup.error, ["name", "email", "password"])} />
            <Button type="submit" variant="primary" size="lg" loading={signup.busy} className="mt-1 w-full">
              Create account
            </Button>
          </form>
          <div className="my-6 flex items-center gap-3 text-[12px] text-ink-3">
            <span className="h-px flex-1 bg-rule" /> or <span className="h-px flex-1 bg-rule" />
          </div>
          <a href={`/api/v1/auth/google/start?next=${encodeURIComponent(next)}`} className="btn btn-secondary btn-lg w-full">
            Continue with Google
          </a>
          <p className="mt-2 text-center text-[12px] text-ink-3">Works for Gmail and companies that use Google.</p>
          <p className="mt-6 text-center text-[14px] text-ink-2">
            Have an account?{" "}
            <Link href="/login" className="font-semibold text-ink hover:underline">
              Sign in
            </Link>
          </p>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export default function SignupPage() {
  return (
    <Suspense>
      <SignupForm />
    </Suspense>
  );
}
