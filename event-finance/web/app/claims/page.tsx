import { Suspense } from "react";
import { Loading } from "@/components/ui";
import { ClaimsQueue } from "@/components/claims-queue";

export default function ClaimsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ClaimsQueue />
    </Suspense>
  );
}
