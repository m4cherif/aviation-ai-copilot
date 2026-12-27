import type { Metadata } from "next";
import { OptimizationPage } from "@/components/optimization-page";

export const metadata: Metadata = { title: "Optimization Intelligence" };

export default function Page() {
  return <OptimizationPage />;
}
