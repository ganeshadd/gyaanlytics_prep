"use client";
import { Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { clean, ProfileEditor, type Career, type Profile } from "@/components/resume";
import { Button, LinkButton, Load, Notice, Page, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";

export default function CareerProfile() {
  const career = useApi<Career>("/career"), { busy, run } = useAction(), [p, setP] = useState<Profile | null>(null), [note, setNote] = useState(""), file = useRef<HTMLInputElement>(null), [dirty, setDirty] = useState(false);
  useEffect(() => { if (career.data && !p) setP(career.data.profile); }, [career.data, p]);
  useEffect(() => { const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); }; addEventListener("beforeunload", warn); return () => removeEventListener("beforeunload", warn); }, [dirty]);
  const edit = (next: Profile) => { setP(next); setDirty(true); };
  const load = (f: File | undefined) => f && run("import", async () => {
    const form = new FormData(); form.set("file", f);
    const r = await api<{ profile: Profile; credits: number }>("/career/import", { body: form });
    edit(r.profile);
    setNote(`Filled in from ${f.name}${r.credits ? `, using ${r.credits} credits` : ""}. Check every field, fix anything that's wrong, then save.`);
  });
  const save = () => run("save", async () => { const r = await api<{ profile: Profile }>("/career", { method: "PUT", body: clean(p!) }); setP(r.profile); setDirty(false); await career.mutate(); }, "Profile saved");
  return <Page title="Career profile" lead="Enter everything once. Each resume is tailored from this, and the builder never adds anything that isn't here."
    action={<LinkButton kind="plain" href="/app/resume">Back to resumes</LinkButton>}>
    <Load of={career}>{p && <>
      <section className="mb-8 flex flex-wrap items-center justify-between gap-4 rounded-lg border border-dashed border-edge p-4 sm:p-5">
        <div><p className="font-semibold">Start from your current resume</p><p className="text-soft">PDF or Word. Your name, email, phone and links are read here and never sent to the AI.</p></div>
        <input ref={file} type="file" accept=".pdf,.docx,.txt" className="sr-only" aria-label="Choose your resume file" onChange={(e) => { load(e.target.files?.[0]); e.target.value = ""; }} />
        <Button kind="plain" busy={busy === "import"} onClick={() => file.current?.click()}><Upload />Upload resume</Button>
      </section>
      {note && <div className="mb-6"><Notice tone="good">{note}</Notice></div>}
      <form onSubmit={(e) => { e.preventDefault(); save(); }}>
        <ProfileEditor value={p} onChange={edit} />
        <div className="sticky bottom-0 mt-8 flex flex-wrap items-center gap-4 border-t border-rule bg-page py-4"><Button type="submit" busy={busy === "save"}>Save profile</Button>{dirty && <span className="text-soft">You have unsaved changes.</span>}</div>
      </form>
    </>}</Load>
  </Page>;
}
