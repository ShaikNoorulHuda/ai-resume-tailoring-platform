import { ProfileForm } from "@/components/profile/ProfileForm";
import { serverGet } from "@/lib/api";
import type { Profile } from "@/lib/types";

const EMPTY_PROFILE: Profile = {
  phone: null,
  location: null,
  current_role: null,
  target_roles: [],
  years_experience: null,
  industries: [],
  skills: {},
  preferred_countries: [],
  preferred_cities: [],
  remote_preference: null,
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  job_types: [],
  work_authorization: null,
  completeness: 0,
  target_career_fit_score: null,
  target_career_fit_computed_at: null,
};

export default async function ProfilePage() {
  const { body } = await serverGet<Profile>("/api/profile");
  const profile = body.data ?? EMPTY_PROFILE;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Career Profile</h1>
      <div className="mb-8 flex items-center gap-3">
        <p className="text-sm text-muted-foreground">{profile.completeness}% complete</p>
        <div className="h-1.5 w-32 overflow-hidden rounded-full bg-muted">
          <div
            className="h-full rounded-full bg-primary transition-[width] duration-500"
            style={{ width: `${Math.min(100, Math.max(0, profile.completeness))}%` }}
          />
        </div>
      </div>
      <ProfileForm profile={profile} />
    </main>
  );
}
