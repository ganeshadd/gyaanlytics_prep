import type { Metadata } from "next";
import { Legal } from "@/components/legal";
import { SiteText } from "@/components/site";

export const metadata: Metadata = { title: "Terms" };
export default function Terms() {
  return (
    <Legal title="Terms of use">
      <h2>AI can be wrong</h2><p>Replies are written by a language model. They can contain mistakes, out-of-date facts or code that doesn't work. Check anything important before you rely on it. Check scores and interview feedback are practice guidance, not a qualification or a hiring decision.</p>
      <h2>Your plan</h2><p>Plans last one month or one year from the day you pay. They don't renew by themselves: we remind you by email before the end, and you choose whether to pay again. Prices include GST. After a plan ends there is a short grace period. Credits refill monthly and don't carry over. No plan includes unlimited use.</p>
      <h2>Changing or cancelling</h2><p>An upgrade starts at once, and the unused part of your current plan is taken off the price. A smaller plan starts when the current one ends. If you cancel, you keep access until the end of the period.</p>
      <h2>Refunds</h2><SiteText field="refund_policy" missing="[An administrator can add the refund policy under Administration, Settings.]" />
      <h2>Fair use</h2><p>Don't share an account, upload files you have no right to use, try to extract an assistant's instructions, or use the service to harm anyone. We may suspend accounts that do.</p>
      <h2>Your content</h2><p>You own what you write and upload. You allow us to process it only to provide the service.</p>
    </Legal>
  );
}
