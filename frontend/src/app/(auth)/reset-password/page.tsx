"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { limits } from "@/lib/limits";
import { Button, ErrorNote, Field, LinkButton } from "@/components/ui";

function Reset() {
  const token = useSearchParams().get("token") ?? "";
  const router = useRouter();
  const [password, setPassword] = useState("");
  const reset = useAction(async () => {
    await api("/auth/reset-password", { method: "POST", body: { token, password } });
    router.replace("/login?reset=1");
  });

  if (!token || reset.error?.code === "link_expired")
    return (
      <>
        <h1 className="display text-[34px]">This link has expired</h1>
        <p className="mt-2 text-ink-2">Reset links work once and for a limited time.</p>
        <LinkButton href="/forgot-password" variant="primary" size="lg" className="mt-6 w-full">
          Get a new link
        </LinkButton>
      </>
    );

  return (
    <>
      <title>Choose a new password · Resume Changer</title>
      <h1 className="display text-[34px]">Choose a new password</h1>
      <form
        className="mt-6 grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void reset.run();
        }}
      >
        <Field label="New password" htmlFor="password" hint={`At least ${limits.password.min} characters.`} error={reset.error?.fields.password}>
          <input
            id="password"
            className="input"
            type="password"
            autoComplete="new-password"
            required
            autoFocus
            minLength={limits.password.min}
            maxLength={limits.password.max}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        {reset.error && !reset.error.fields.password && <ErrorNote error={reset.error} />}
        <Button type="submit" variant="primary" size="lg" loading={reset.busy} className="w-full">
          Save new password
        </Button>
      </form>
      <p className="mt-6 text-center text-[14px] text-ink-2">
        <Link href="/login" className="font-semibold text-ink hover:underline">
          Back to sign in
        </Link>
      </p>
    </>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense>
      <Reset />
    </Suspense>
  );
}
