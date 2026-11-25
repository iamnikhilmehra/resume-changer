import { motion } from "motion/react";
import { Check } from "lucide-react";
import type { Template } from "@/lib/api";
import { useTemplates } from "@/lib/hooks";
import { cx, Skeleton } from "./ui";

/** Author and license appear on every built-in template, as the guide requires. */
export function TemplateCredit({ template, className }: { template: Template; className?: string }) {
  return (
    <span className={cx("text-[12px] text-ink-3", className)}>
      {template.author ? `By ${template.author}` : "Built in"}
      {template.license && ` · ${template.license} license`}
    </span>
  );
}

export function TemplatePicker({ value, onChange, compact }: { value: string | null; onChange: (id: string) => void; compact?: boolean }) {
  const { data: templates, isPending } = useTemplates();
  if (isPending)
    return (
      <div className="grid grid-cols-3 gap-3">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="aspect-[1/1.294]" />
        ))}
      </div>
    );
  return (
    <div role="radiogroup" aria-label="Template" className={cx("grid gap-3", compact ? "grid-cols-3" : "grid-cols-2 sm:grid-cols-3")}>
      {templates?.map((t) => {
        const on = t.id === value;
        return (
          <button key={t.id} type="button" role="radio" aria-checked={on} onClick={() => onChange(t.id)} className="group text-left">
            <motion.div
              animate={{ y: on ? -3 : 0 }}
              className={cx("sheet relative aspect-[1/1.294] overflow-hidden transition-shadow", on ? "ring-2 ring-ink ring-offset-2 ring-offset-sheet" : "group-hover:shadow-float")}
            >
              {/* Built-in template pictures need no login. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={t.thumbnail_url} alt="" className="size-full object-cover object-top" loading="lazy" />
              {on && (
                <motion.span initial={{ scale: 0.5 }} animate={{ scale: 1 }} className="absolute right-2 top-2 grid size-6 place-items-center rounded-full bg-ink text-white">
                  <Check className="size-3.5" strokeWidth={3} />
                </motion.span>
              )}
            </motion.div>
            <div className="mt-2 text-[14px] font-medium">{t.name}</div>
            {!compact && <TemplateCredit template={t} />}
          </button>
        );
      })}
    </div>
  );
}
