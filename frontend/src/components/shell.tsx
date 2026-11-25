import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "motion/react";
import { useQueryClient } from "@tanstack/react-query";
import { Briefcase, FileText, LayoutTemplate, LogOut, Settings } from "lucide-react";
import { api } from "@/lib/api";
import { clearAllDrafts } from "@/lib/document";
import { useMe } from "@/lib/hooks";
import { Avatar, cx, LinkButton, Menu, MenuItem } from "./ui";

export function Wordmark({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="display shrink-0 text-[21px] leading-none tracking-[-0.015em]">
      Resume <em className="text-pencil">Changer</em>
    </Link>
  );
}

const NAV = [
  { href: "/dashboard", label: "Resumes", icon: FileText, match: /^\/(dashboard|resumes|imports|tailorings|new)/ },
  { href: "/applications", label: "Applications", icon: Briefcase, match: /^\/applications/ },
  { href: "/templates", label: "Templates", icon: LayoutTemplate, match: /^\/templates/ },
];

export function AppHeader() {
  const path = usePathname();
  const { data: me } = useMe();
  const client = useQueryClient();

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    clearAllDrafts();
    client.clear();
    // A full reload on purpose: nothing of the old session stays in memory.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    location.assign("/login");
  }

  const left = me ? me.usage.tailorings.limit - me.usage.tailorings.used : null;
  return (
    <header className="frost sticky top-0 z-40 border-b border-rule/70">
      <div className="mx-auto flex h-14 max-w-[1400px] items-center gap-6 px-4 sm:px-6">
        <Wordmark href="/dashboard" />
        <nav className="hidden items-center gap-1 md:flex" aria-label="Main">
          {NAV.map((n) => {
            const active = n.match.test(path);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className={cx("relative rounded-full px-3.5 py-1.5 text-[14px] font-medium transition-colors", active ? "text-ink" : "text-ink-2 hover:text-ink")}
              >
                {active && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-full bg-[rgb(21_23_28/0.07)]" />}
                <span className="relative">{n.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {left !== null && (
            <Link
              href="/settings"
              className="hidden rounded-full px-3 py-1.5 text-[13px] text-ink-2 transition-colors hover:bg-[rgb(21_23_28/0.05)] hover:text-ink sm:block"
              title="Tailorings left this month"
            >
              <span className="font-semibold tabular-nums text-ink">{left}</span> {left === 1 ? "tailoring" : "tailorings"} left
            </Link>
          )}
          <Menu label="Account" trigger={<Avatar name={me?.user.name ?? ""} />} triggerClassName="rounded-full transition-transform active:scale-95">
            {me && (
              <div className="px-2.5 pb-2 pt-1.5">
                <div className="text-[14px] font-semibold">{me.user.name}</div>
                <div className="truncate text-[13px] text-ink-3">{me.user.email}</div>
              </div>
            )}
            <div className="md:hidden">
              {NAV.map((n) => (
                <Link key={n.href} href={n.href} className="menu-item">
                  <n.icon className="size-4 text-ink-3" />
                  {n.label}
                </Link>
              ))}
            </div>
            <Link href="/settings" className="menu-item">
              <Settings className="size-4 text-ink-3" />
              Settings
            </Link>
            <MenuItem icon={<LogOut />} onClick={signOut}>
              Sign out
            </MenuItem>
          </Menu>
        </div>
      </div>
    </header>
  );
}

export function PublicHeader() {
  const { data: me, isPending } = useMe();
  return (
    <header className="frost sticky top-0 z-40">
      <div className="mx-auto flex h-14 max-w-[1200px] items-center gap-6 px-4 sm:px-6">
        <Wordmark />
        <nav className="ml-auto flex items-center gap-1">
          <Link href="/templates" className="hidden rounded-full px-3.5 py-1.5 text-[14px] font-medium text-ink-2 hover:text-ink sm:block">
            Templates
          </Link>
          {me ? (
            <LinkButton href="/dashboard" variant="primary" size="sm">
              Open your resumes
            </LinkButton>
          ) : (
            <span className={cx("flex items-center gap-1 transition-opacity", isPending && "opacity-0")}>
              <Link href="/login" className="rounded-full px-3.5 py-1.5 text-[14px] font-medium text-ink-2 hover:text-ink">
                Sign in
              </Link>
              <LinkButton href="/signup" variant="primary" size="sm">
                Get started
              </LinkButton>
            </span>
          )}
        </nav>
      </div>
    </header>
  );
}
