"use client";

import { PublicHeader } from "@/components/shell";
import { NotFound } from "@/components/ui";

export default function NotFoundPage() {
  return (
    <>
      <PublicHeader />
      <main className="px-5">
        <NotFound />
      </main>
    </>
  );
}
