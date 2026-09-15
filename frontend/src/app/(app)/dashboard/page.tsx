import { DashboardContent } from "@/components/dashboard/DashboardContent";
import { serverGet } from "@/lib/api";
import type { Profile, Resume, User } from "@/lib/types";

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export default async function DashboardPage() {
  const { body } = await serverGet<User>("/api/auth/me");
  const user = body.data;
  const firstName = user?.full_name.split(" ")[0] ?? "there";

  const { body: resumeBody } = await serverGet<Resume>("/api/resume");
  const { body: profileBody } = await serverGet<Profile>("/api/profile");

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <DashboardContent
        user={user}
        greeting={greeting()}
        firstName={firstName}
        resume={resumeBody.data}
        profile={profileBody.data}
      />
    </main>
  );
}
