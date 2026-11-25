"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { Button, ErrorNote, Field, Notice } from "@/components/ui";

function Verify() {
  const token = useSearchParams().get("token") ?? "";
  const router = useRouter();
  const client = useQueryClient();
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  // Confirming needs the sign-up password, so a link alone cannot open someone's account.
  // A wrong password does not use up the link.
  const verify = useAction(async () => {
    await api("/auth/verify-email", { method: "POST", body: { token, password } });
    await client.invalidateQueries({ queryKey: ["me"] });
    router.replace("/dashboard");
  });
  const resend = useAction(async () => {
    await api("/auth/resend-verification", { method: "POST", body: { email } });
    setSent(true);
  });
  const expired = verify.error?.code === "link_expired" || !token;

  if (expired)
    return (
      <>
        <title>Link expired · Resume Changer</title>
        <h1 className="display text-[34px]">This link has expired</h1>
        <p className="mt-2 text-ink-2">Links work once and for a limited time. Enter your email for a new one.</p>
        {sent ? (
          <Notice tone="pencil" className="mt-6">
            If {email} is waiting to be confirmed, a new link is on its way.
          </Notice>
        ) : (
          <form
            className="mt-6 grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void resend.run();
            }}
          >
            <Field label="Email" htmlFor="email">
              <input id="email" className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            {resend.error && <ErrorNote error={resend.error} />}
            <Button type="submit" variant="primary" size="lg" loading={resend.busy} className="w-full">
              Send a new link
            </Button>
          </form>
        )}
      </>
    );

  return (
    <>
      <title>Confirm your email · Resume Changer</title>
      <h1 className="display text-[34px]">Confirm your email</h1>
      <p className="mt-2 text-ink-2">Enter the password you chose when you signed up. This proves the account is yours.</p>
      <form
        className="mt-6 grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void verify.run();
        }}
      >
        <Field label="Password" htmlFor="password">
          <input
            id="password"
            className="input"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={verify.error?.code === "invalid_credentials"}
          />
        </Field>
        {verify.error && <ErrorNote error={verify.error} />}
        <Button type="submit" variant="primary" size="lg" loading={verify.busy} className="w-full">
          Confirm and continue
        </Button>
      </form>
      <p className="mt-6 text-center text-[14px] text-ink-2">
        Forgot it?{" "}
        <Link href="/forgot-password" className="font-semibold text-ink hover:underline">
          Reset your password
        </Link>
      </p>
    </>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense>
      <Verify />
    </Suspense>
  );
}
