import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import { Toasts } from "@/components/ui";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Gyaanlytics AI", template: "%s | Gyaanlytics AI" },
  description: "AI tutors for Python, SQL, data analytics, generative AI and interviews. Learn a topic, ask about it, then check what stayed with you.",
};
export const viewport: Viewport = { themeColor: [{ media: "(prefers-color-scheme: light)", color: "#ffffff" }, { media: "(prefers-color-scheme: dark)", color: "#1b2a26" }] };

// Applies the saved theme before the first paint.
const theme = `try{var t=localStorage.getItem("theme");document.documentElement.dataset.theme=t||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light")}catch(e){}`;

export default async function Root({ children }: { children: ReactNode }) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en-IN" suppressHydrationWarning>
      <head><script nonce={nonce} suppressHydrationWarning dangerouslySetInnerHTML={{ __html: theme }} /></head>
      <body><Toasts>{children}</Toasts></body>
    </html>
  );
}
