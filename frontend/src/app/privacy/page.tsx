import type { Metadata } from "next";
import { Legal } from "@/components/legal";
import { AiWhere, SiteText } from "@/components/site";

export const metadata: Metadata = { title: "Privacy" };
export default function Privacy() {
  return (
    <Legal title="Privacy policy">
      <h2>What we collect</h2><p>Your name, email and, if you give it, your mobile number. Your chats, uploaded documents, lesson progress and check results. How many credits you use. The device name and time of each login.</p>
      <h2>Why we use it</h2><p>To run the service you signed up for, bill you correctly, keep accounts safe and fix problems. We don't sell your data or use your chats to train models.</p>
      <h2>Who can see it</h2><p>Your chats and personal documents are visible only to your account. If you report a reply, our team sees that reply and your reason.</p>
      <p>If you join a workspace, its admins and your trainers can see your name, email, activity, check scores and finished topics. They can't read your chats. Documents uploaded to a workspace are available to everyone with a seat in it.</p>
      <h2>Where AI runs</h2><AiWhere />
      <h2>How long we keep it</h2><p>Chats, documents and progress stay until you delete them or your account. Deleting a document removes the file, its text and its search index. Payment records are kept as tax law requires, without your name once your account is deleted. Backups are removed after 14 days.</p>
      <h2>Your choices</h2><p>In Settings you can correct your details, download your data, log out other devices and delete your account.</p>
      <h2>Contact</h2><SiteText field="grievance_officer" missing="[An administrator can add the grievance officer under Administration, Settings.]" />
    </Legal>
  );
}
