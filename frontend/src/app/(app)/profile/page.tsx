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
};

export default async function ProfilePage() {
  const { body } = await serverGet<Profile>("/api/profile");
  const profile = body.data ?? EMPTY_PROFILE;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Career Profile</h1>
      <p className="mb-8 text-sm text-muted-foreground">{profile.completeness}% complete</p>
      <ProfileForm profile={profile} />
    </main>
  );
}
