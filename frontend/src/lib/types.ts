export type ApiEnvelope<T> = {
  data: T | null;
  error: { message: string; fields?: unknown } | null;
};

export type UserRole = "USER" | "ADMIN";

export type User = {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  profile_completeness: number;
};

export type Profile = {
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
  completeness: number;
};
