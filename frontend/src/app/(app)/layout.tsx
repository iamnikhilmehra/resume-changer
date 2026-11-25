"use client";

import { AppHeader } from "@/components/shell";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <AppHeader />
      <main className="mx-auto w-full max-w-[1400px] px-4 pb-28 pt-8 sm:px-6 sm:pt-10">{children}</main>
    </>
  );
}
