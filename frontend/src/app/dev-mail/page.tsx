import { notFound } from "next/navigation";
import Inbox from "./inbox";

/** Development only: shows the emails the app would have sent. */
export default function DevMail() {
  if (process.env.DEV_MAILBOX !== "1") notFound();
  return <Inbox />;
}
