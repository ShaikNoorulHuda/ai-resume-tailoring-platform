import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BulletListEditor } from "./BulletListEditor";

afterEach(cleanup);

describe("BulletListEditor", () => {
  it("edits, reorders, deletes and adds bullets", () => {
    const onChange = vi.fn();
    render(<BulletListEditor bullets={["One.", "Two."]} onChange={onChange} idPrefix="experience[0]" label="Acme" />);
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "Uno." } });
    expect(onChange).toHaveBeenLastCalledWith(["Uno.", "Two."]);
    fireEvent.click(screen.getByRole("button", { name: "Move bullet 2 up" }));
    expect(onChange).toHaveBeenLastCalledWith(["Two.", "One."]);
    fireEvent.click(screen.getByRole("button", { name: "Delete bullet 1" }));
    expect(onChange).toHaveBeenLastCalledWith(["Two."]);
    fireEvent.click(screen.getByRole("button", { name: /add bullet/i }));
    expect(onChange).toHaveBeenLastCalledWith(["One.", "Two.", ""]);
  });

  it("gives each bullet the warning-scroll id", () => {
    render(<BulletListEditor bullets={["One."]} onChange={() => {}} idPrefix="experience[0]" label="Acme" />);
    expect(document.getElementById("field-experience-0-bullets-0-")).not.toBeNull();
  });
});
