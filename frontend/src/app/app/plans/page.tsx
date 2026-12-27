import { SubscriptionPanel } from "@/components/subscription";
import { GstNote } from "@/components/site";
import { Page } from "@/components/ui";

export default function PlansPage() { return <Page title="Plans" lead={<>A short answer costs a few credits and a long one costs more. You see the cost beside every reply. <GstNote /></>} wide><SubscriptionPanel /></Page>; }
