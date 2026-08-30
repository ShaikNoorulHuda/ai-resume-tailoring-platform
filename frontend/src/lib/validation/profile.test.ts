import { describe, expect, it } from "vitest";

import { toFormValues, toProfileUpdatePayload, type ProfileFormValues } from "./profile";

const FULL_FORM_VALUES: ProfileFormValues = {
  phone: "",
  location: "London",
  current_role: "Data Scientist",
  target_roles: "AI Engineer, ML Engineer",
  years_experience: "5",
  industries: "Tech, Finance",
  skills_programming: "Python, SQL",
  skills_data: "",
  skills_cloud: "AWS",
  skills_ai_ml: "",
  skills_databases: "",
  skills_tools: "",
  preferred_countries: "UK",
  preferred_cities: "London, Manchester",
  remote_preference: "remote",
  salary_min: "50000",
  salary_max: "80000",
  salary_currency: "GBP",
  job_types: "full_time",
  work_authorization: "",
};

describe("toProfileUpdatePayload", () => {
  it("splits comma-separated fields into trimmed arrays", () => {
    const payload = toProfileUpdatePayload(FULL_FORM_VALUES);
    expect(payload.target_roles).toEqual(["AI Engineer", "ML Engineer"]);
    expect(payload.skills.programming).toEqual(["Python", "SQL"]);
    expect(payload.skills.data).toEqual([]);
  });

  it("converts numeric strings to numbers", () => {
    const payload = toProfileUpdatePayload(FULL_FORM_VALUES);
    expect(payload.years_experience).toBe(5);
    expect(payload.salary_min).toBe(50000);
  });

  it("converts blank strings to null, not empty strings", () => {
    const payload = toProfileUpdatePayload(FULL_FORM_VALUES);
    expect(payload.phone).toBeNull();
    expect(payload.work_authorization).toBeNull();
  });
});

describe("toFormValues", () => {
  it("round-trips through toProfileUpdatePayload", () => {
    const profile = {
      phone: "+44 123",
      location: "London",
      current_role: "Data Scientist",
      target_roles: ["AI Engineer"],
      years_experience: 5,
      industries: ["Tech"],
      skills: { programming: ["Python"], data: [], cloud: [], ai_ml: [], databases: [], tools: [] },
      preferred_countries: ["UK"],
      preferred_cities: ["London"],
      remote_preference: "remote",
      salary_min: 50000,
      salary_max: 80000,
      salary_currency: "GBP",
      job_types: ["full_time"],
      work_authorization: null,
    };
    const formValues = toFormValues(profile);
    const payload = toProfileUpdatePayload(formValues);
    expect(payload.target_roles).toEqual(["AI Engineer"]);
    expect(payload.skills.programming).toEqual(["Python"]);
    expect(payload.salary_min).toBe(50000);
    expect(payload.work_authorization).toBeNull();
  });
});
