import { Suspense } from "react";
import { CopilotPage } from "@/components/copilot-page";
import { Loading } from "@/components/ui";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <CopilotPage />
    </Suspense>
  );
}
