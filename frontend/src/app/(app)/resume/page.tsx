import { AtsScorePanel } from "@/components/resume/AtsScorePanel";
import { ResumeEditor } from "@/components/resume/ResumeEditor";
import { ResumeUpload } from "@/components/resume/ResumeUpload";
import { serverGet } from "@/lib/api";
import type { AtsScoreResult, Resume } from "@/lib/types";

export default async function ResumePage() {
  const { body } = await serverGet<Resume>("/api/resume");

  let atsResult: AtsScoreResult | null = null;
  if (body.data) {
    const atsResponse = await serverGet<AtsScoreResult>("/api/resume/ats-score");
    atsResult = atsResponse.body.data;
  }

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">My Resume</h1>
      {atsResult && <AtsScorePanel result={atsResult} />}
      {body.data ? <ResumeEditor resume={body.data} /> : <ResumeUpload />}
    </main>
  );
}
