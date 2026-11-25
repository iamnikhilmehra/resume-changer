"use client";

import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useState } from "react";
import { api, type Usage, type User } from "@/lib/api";
import { clearAllDrafts } from "@/lib/document";
import { formatDate, useAction, useMe } from "@/lib/hooks";
import { Button, Dialog, ErrorNote, Field, PageHeader, Skeleton, toast } from "@/components/ui";

export default function SettingsPage() {
  const { data: me, error } = useMe();
  return (
    <div className="mx-auto max-w-2xl">
      <title>Settings · Resume Changer</title>
      <PageHeader title="Settings" />
      {error && <ErrorNote error={error} className="mt-6" />}
      {!me ? (
        <div className="mt-8 grid gap-5">
          <Skeleton className="h-44" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <div className="mt-8 grid gap-5">
          <Profile user={me.user} />
          <UsageCard usage={me.usage} />
          <DangerZone user={me.user} />
        </div>
      )}
    </div>
  );
}

function Profile({ user }: { user: User }) {
  const client = useQueryClient();
  const [name, setName] = useState(user.name);
  const save = useAction(async () => {
    await api("/me", { method: "PATCH", body: { name: name.trim() } });
    await client.invalidateQueries({ queryKey: ["me"] });
    toast("Name saved");
  });
  return (
    <section className="card p-6 sm:p-7">
      <h2 className="text-[17px] font-semibold">Your details</h2>
      <form
        className="mt-5 grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void save.run();
        }}
      >
        <Field label="Name" htmlFor="settings-name" error={save.error?.fields.name} hint="Up to 100 characters, without links.">
          <input id="settings-name" className="input" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Email" htmlFor="settings-email" hint={user.has_password ? undefined : "You sign in with Google."}>
          <input id="settings-email" className="input bg-desk text-ink-2" value={user.email} readOnly />
        </Field>
        {save.error && !save.error.fields.name && <ErrorNote error={save.error} />}
        <div>
          <Button type="submit" variant="primary" loading={save.busy} disabled={!name.trim() || name.trim() === user.name}>
            Save name
          </Button>
        </div>
      </form>
    </section>
  );
}

function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const left = Math.max(0, limit - used);
  return (
    <div>
      <div className="flex items-baseline justify-between text-[14px]">
        <span>{label}</span>
        <span className="tabular-nums text-ink-2">
          <b className="text-ink">{left}</b> of {limit} left
        </span>
      </div>
      {limit > 20 ? (
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-rule-strong" aria-hidden>
          <motion.div className="h-full rounded-full bg-ink" initial={{ width: 0 }} animate={{ width: `${(left / limit) * 100}%` }} />
        </div>
      ) : (
      <div className="mt-2 flex gap-1" aria-hidden>
        {Array.from({ length: limit }, (_, i) => (
          <motion.span key={i} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.03 }} className={`h-2 flex-1 rounded-full ${i < used ? "bg-rule-strong" : "bg-ink"}`} />
        ))}
      </div>
      )}
    </div>
  );
}

function UsageCard({ usage }: { usage: Usage }) {
  return (
    <section className="card p-6 sm:p-7">
      <h2 className="text-[17px] font-semibold">This month</h2>
      <p className="mt-1 text-[14px] text-ink-2">Resets on {formatDate(usage.resets_at)}. Work that fails on our side is given back.</p>
      <div className="mt-5 grid gap-5">
        <Meter label="Tailorings" used={usage.tailorings.used} limit={usage.tailorings.limit} />
        <Meter label="Uploads and summaries" used={usage.imports.used} limit={usage.imports.limit} />
      </div>
    </section>
  );
}

function DangerZone({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const remove = useAction(async () => {
    await api("/me", { method: "DELETE", body: { confirm_email: email.trim() } });
    clearAllDrafts();
    // A full reload on purpose: nothing of the old session stays in memory.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    location.assign("/");
  });
  return (
    <section className="card p-6 sm:p-7">
      <h2 className="text-[17px] font-semibold">Delete your account</h2>
      <p className="mt-1 text-[14px] text-ink-2">Deletes your account, every resume and version, your uploads and your applications. This can&rsquo;t be undone.</p>
      <Button variant="danger" className="mt-5" onClick={() => setOpen(true)}>
        Delete account
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Delete your account?"
        description="Everything goes, straight away. Type your email to confirm."
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Keep my account</Button>
            <Button variant="danger" loading={remove.busy} disabled={email.trim().toLowerCase() !== user.email.toLowerCase()} onClick={() => void remove.run()}>
              Delete everything
            </Button>
          </>
        }
      >
        <Field label="Your email" htmlFor="delete-email" error={remove.error?.fields.confirm_email}>
          <input id="delete-email" className="input" autoComplete="off" placeholder={user.email} value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        {remove.error && !remove.error.fields.confirm_email && <ErrorNote error={remove.error} className="mt-3" />}
      </Dialog>
    </section>
  );
}
