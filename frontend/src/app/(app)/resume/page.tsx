import { ResumeEditor } from "@/components/resume/ResumeEditor";
import { ResumeUpload } from "@/components/resume/ResumeUpload";
import { serverGet } from "@/lib/api";
import type { Resume } from "@/lib/types";

export default async function ResumePage() {
  const { body } = await serverGet<Resume>("/api/resume");

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">My Resume</h1>
      {body.data ? <ResumeEditor resume={body.data} /> : <ResumeUpload />}
    </main>
  );
}
