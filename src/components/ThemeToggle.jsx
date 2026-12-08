"use client";
import { Monitor, Moon, Sun } from "lucide-react";
import { Menu } from "@/components/overlay";
import { cn } from "@/components/ui";
import { useTheme } from "@/lib/theme";

export const THEME_OPTIONS = [
  { key: "light", label: "Light", icon: Sun },
  { key: "dark", label: "Dark", icon: Moon },
  { key: "system", label: "System", icon: Monitor },
];

export default function ThemeToggle({ className, tone = "default" }) {
  const { preference, theme, setPreference } = useTheme();
  const Icon = theme === "dark" ? Moon : Sun;
  return (
    <Menu label={`Theme: ${preference}`} trigger={
      <span className={cn("grid size-8 place-items-center rounded-lg transition-colors",
        tone === "onDark" ? "text-slate-300 hover:bg-white/10 hover:text-white" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900", className)}>
        <Icon className="size-4" aria-hidden />
      </span>}
      items={THEME_OPTIONS.map((o) => ({ label: o.label, icon: o.icon, checked: preference === o.key, onClick: () => setPreference(o.key) }))} />
  );
}
