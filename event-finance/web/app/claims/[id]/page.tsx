import { ClaimReview } from "@/components/claim-review";

export default async function ClaimPage({ params }: PageProps<"/claims/[id]">) {
  const { id } = await params;
  return <ClaimReview id={Number(id)} />;
}
