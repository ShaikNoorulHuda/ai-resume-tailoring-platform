import { z } from "zod";

export const profileFormSchema = z.object({
  phone: z.string(),
  location: z.string(),
  current_role: z.string(),
  target_roles: z.string(),
  years_experience: z.string().refine((v) => v === "" || /^\d+$/.test(v), "Enter a whole number"),
  industries: z.string(),
  skills_programming: z.string(),
  skills_data: z.string(),
  skills_cloud: z.string(),
  skills_ai_ml: z.string(),
  skills_databases: z.string(),
  skills_tools: z.string(),
  preferred_countries: z.string(),
  preferred_cities: z.string(),
  remote_preference: z.string(),
  salary_min: z.string().refine((v) => v === "" || /^\d+$/.test(v), "Enter a whole number"),
  salary_max: z.string().refine((v) => v === "" || /^\d+$/.test(v), "Enter a whole number"),
  salary_currency: z.string(),
  job_types: z.string(),
  work_authorization: z.string(),
});

export type ProfileFormValues = z.infer<typeof profileFormSchema>;

type BackendProfile = {
  phone: string | null;
  location: string | null;
  current_role: string | null;
  target_roles: string[];
  years_experience: number | null;
  industries: string[];
  skills: Record<string, string[]>;
  preferred_countries: string[];
  preferred_cities: string[];
  remote_preference: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  job_types: string[];
  work_authorization: string | null;
};

function toList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function toNumberOrNull(value: string): number | null {
  return value === "" ? null : Number(value);
}

function toStringOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** Converts flat form strings into the shape the backend's ProfileUpdate
 * schema expects (arrays, a nested skills dict, numbers-or-null). */
export function toProfileUpdatePayload(values: ProfileFormValues) {
  return {
    phone: toStringOrNull(values.phone),
    location: toStringOrNull(values.location),
    current_role: toStringOrNull(values.current_role),
    target_roles: toList(values.target_roles),
    years_experience: toNumberOrNull(values.years_experience),
    industries: toList(values.industries),
    skills: {
      programming: toList(values.skills_programming),
      data: toList(values.skills_data),
      cloud: toList(values.skills_cloud),
      ai_ml: toList(values.skills_ai_ml),
      databases: toList(values.skills_databases),
      tools: toList(values.skills_tools),
    },
    preferred_countries: toList(values.preferred_countries),
    preferred_cities: toList(values.preferred_cities),
    remote_preference: toStringOrNull(values.remote_preference),
    salary_min: toNumberOrNull(values.salary_min),
    salary_max: toNumberOrNull(values.salary_max),
    salary_currency: toStringOrNull(values.salary_currency),
    job_types: toList(values.job_types),
    work_authorization: toStringOrNull(values.work_authorization),
  };
}

/** Converts a Profile from the backend into flat form strings for
 * initializing the edit form. */
export function toFormValues(profile: BackendProfile): ProfileFormValues {
  return {
    phone: profile.phone ?? "",
    location: profile.location ?? "",
    current_role: profile.current_role ?? "",
    target_roles: profile.target_roles.join(", "),
    years_experience: profile.years_experience?.toString() ?? "",
    industries: profile.industries.join(", "),
    skills_programming: (profile.skills.programming ?? []).join(", "),
    skills_data: (profile.skills.data ?? []).join(", "),
    skills_cloud: (profile.skills.cloud ?? []).join(", "),
    skills_ai_ml: (profile.skills.ai_ml ?? []).join(", "),
    skills_databases: (profile.skills.databases ?? []).join(", "),
    skills_tools: (profile.skills.tools ?? []).join(", "),
    preferred_countries: profile.preferred_countries.join(", "),
    preferred_cities: profile.preferred_cities.join(", "),
    remote_preference: profile.remote_preference ?? "",
    salary_min: profile.salary_min?.toString() ?? "",
    salary_max: profile.salary_max?.toString() ?? "",
    salary_currency: profile.salary_currency ?? "",
    job_types: profile.job_types.join(", "),
    work_authorization: profile.work_authorization ?? "",
  };
}
