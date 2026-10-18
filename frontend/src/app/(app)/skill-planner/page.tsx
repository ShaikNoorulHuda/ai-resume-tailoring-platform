import { SkillPlanner } from "@/components/skill-planner/SkillPlanner";
import { serverGet } from "@/lib/api";
import type { ApiEnvelope, SkillGaps } from "@/lib/types";

export default async function SkillPlannerPage() {
  let result: { status: number; body: ApiEnvelope<SkillGaps> };
  try {
    result = await serverGet<SkillGaps>("/api/skill-gaps");
  } catch {
    // Backend unreachable: show the page's own error state, not Next's.
    result = { status: 503, body: { data: null, error: null } };
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-6 text-2xl font-semibold sm:mb-8">Skill Planner</h1>
      <SkillPlanner status={result.status} data={result.body.data} errorMessage={result.body.error?.message ?? null} />
    </main>
  );
}
