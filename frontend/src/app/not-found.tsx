import { LinkButton } from "@/components/ui";

export default function NotFound() {
  return <main className="mx-auto max-w-xl px-6 py-24"><h1>This page isn't here</h1><p className="mt-3 mb-6 text-soft">The link may be old, or the page may have been deleted.</p><LinkButton href="/app">Go to your assistants</LinkButton></main>;
}
