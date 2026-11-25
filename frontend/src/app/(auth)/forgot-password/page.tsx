"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { Button, ErrorNote, Field, Notice } from "@/components/ui";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const send = useAction(async () => {
    await api("/auth/forgot-password", { method: "POST", body: { email } });
    setSent(true);
  });
  return (
    <>
      <title>Reset your password · Resume Changer</title>
      <h1 className="display text-[34px]">Reset your password</h1>
      <p className="mt-2 text-ink-2">We&rsquo;ll email you a link to choose a new one.</p>
      {sent ? (
        <Notice tone="pencil" className="mt-6">
          If an account uses {email}, a reset link is on its way. It works once.
        </Notice>
      ) : (
        <form
          className="mt-6 grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void send.run();
          }}
        >
          <Field label="Email" htmlFor="email">
            <input id="email" className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          {send.error && <ErrorNote error={send.error} />}
          <Button type="submit" variant="primary" size="lg" loading={send.busy} className="w-full">
            Send reset link
          </Button>
        </form>
      )}
      <p className="mt-6 text-center text-[14px] text-ink-2">
        <Link href="/login" className="font-semibold text-ink hover:underline">
          Back to sign in
        </Link>
      </p>
    </>
  );
}
