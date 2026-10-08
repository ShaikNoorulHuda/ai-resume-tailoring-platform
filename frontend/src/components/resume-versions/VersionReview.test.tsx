import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ResumeVersionDetail } from "@/lib/types";
import { VersionReview } from "./VersionReview";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function makeVersion(overrides: Partial<ResumeVersionDetail> = {}): ResumeVersionDetail {
  return {
    id: "v1",
    job_description_id: "jd1",
    job_title: "Python Engineer",
    version_number: 1,
    overall_score: 70,
    ats_score: 80,
    created_at: "2026-09-30T10:00:00Z",
    structured_profile: {
      personal_information: { name: "Ada", email: null, phone: null },
      summary: "Backend engineer.",
      education: [{ degree: "BSc", institution: "Uni", start_date: null, end_date: null }],
      experience: [
        { title: "Engineer", company: "Acme", start_date: "2020", end_date: "2024", description: "Built APIs.\nRan tests." },
      ],
      projects: ["Chatbot\nMade a bot."],
      skills: { programming: ["Python"] },
      certifications: [],
      languages: [],
      achievements: [],
      key_skills: ["Python"],
    },
    match_result: { overall_score: 70, categories: {}, requirements: [] },
    ats_result: { score: 80, issues: [] },
    tailoring_report: null,
    page_count: 2,
    edited_at: null,
    is_edited: false,
    warnings: [],
    ...overrides,
  };
}

describe("VersionReview", () => {
  it("shows the unsaved-changes dot only after an edit", () => {
    render(<VersionReview initial={makeVersion()} />);
    expect(screen.queryByLabelText("Unsaved changes")).toBeNull();
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true);

    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Backend and data engineer." } });

    expect(screen.getByLabelText("Unsaved changes")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("saves the edited profile with PUT and replaces state from the response", async () => {
    const saved = makeVersion({
      structured_profile: { ...makeVersion().structured_profile, experience: [
        { title: "Engineer", company: "Acme", start_date: "2020", end_date: "2024", description: "Ran tests." },
      ] },
      match_result: { overall_score: 64, categories: {}, requirements: [] },
      ats_result: { score: 91, issues: [] },
      is_edited: true,
      edited_at: "2026-09-30T11:00:00Z",
      warnings: [{ where: "summary", term: "SQL", kind: "term" }],
    });
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ data: saved, error: null }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<VersionReview initial={makeVersion()} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Delete bullet 1" })[0]);
    expect(screen.getByLabelText("Unsaved changes")).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/resume-versions/v1");
    expect(init.method).toBe("PUT");
    const sent = JSON.parse(init.body);
    expect(sent.structured_profile.experience[0].description).toBe("• Ran tests.");
    expect(sent.structured_profile.summary).toBe("Backend engineer.");

    // state now comes from the server: rescored tiles, warnings, clean again, Reset available
    expect(screen.queryByLabelText("Unsaved changes")).toBeNull();
    expect(screen.getByText("64%")).toBeTruthy();
    expect(screen.getByText("91/100")).toBeTruthy();
    expect(screen.getByText(/in Summary isn't in your base resume/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Reset to generated/ })).toBeTruthy();
    const frame = document.querySelector('iframe[title="Resume PDF preview"]') as HTMLIFrameElement;
    expect(frame.getAttribute("src")).toContain(encodeURIComponent("2026-09-30T11:00:00Z"));
  });

  it("keeps the edits and shows an error when saving fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({ data: null, error: { message: "Nope" } }) }));
    render(<VersionReview initial={makeVersion()} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed." } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    expect(screen.getByRole("alert").textContent).toBe("Nope");
    expect((screen.getByRole("textbox", { name: "Summary" }) as HTMLTextAreaElement).value).toBe("Changed.");
    expect(screen.getByLabelText("Unsaved changes")).toBeTruthy();
  });

  it("offers Reset only for an edited version, behind an inline confirm", async () => {
    render(<VersionReview initial={makeVersion()} />);
    expect(screen.queryByRole("button", { name: /Reset to generated/ })).toBeNull();
    cleanup();

    const reset = makeVersion({ is_edited: false });
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ data: reset, error: null }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<VersionReview initial={makeVersion({ is_edited: true, edited_at: "2026-09-30T11:00:00Z" })} />);
    fireEvent.click(screen.getByRole("button", { name: /Reset to generated/ }));
    expect(screen.getByText("Undo all your edits?")).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Yes, reset" }));
    });
    expect(fetchMock).toHaveBeenCalledWith("/api/resume-versions/v1/reset", { method: "POST" });
    expect(screen.queryByRole("button", { name: /Reset to generated/ })).toBeNull();
  });

  it("asks to save before downloading while there are unsaved edits", () => {
    render(<VersionReview initial={makeVersion()} />);
    expect(screen.getByRole("link", { name: /Download PDF/ }).getAttribute("href")).toBe("/api/resume-versions/v1/pdf");
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed." } });
    expect(screen.queryByRole("link", { name: /Download PDF/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Download PDF/ }));
    expect(screen.getByText("Save first so the download includes your edits")).toBeTruthy();
  });

  it("keeps a newly added empty bullet on screen and does not save it", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ data: makeVersion(), error: null }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<VersionReview initial={makeVersion()} />);
    const before = screen.getAllByRole("textbox", { name: /^Engineer bullet/ }).length;
    fireEvent.click(screen.getAllByRole("button", { name: /add bullet/i })[0]);
    expect(screen.getAllByRole("textbox", { name: /^Engineer bullet/ })).toHaveLength(before + 1);
    // an empty bullet alone is not an edit worth saving
    expect(screen.queryByLabelText("Unsaved changes")).toBeNull();
    fireEvent.change(screen.getByRole("textbox", { name: `Engineer bullet ${before + 1}` }), { target: { value: "Shipped v2." } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    const sent = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(sent.structured_profile.experience[0].description).toBe("• Built APIs.\n• Ran tests.\n• Shipped v2.");
  });

  it("shows unpunctuated stored bullets one per box and saves them separately", async () => {
    const stored = makeVersion();
    stored.structured_profile.experience[0].description = "• Built Python APIs\n• Deployed Docker services";
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ data: stored, error: null }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<VersionReview initial={stored} />);
    const boxes = screen.getAllByRole("textbox", { name: /^Engineer bullet/ }) as HTMLTextAreaElement[];
    expect(boxes.map((b) => b.value)).toEqual(["Built Python APIs", "Deployed Docker services"]);
    expect(screen.queryByLabelText("Unsaved changes")).toBeNull();

    fireEvent.change(boxes[1], { target: { value: "Deployed Docker services on AWS" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    const sent = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(sent.structured_profile.experience[0].description).toBe("• Built Python APIs\n• Deployed Docker services on AWS");
  });

  it("moves focus to the section heading after removing a job", () => {
    render(<VersionReview initial={makeVersion()} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove job Engineer" }));
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Work experience" }));
    expect(screen.getByLabelText("Unsaved changes")).toBeTruthy();
  });

  it("shows a failed save's error outside the editor pane, even on the Preview tab", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({ data: null, error: { message: "Nope" } }) }));
    render(<VersionReview initial={makeVersion()} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed." } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toBe("Nope");
    // the editor pane is display:none (`hidden`) below lg while Preview is active
    expect(alert.closest(".hidden")).toBeNull();
  });

  it("adds a left-out item back exactly once and drops it from the panel", async () => {
    const recipe = {
      id: "p9", kind: "project" as const, title: "Recipe site", content: "Recipe site\nMade a site.", score: 0,
      reason: "low_match" as const, detail: "matches 0 of 3 job keywords",
    };
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ data: makeVersion(), error: null }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<VersionReview initial={makeVersion({
      tailoring_report: { selection: { kept: [], omitted: [recipe], fit_failed: false } } as unknown as ResumeVersionDetail["tailoring_report"],
    })} />);

    fireEvent.click(screen.getByRole("button", { name: "Add back Recipe site" }));
    expect(screen.queryByRole("button", { name: "Add back Recipe site" })).toBeNull();
    expect(screen.getByText("Nothing was left out of this version.")).toBeTruthy();
    expect(screen.getAllByDisplayValue("Recipe site")).toHaveLength(1);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    const sent = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(sent.structured_profile.projects.filter((p: string) => p.startsWith("Recipe site"))).toHaveLength(1);
  });

  it("lists an added-back item again when it is removed before saving", () => {
    const recipe = {
      id: "p9", kind: "project" as const, title: "Recipe site", content: "Recipe site\nMade a site.", score: 0,
      reason: "low_match" as const, detail: "matches 0 of 3 job keywords",
    };
    render(<VersionReview initial={makeVersion({
      tailoring_report: { selection: { kept: [], omitted: [recipe], fit_failed: false } } as unknown as ResumeVersionDetail["tailoring_report"],
    })} />);

    fireEvent.click(screen.getByRole("button", { name: "Add back Recipe site" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove project Recipe site" }));
    expect(screen.getByRole("button", { name: "Add back Recipe site" })).toBeTruthy();
  });

  it("clears a failed save's error once the user edits again", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({ data: null, error: { message: "Nope" } }) }));
    render(<VersionReview initial={makeVersion()} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed." } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    expect(screen.getByRole("alert").textContent).toBe("Nope");
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed again." } });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("locks the editor and the reset confirm while a request is in flight", async () => {
    let resolve: (v: unknown) => void = () => {};
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise((r) => { resolve = r; })));
    render(<VersionReview initial={makeVersion({ is_edited: true, edited_at: "2026-09-30T11:00:00Z" })} />);
    fireEvent.click(screen.getByRole("button", { name: /Reset to generated/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed." } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    });
    expect(screen.getByRole("textbox", { name: "Summary" }).matches(":disabled")).toBe(true);
    expect((screen.getByRole("button", { name: "Yes, reset" }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => {
      resolve({ ok: true, json: async () => ({ data: makeVersion({ is_edited: true }), error: null }) });
    });
    expect(screen.getByRole("textbox", { name: "Summary" }).matches(":disabled")).toBe(false);
  });

  it("keeps focus on the job that moved, not the slot it left", () => {
    const base = makeVersion();
    const second = { ...base.structured_profile.experience[0], title: "Analyst" };
    const third = { ...base.structured_profile.experience[0], title: "Intern" };
    render(<VersionReview initial={makeVersion({
      structured_profile: { ...base.structured_profile, experience: [...base.structured_profile.experience, second, third] },
    })} />);

    const up = screen.getByRole("button", { name: "Move Intern up" });
    up.focus();
    fireEvent.click(up);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Move Intern up" }));
    fireEvent.click(document.activeElement!);
    // now first: its up button is disabled, so focus falls to its down button
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Move Intern down" }));
    expect(screen.getAllByRole("textbox", { name: "Title" }).map((t) => (t as HTMLInputElement).value)).toEqual(["Intern", "Engineer", "Analyst"]);
  });

  it("names the remove-job button with its visible text", () => {
    render(<VersionReview initial={makeVersion()} />);
    expect(screen.getByRole("button", { name: "Remove job Engineer" })).toBeTruthy();
  });

  it("confirms before leaving with unsaved edits", () => {
    render(<VersionReview initial={makeVersion()} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "Changed." } });
    fireEvent.click(screen.getByRole("link", { name: /Back to job/ }));
    expect(screen.getByText(/You have unsaved changes/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Leave without saving" }).getAttribute("href")).toBe("/job-descriptions/jd1");
    fireEvent.click(screen.getByRole("button", { name: "Stay" }));
    expect(screen.queryByText(/You have unsaved changes/)).toBeNull();
  });
});
