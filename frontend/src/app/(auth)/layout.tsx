"use client";

import { motion } from "motion/react";
import { Wordmark } from "@/components/shell";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative min-h-dvh overflow-x-hidden">
      <header className="mx-auto flex h-16 max-w-[1200px] items-center px-5 sm:px-8">
        <Wordmark />
      </header>
      <main className="grid place-items-center px-4 pb-20 pt-4 sm:pt-10">
        <div className="relative w-full max-w-[420px]">
          {/* A small stack of paper behind the form. */}
          <motion.div
            aria-hidden
            className="sheet absolute inset-0"
            initial={{ rotate: 0, x: 0, y: 0, opacity: 0 }}
            animate={{ rotate: -3.2, x: 14, y: 12, opacity: 0.55 }}
            transition={{ type: "spring", stiffness: 120, damping: 18, delay: 0.1 }}
          />
          <motion.div
            aria-hidden
            className="sheet absolute inset-0"
            initial={{ rotate: 0, x: 0, y: 0, opacity: 0 }}
            animate={{ rotate: 1.8, x: -8, y: 6, opacity: 0.8 }}
            transition={{ type: "spring", stiffness: 120, damping: 18, delay: 0.05 }}
          />
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="sheet relative px-7 pb-8 pt-9 sm:px-9">
            {children}
          </motion.div>
        </div>
      </main>
    </div>
  );
}
