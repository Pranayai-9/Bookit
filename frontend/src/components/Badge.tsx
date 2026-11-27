import React from "react";

interface BadgeProps {
  children: React.ReactNode;
  tone?: "emerald" | "sky" | "amber" | "rose" | "slate";
}

const TONE_MAP: Record<NonNullable<BadgeProps["tone"]>, string> = {
  emerald: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  sky: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  amber: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  rose: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  slate: "bg-slate-800 text-slate-300 border-slate-700",
};

export function Badge({ children, tone = "slate" }: BadgeProps) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${TONE_MAP[tone]}`}>
      {children}
    </span>
  );
}
