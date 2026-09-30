import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import type { OmittedItem } from "@/lib/types";
import { OmittedItemsPanel } from "./OmittedItemsPanel";

afterEach(cleanup);

const project: OmittedItem = {
  id: "p1", kind: "project", title: "Recipe site", content: "Recipe site\nMade site.", score: 0,
  reason: "low_match", detail: "matches 0 of 14 job keywords",
};
const bullet: OmittedItem = {
  id: "b1", kind: "experience_bullet", title: "Ran standups.", content: "Ran standups.", score: 0,
  reason: "fit", detail: "dropped to fit 2 pages", parent: { kind: "experience", title: "Eng – Acme" },
};

describe("OmittedItemsPanel", () => {
  it("shows reasons and adds items back", () => {
    const onAddBack = vi.fn();
    render(<OmittedItemsPanel items={[project, bullet]} projectTitles={["Chatbot"]} onAddBack={onAddBack} onSwap={() => {}} />);
    expect(screen.getByText("Low match — matches 0 of 14 job keywords")).toBeTruthy();
    expect(screen.getByText("Dropped to fit 2 pages")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add back Recipe site" }));
    expect(onAddBack).toHaveBeenCalledWith(project);
  });

  it("swaps a project with a chosen kept project", () => {
    const onSwap = vi.fn();
    render(<OmittedItemsPanel items={[project]} projectTitles={["Chatbot", "CLI"]} onAddBack={() => {}} onSwap={onSwap} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Swap Recipe site with" }), { target: { value: "1" } });
    expect(onSwap).toHaveBeenCalledWith(1, project);
  });

  it("says when nothing was left out", () => {
    render(<OmittedItemsPanel items={[]} projectTitles={[]} onAddBack={() => {}} onSwap={() => {}} />);
    expect(screen.getByText("Nothing was left out of this version.")).toBeTruthy();
  });
});
