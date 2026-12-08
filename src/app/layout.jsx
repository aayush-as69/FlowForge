import { headers } from "next/headers";
import "./globals.css";
import { THEME_SCRIPT } from "@/lib/theme-script";

export const metadata = {
  title: "FlowForge — Automate the function. Not just the task.",
  description:
    "AI-native automation that takes business functions from the first input to the finished outcome, while humans handle only the decisions that require judgment.",
};

export default async function RootLayout({ children }) {
  // Reading the request headers makes every page render per request, which is what lets Next.js stamp the CSP nonce
  // (set in src/proxy.js) onto its inline scripts. A statically prerendered page would have no nonce.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    // The theme script sets data-theme on <html> before React hydrates, so React must not treat it as a mismatch.
    <html lang="en" data-nonce={nonce ? "1" : undefined} suppressHydrationWarning>
      <head><script nonce={nonce} dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body className="min-h-screen font-sans">{children}</body>
    </html>
  );
}
