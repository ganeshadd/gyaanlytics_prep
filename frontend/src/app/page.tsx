import { AiPromise, PublicPlans, Shelf, SiteFooter, SiteHeader } from "@/components/site";
import { LinkButton } from "@/components/ui";

export default function Home() {
  return (
    <>
      <SiteHeader />
      <main>
        <section className="bg-desk pb-14">
          <div className="mx-auto max-w-7xl px-4 pt-10 sm:px-8 sm:pt-14">
            <h1 className="max-w-[19ch] text-[clamp(2.5rem,6.2vw,4.75rem)] leading-[0.98] tracking-[-0.025em]" style={{ fontStretch: "118%", fontWeight: 700 }}>A tutor for every subject on your shelf</h1>
            <div className="mt-6 mb-6 flex flex-wrap items-center gap-x-8 gap-y-5"><p className="max-w-[46ch] text-xl leading-snug">Pick a book. Ask in English, Hindi or a mix. Get an explanation, not only an answer.</p><LinkButton href="/register" className="text-lg">Start free</LinkButton></div>
          </div>
          <Shelf />
        </section>

        <section className="mx-auto grid max-w-7xl gap-12 px-4 py-20 sm:px-8 lg:grid-cols-[1fr_1.35fr]">
          <div><h2 className="text-3xl">Learn it, ask about it, then check it</h2><p className="mt-3 max-w-[48ch] text-soft">Reading an answer feels like learning. Answering a question without help shows whether you did.</p></div>
          <ol className="relative space-y-8 pl-14 before:absolute before:inset-y-0 before:left-9 before:w-px before:bg-margin">
            {[["Read one short lesson", "Eight subjects, five topics each. Every topic has one goal, one example and one small task."],
              ["Ask until it makes sense", "The tutor for that subject opens with the lesson in mind. Attach your own notes and answers point to the page they came from."],
              ["Check without help", "Five questions. Your SQL runs on a real database, and fixed answers are marked against a key, not by an AI's opinion."]].map(([t, d], i) =>
              <li key={t} className="relative"><span aria-hidden className="absolute -left-14 w-7 text-right text-2xl font-bold text-soft">{i + 1}</span><h3 className="text-xl">{t}</h3><p className="mt-1 max-w-[60ch] text-soft">{d}</p></li>)}
          </ol>
        </section>

        <section id="institutions" className="scroll-mt-6 bg-desk">
          <div className="mx-auto grid max-w-7xl gap-x-16 gap-y-8 px-4 py-20 sm:px-8 lg:grid-cols-2">
            <div><h2 className="text-3xl">For colleges and trainers</h2><p className="mt-3 max-w-[52ch] text-soft">Group learners into cohorts, choose the assistants each cohort can use, and add your own course material.</p><LinkButton href="/register?type=institution" className="mt-6">Set up a workspace</LinkButton></div>
            <dl className="space-y-5"><div><dt className="text-lg font-semibold">You see progress, not private chats</dt><dd className="max-w-[60ch] text-soft">Reports show activity, checks and topics finished. Trainers can't open a learner's conversations, and learners are told what you can see.</dd></div>
              <div><dt className="text-lg font-semibold">Your material stays yours</dt><dd className="max-w-[60ch] text-soft">Each workspace's documents are kept apart. Only people with a seat in your workspace can search them.</dd></div>
              <AiPromise /></dl>
          </div>
        </section>
        <PublicPlans />
      </main>
      <SiteFooter />
    </>
  );
}
