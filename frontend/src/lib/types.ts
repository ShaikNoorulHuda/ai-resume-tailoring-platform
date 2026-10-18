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
  target_career_fit_score: number | null;
  target_career_fit_computed_at: string | null;
};

export type PersonalInformation = {
  name: string | null;
  email: string | null;
  phone: string | null;
  location?: string | null;
  links?: string[];
};

export type ExperienceEntry = {
  title: string;
  company: string | null;
  start_date: string | null;
  end_date: string | null;
  description: string | null;
};

export type EducationEntry = {
  degree: string;
  institution: string | null;
  start_date: string | null;
  end_date: string | null;
  description?: string | null;
};

export type ResumeProfile = {
  personal_information: PersonalInformation;
  summary: string | null;
  education: EducationEntry[];
  experience: ExperienceEntry[];
  projects: string[];
  skills: Record<string, string[]>;
  certifications: string[];
  languages: string[];
  achievements: string[];
  soft_skills?: string[];
  skill_evidence?: Record<string, SkillEvidence>;
  // tailored versions only: job keywords the CV evidences, in the job's wording
  key_skills?: string[];
};

export type SkillEvidence = {
  skills: string[];
  notes: string[];
};

export type FieldProvenance = Record<string, "explicit" | "inferred" | "missing"> | null;

export type Resume = {
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  structured_profile: ResumeProfile;
  field_provenance: FieldProvenance;
  uploaded_at: string;
  updated_at: string;
};

export type JobDescriptionSummary = {
  id: string;
  title: string;
  source: "pasted" | "url";
  created_at: string;
};

export type JobDescriptionAnalysis = {
  required_skills: string[];
  preferred_skills: string[];
  responsibilities: string[];
  qualifications: string[];
  experience_requirements: string[];
  education_requirements: string[];
  technologies: string[];
  certifications: string[];
  keywords: string[];
  soft_skills: string[];
};

export type JdRequirementStatus = "strong" | "weak" | "missing";

export type MatchRequirement = {
  text: string;
  category: string;
  status: JdRequirementStatus;
};

export type KeywordMatch = {
  score: number;
  total: number;
  matched: string[];
  missing: string[];
};

export type MatchResult = {
  overall_score: number;
  categories: Record<string, number>;
  requirements: MatchRequirement[];
  // absent on match results stored before keyword scoring existed
  keyword_match?: KeywordMatch;
};

export type AtsIssue = {
  check: string;
  message: string;
  severity: "warning";
};

export type AtsScoreResult = {
  score: number;
  issues: AtsIssue[];
};

export type JobDescription = JobDescriptionSummary & {
  source_url: string | null;
  raw_text: string;
  analysis: JobDescriptionAnalysis | null;
  analyzed_at: string | null;
};

// The backend's raw param shapes (numbers/nulls) -- NOT JobFilterState,
// which is form-state (all strings). See jobFilters.ts's
// searchHistoryParamsToFilterState for the conversion a "re-run" link needs.
export type SearchHistoryParams = {
  keywords: string;
  location: string;
  locations: string[];
  country: string;
  salary_min: number | null;
  salary_max: number | null;
  job_type: string[];
  posted_within_days: number | null;
  remote_types: string[];
  experience_levels: string[];
  companies: string[];
  skills: string[];
  industries: string[];
};

export type SearchHistoryEntry = {
  id: string;
  created_at: string;
  success: boolean;
  result_count: number | null;
  error: string | null;
  params: SearchHistoryParams;
};

export type ResumeVersionSummary = {
  id: string;
  job_description_id: string;
  job_title: string;
  version_number: number;
  overall_score: number;
  ats_score: number;
  created_at: string;
};

export type TailoringRejection = {
  where: string;
  text: string | null;
  reasons: string[];
};

export type OmittedKind =
  | "project" | "experience" | "experience_bullet" | "project_bullet"
  | "skill" | "certification" | "achievement" | "key_skill";

export type OmittedItem = {
  id: string;
  kind: OmittedKind;
  title: string;
  content: string;
  score: number;
  reason: "low_match" | "budget" | "fit" | "removed_by_you";
  detail: string;
  parent?: { kind: "experience" | "project"; title: string };
  category?: string;
  entry?: ExperienceEntry;
  source_index?: number;
};

export type SelectionReport = { kept: { kind: string; title: string; score: number }[]; omitted: OmittedItem[]; fit_failed: boolean };

export type EditWarning = { where: string; term: string; kind: "term" | "number" };

export type TailoringReport = {
  summary: "rewritten" | "rewritten_partial" | "kept_source" | "omitted";
  bullets_total: number;
  bullets_rewritten: number;
  bullets_kept_source: number;
  rejections: TailoringRejection[];
  skills_dropped_as_invented: string[];
  skills_restored: string[];
  evidenced_terms: string[];
  unevidenced_terms: string[];
  key_skills?: string[];
  attempts: number;
  llm_error?: string;
  selection?: SelectionReport;
};

export type ResumeVersionDetail = ResumeVersionSummary & {
  structured_profile: ResumeProfile;
  match_result: MatchResult;
  ats_result: AtsScoreResult;
  tailoring_report?: TailoringReport | null;
  page_count: number | null;
  edited_at: string | null;
  is_edited: boolean;
  warnings?: EditWarning[];
};

export type VersionComparison = {
  a: ResumeVersionDetail;
  b: ResumeVersionDetail;
};

export type JobState = "saved" | "hidden" | null;

export type JobSummary = {
  id: string;
  source: string;
  external_id: string;
  title: string;
  company: string;
  location: string;
  salary_min: number | null;
  salary_max: number | null;
  currency: string | null;
  employment_type: string | null;
  description: string;
  requirements: string[];
  skills: string[];
  url: string;
  posted_at: string | null;
  remote_type: string | null;
  experience_level: string | null;
  source_count: number;
  first_seen_at: string;
  last_seen_at: string;
  state: JobState;
  source_type: "native_provider" | "external_excel" | "external_csv" | "manual";
  original_source_label: string | null;
  import_batch_id: string | null;
  application_status: "applied" | "interviewing" | "rejected" | "offer" | null;
  applied_at: string | null;
  priority: "Apply First" | "Strong Match" | "Consider" | "Stretch" | "Low Match" | null;
  import_raw: Record<string, string | null> | null;
};

export type JobSearchResponse = {
  jobs: JobSummary[];
  total_results: number;
  page: number;
};

export type ImportBatch = {
  id: string;
  original_filename: string;
  uploaded_at: string;
  total_rows: number;
  valid_rows: number;
  duplicate_rows: number;
  missing_description_rows: number;
  invalid_rows: number;
  status: "pending" | "analyzing" | "done";
};

// GET /api/jobs/imports/{id}'s response -- the batch summary plus its jobs,
// already collapsed/hidden-filtered/priority-scored server-side (see
// _collapse_and_serialize in backend/app/api/jobs.py). Not rate-limited
// (unlike GET /api/jobs/search), so the batch-detail page reads jobs from
// here rather than a second, rated /search request.
export type ImportBatchDetailResponse = ImportBatch & { jobs: JobSummary[] };

export type ImportPreviewRow = { title: string; company: string; location: string; flag: string | null };

export type ImportPreview = {
  mapping: Record<string, string | null>;
  // Every column header the upload actually had, not just the ones the
  // backend's auto-detector matched to some field -- ColumnMappingForm
  // needs the full list so a header nothing auto-detected can still be
  // manually mapped.
  headers: string[];
  total_rows: number;
  valid_rows: number;
  missing_description_rows: number;
  invalid_rows: number;
  preview_rows: ImportPreviewRow[];
};

export type BulkOperation = {
  id: string;
  op_type: "analyze" | "tailor";
  status: "running" | "done";
  total: number;
  processed_count: number;
  failed_count: number;
  failed_job_ids: string[];
};

export type AdminUserRow = {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
};

export type ProviderConfig = {
  model: string;
  temperature: number | null;
  max_tokens_cap: number | null;
  retry_count: number | null;
  timeout_seconds: number | null;
};

export type ProviderRow = {
  id: string;
  kind: "job" | "llm";
  /** Selected by the backend's JOB_PROVIDER / AI_PROVIDER env setting. */
  active: boolean;
  enabled: boolean;
  connected: boolean;
  config: ProviderConfig | null;
  request_count_24h: number;
  error_count_24h: number;
  last_success_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
};

export type ProviderTestResult = {
  success: boolean;
  latency_ms: number;
  error: string | null;
};

export type TimeSeriesPoint = { date: string; value: number };
export type BreakdownPoint = { label: string; value: number };

export type OverviewMetrics = {
  window_days: number;
  total_users: number;
  active_users: number;
  new_users: number;
  resume_uploads: number;
  resumes_generated: number;
  jobs_searched: number;
  jobs_returned: number;
  jobs_exported: number;
  llm_usage: number;
  api_usage: number;
  errors: number;
  providers: {
    id: string;
    enabled: boolean;
    connected: boolean;
    request_count_24h: number;
    error_count_24h: number;
  }[];
};

export type AnalyticsData = {
  window_days: number;
  users_over_time: TimeSeriesPoint[];
  resume_generations: TimeSeriesPoint[];
  job_searches: TimeSeriesPoint[];
  jobs_discovered: TimeSeriesPoint[];
  most_searched_roles: BreakdownPoint[];
  most_searched_locations: BreakdownPoint[];
  job_sources: BreakdownPoint[];
  ai_usage: TimeSeriesPoint[];
  error_rates: TimeSeriesPoint[];
};

export type AuditLogRow = {
  id: string;
  user_id: string | null;
  email: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown> | null;
  created_at: string;
};

export type AuditLogResponse = {
  rows: AuditLogRow[];
  total: number;
  page: number;
  page_size: number;
};

export type DemoStatus = {
  demo_mode: boolean;
  ai_provider: "demo" | "ollama" | "real";
  job_provider: "demo" | "real";
};

// GET /api/skill-gaps (backend/app/schemas/skill_gaps.py). Every number is
// a counterfactual: the matcher re-run as if the resume listed the skill.
export type PriorityBand = "Apply First" | "Strong Match" | "Consider" | "Stretch" | "Low Match";

export type SkillBandMove = {
  job_id: string;
  title: string;
  company: string | null;
  url: string;
  from: PriorityBand;
  to: PriorityBand;
  before: number;
  after: number;
};

export type SkillGap = {
  key: string;
  skill: string;
  jobs_asking: number;
  jobs_to_strong: number;
  jobs_to_apply_first: number;
  avg_gain: number;
  band_moves: SkillBandMove[];
  ad_wording: string[];
};

export type SkillPathStop = { skill: string; new_strong: number; cumulative_strong: number };

export type UnanalysedJob = { id: string; kind: "job" | "jd"; title: string; analyse_url: string };

export type SkillGaps = {
  jobs_considered: number;
  jobs_unanalysed: UnanalysedJob[];
  capped: boolean;
  cap: number;
  current_bands: Record<PriorityBand, number>;
  skills: SkillGap[];
  path: SkillPathStop[];
  hint: string | null;
};
