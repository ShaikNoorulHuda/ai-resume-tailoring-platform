import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Resume } from "@/lib/types";

import { ResumeEditor, savableProfile } from "./ResumeEditor";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function resume(): Resume {
  return {
    original_filename: "cv.pdf",
    file_type: "pdf",
    file_size_bytes: 1,
    uploaded_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
    field_provenance: {} as Resume["field_provenance"],
    structured_profile: {
      personal_information: { name: "Jane", email: null, phone: null, location: null, linkedin: null },
      summary: null,
      education: [],
      experience: [
        { title: "Data Engineer", company: "Acme", start_date: null, end_date: null, description: "• Built Airflow pipelines\n• Led the dbt migration" },
      ],
      projects: ["Chatbot\n• Built the API\n• Wrote the docs", "Recipe Site\n• Made it"],
      skills: { programming: ["Python"] },
      certifications: [],
      languages: [],
      achievements: [],
    } as unknown as Resume["structured_profile"],
  };
}

function lastSavedProfile(fetchMock: ReturnType<typeof vi.fn>) {
  const [, init] = fetchMock.mock.calls.at(-1)!;
  return JSON.parse(init.body).structured_profile;
}

describe("ResumeEditor", () => {
  it("edits each project as a title plus bullets, never splitting projects apart", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    render(<ResumeEditor resume={resume()} />);

    expect(screen.getByLabelText("Project 1 title")).toHaveProperty("value", "Chatbot");
    fireEvent.change(screen.getByLabelText("Chatbot bullet 2"), { target: { value: "Wrote the user guide" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(lastSavedProfile(fetchMock).projects).toEqual([
      "Chatbot\n• Built the API\n• Wrote the user guide",
      "Recipe Site\n• Made it",
    ]);
  });

  it("keeps unpunctuated experience bullets separate", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    render(<ResumeEditor resume={resume()} />);

    expect(screen.getByLabelText("Data Engineer bullet 1")).toHaveProperty("value", "Built Airflow pipelines");
    fireEvent.click(screen.getAllByRole("button", { name: /add bullet/i })[0]);
    fireEvent.change(screen.getByLabelText("Data Engineer bullet 3"), { target: { value: "Ran the on-call rota" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(lastSavedProfile(fetchMock).experience[0].description).toBe(
      "• Built Airflow pipelines\n• Led the dbt migration\n• Ran the on-call rota",
    );
  });
});

describe("savableProfile", () => {
  it("drops blank bullets and projects that were added but never filled in", () => {
    const profile = resume().structured_profile;
    profile.experience[0].description = "• Built Airflow pipelines\n• ";
    profile.projects = [...profile.projects, ""];
    const saved = savableProfile(profile);
    expect(saved.experience[0].description).toBe("• Built Airflow pipelines");
    expect(saved.projects).toEqual(["Chatbot\n• Built the API\n• Wrote the docs", "Recipe Site\n• Made it"]);
  });
});
