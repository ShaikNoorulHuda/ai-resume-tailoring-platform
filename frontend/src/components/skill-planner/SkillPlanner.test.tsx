import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

import type { SkillGaps } from "@/lib/types";
import { SkillPlanner } from "./SkillPlanner";

afterEach(cleanup);

const HINT = "Save or apply to jobs, or paste a job description, to see which skills would move them.";

const DATA: SkillGaps = {
  jobs_considered: 4,
  jobs_unanalysed: [{ id: "u1", kind: "job", title: "Platform Engineer", analyse_url: "/jobs/u1" }],
  capped: false,
  cap: 200,
  current_bands: { "Apply First": 0, "Strong Match": 1, Consider: 2, Stretch: 1, "Low Match": 0 },
  skills: [
    {
      key: "kubernetes", skill: "Kubernetes", jobs_asking: 2, jobs_to_strong: 2, jobs_to_apply_first: 0, avg_gain: 9.5,
      band_moves: [
        { job_id: "j1", title: "Data Engineer", company: "Acme", url: "/jobs/j1", from: "Consider", to: "Strong Match", before: 64, after: 74 },
        { job_id: "j2", title: "ML Engineer", company: null, url: "/job-descriptions/j2", from: "Consider", to: "Strong Match", before: 62, after: 71 },
      ],
      ad_wording: ["Experience deploying services on Kubernetes"],
    },
    {
      key: "terraform", skill: "Terraform", jobs_asking: 1, jobs_to_strong: 0, jobs_to_apply_first: 0, avg_gain: 5,
      band_moves: [
        { job_id: "j3", title: "Cloud Engineer", company: "Beta", url: "/jobs/j3", from: "Stretch", to: "Consider", before: 50, after: 55 },
      ],
      ad_wording: ["Terraform"],
    },
  ],
  path: [
    { skill: "Kubernetes", new_strong: 2, cumulative_strong: 3 },
    { skill: "Terraform", new_strong: 0, cumulative_strong: 3 },
  ],
  hint: null,
};

function selected(name: RegExp) {
  return screen.getByRole("option", { name }).getAttribute("aria-selected");
}

describe("SkillPlanner", () => {
  it("shows the question, today's bands and the top skill's band moves", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    expect(screen.getByText("If you learned one more skill, which jobs would move?")).toBeTruthy();
    expect(selected(/Kubernetes/)).toBe("true");
    const table = screen.getByRole("table", { name: "Band moves if you learned Kubernetes" });
    expect(within(table).getByRole("link", { name: "Data Engineer" }).getAttribute("href")).toBe("/jobs/j1");
    expect(within(table).getByText("74")).toBeTruthy();
    expect(screen.getByText("Experience deploying services on Kubernetes")).toBeTruthy();
  });

  it("selects a skill by click and by keyboard", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    fireEvent.click(screen.getByRole("option", { name: /Terraform/ }));
    expect(screen.getByRole("table", { name: "Band moves if you learned Terraform" })).toBeTruthy();

    const listbox = screen.getByRole("listbox");
    fireEvent.keyDown(listbox, { key: "Home" });
    expect(selected(/Kubernetes/)).toBe("true");
    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    expect(selected(/Terraform/)).toBe("true");
    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    expect(selected(/Terraform/)).toBe("true");
    fireEvent.keyDown(listbox, { key: "ArrowUp" });
    expect(selected(/Kubernetes/)).toBe("true");
  });

  it("links 'I already have this' to the skill-evidence editor", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    expect(screen.getByRole("link", { name: "I already have this" }).getAttribute("href")).toBe("/resume#skill-evidence");
  });

  it("shows the learning path and the jobs not analysed yet", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    const path = screen.getByRole("list", { name: "Suggested learning path" });
    expect(within(path).getAllByRole("listitem")).toHaveLength(2);
    expect(within(path).getByText("+2 jobs at Strong Match · 3 in total")).toBeTruthy();
    expect(screen.getByText("1 job not analysed yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Analyse “Platform Engineer”" }).getAttribute("href")).toBe("/jobs/u1");
  });

  it("describes the path the way it is picked: Strong Match lifts, then average gain", () => {
    const { container } = render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    const text = container.textContent ?? "";
    expect(text).toContain("the skill that would lift the most jobs to Strong Match");
    expect(text).toContain("the bigger average score gain");
    expect(text).not.toContain("move the most jobs");
  });

  it("only ever says what would happen", () => {
    const { container } = render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    expect(container.textContent).not.toMatch(/you match/i);
    expect(container.textContent).toMatch(/would/);
  });

  it("says the specific counterfactual for the selected skill", () => {
    const { container } = render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    const text = container.textContent ?? "";
    expect(text).toContain("If you learned Kubernetes");
    expect(text).toContain("2 jobs would move up to Strong Match or higher and 0 jobs to Apply First.");
    expect(text).toContain("2 would reach Strong Match · 2 ask for it");
  });

  it("keeps bars within 100% and avoids an 'of' fraction when more jobs move than ask", () => {
    const odd: SkillGaps = {
      ...DATA,
      skills: [{ ...DATA.skills[0], jobs_asking: 1, jobs_to_strong: 3 }, DATA.skills[1]],
    };
    const { container } = render(<SkillPlanner status={200} data={odd} errorMessage={null} />);
    const widths = Array.from(container.querySelectorAll<HTMLElement>("[data-bar]")).map((el) =>
      parseFloat(el.style.width),
    );
    expect(widths.length).toBe(4);
    for (const w of widths) expect(w).toBeLessThanOrEqual(100);
    const option = screen.getByRole("option", { name: /Kubernetes/ });
    expect(option.textContent).toContain("3 would reach Strong Match · 1 ask for it");
    expect(option.textContent).not.toMatch(/\d+ of \d+/);
  });

  it("states the cap when the list is capped", () => {
    render(<SkillPlanner status={200} data={{ ...DATA, capped: true, cap: 200 }} errorMessage={null} />);
    expect(screen.getByText("Showing your 200 most recently updated jobs.")).toBeTruthy();
  });

  it("explains when no analysed job asks for a missing skill", () => {
    render(<SkillPlanner status={200} data={{ ...DATA, skills: [], path: [] }} errorMessage={null} />);
    expect(screen.getByText(/None of your analysed jobs asks for a skill/)).toBeTruthy();
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("shows the skills but no path list when no single skill would move a job", () => {
    render(<SkillPlanner status={200} data={{ ...DATA, path: [] }} errorMessage={null} />);
    expect(screen.getByText(/No single skill would move any of these jobs/)).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Suggested learning path" })).toBeNull();
    expect(screen.getByRole("listbox")).toBeTruthy();
  });

  it("shows a single band chip when a job stays in its band", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    fireEvent.click(screen.getByRole("option", { name: /Terraform/ }));
    const table = screen.getByRole("table", { name: "Band moves if you learned Terraform" });
    const row = within(table).getByRole("link", { name: "Cloud Engineer" }).closest("tr") as HTMLElement;
    expect(row.textContent).toContain("Stretch");
    expect(row.textContent).toContain("Consider");
    const same: SkillGaps = {
      ...DATA,
      skills: [{ ...DATA.skills[1], band_moves: [{ ...DATA.skills[1].band_moves[0], from: "Stretch", to: "Stretch" }] }],
    };
    cleanup();
    render(<SkillPlanner status={200} data={same} errorMessage={null} />);
    const t2 = screen.getByRole("table", { name: "Band moves if you learned Terraform" });
    const r2 = within(t2).getByRole("link", { name: "Cloud Engineer" }).closest("tr") as HTMLElement;
    expect(r2.textContent).not.toContain("→");
    expect(r2.textContent).not.toContain("would become");
  });

  it("asks for a resume when the API returns 409", () => {
    render(<SkillPlanner status={409} data={null} errorMessage="Upload or build your resume first" />);
    expect(screen.getByText("Upload or build your resume first")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to My Resume" }).getAttribute("href")).toBe("/resume");
  });

  it("shows the hint when nothing is in scope", () => {
    const empty: SkillGaps = {
      ...DATA, jobs_considered: 0, jobs_unanalysed: [], skills: [], path: [], hint: HINT,
      current_bands: { "Apply First": 0, "Strong Match": 0, Consider: 0, Stretch: 0, "Low Match": 0 },
    };
    render(<SkillPlanner status={200} data={empty} errorMessage={null} />);
    expect(screen.getByText(HINT)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Find jobs" }).getAttribute("href")).toBe("/jobs");
    expect(screen.getByRole("link", { name: "Paste a job description" }).getAttribute("href")).toBe("/job-descriptions");
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("asks to analyse the jobs first when none in scope is analysed yet", () => {
    const waiting: SkillGaps = {
      ...DATA, jobs_considered: 0, skills: [], path: [], hint: null,
      jobs_unanalysed: [
        { id: "u1", kind: "job", title: "Platform Engineer", analyse_url: "/jobs/u1" },
        { id: "u2", kind: "jd", title: "Data Analyst", analyse_url: "/job-descriptions/u2" },
      ],
      current_bands: { "Apply First": 0, "Strong Match": 0, Consider: 0, Stretch: 0, "Low Match": 0 },
    };
    const { container } = render(<SkillPlanner status={200} data={waiting} errorMessage={null} />);
    expect(screen.getByText("Analyse these jobs first")).toBeTruthy();
    expect(screen.getByText("2 jobs not analysed yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Analyse “Data Analyst”" }).getAttribute("href")).toBe("/job-descriptions/u2");
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/None of your analysed jobs/);
    expect(text).not.toMatch(/across your 0 analysed jobs/);
    expect(text).not.toContain("Strong Match");
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("shows an error state", () => {
    render(<SkillPlanner status={500} data={null} errorMessage={null} />);
    expect(screen.getByRole("alert").textContent).toMatch(/Couldn't load the skill planner\./);
  });
});
