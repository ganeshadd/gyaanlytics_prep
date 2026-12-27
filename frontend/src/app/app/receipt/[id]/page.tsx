"use client";
import { useParams } from "next/navigation";
import { InvoiceView, type Invoice } from "@/components/invoice";
import { Load } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Receipt() {
  const { id } = useParams<{ id: string }>(), r = useApi<Invoice>(`/payments/${id}/receipt`);
  return <div className="mx-auto max-w-2xl px-4 py-8 sm:px-8"><Load of={r}>{r.data && <InvoiceView d={r.data} />}</Load></div>;
}
