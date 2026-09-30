import { notFound } from "next/navigation";

import { VersionReview } from "@/components/resume-versions/VersionReview";
import { serverGet } from "@/lib/api";
import type { ResumeVersionDetail } from "@/lib/types";

export default async function ResumeVersionReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<ResumeVersionDetail>(`/api/resume-versions/${id}`);
  if (status === 404 || !body.data) notFound();
  return <VersionReview initial={body.data} />;
}
