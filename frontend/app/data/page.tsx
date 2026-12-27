import type { Metadata } from "next";
import { DataPage } from "@/components/data-page";

export const metadata: Metadata = { title: "Data Explorer" };

export default function Page() {
  return <DataPage />;
}
