import type { Metadata } from "next";
import { StudioPage } from "@/components/studio-page";

export const metadata: Metadata = { title: "Agent Studio" };

export default function Page() {
  return <StudioPage />;
}
