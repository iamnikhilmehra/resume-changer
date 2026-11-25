"use client";

import { motion } from "motion/react";

// Opacity only: a transform here would break sticky and fixed children such as the preview pane.
export default function Template({ children }: { children: React.ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.28 }}>
      {children}
    </motion.div>
  );
}
