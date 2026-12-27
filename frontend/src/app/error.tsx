"use client";
import { Button } from "@/components/ui";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return <main className="mx-auto max-w-xl px-6 py-24"><h1>This page stopped working</h1><p className="mt-3 mb-6 text-soft">Nothing you saved is lost. Load the page again to carry on.</p><Button onClick={reset}>Load again</Button></main>;
}
