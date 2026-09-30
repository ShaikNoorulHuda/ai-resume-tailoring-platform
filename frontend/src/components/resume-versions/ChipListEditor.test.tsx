import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChipListEditor } from "./ChipListEditor";

afterEach(cleanup);

describe("ChipListEditor", () => {
  it("removes and adds de-duplicated chips", () => {
    const onChange = vi.fn();
    render(<ChipListEditor items={["Python", "Docker"]} onChange={onChange} idPrefix="key_skills" label="Key skills" />);
    fireEvent.click(screen.getByRole("button", { name: "Remove Python" }));
    expect(onChange).toHaveBeenLastCalledWith(["Docker"]);
    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: " docker " } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).toHaveBeenCalledTimes(1);
    fireEvent.change(input, { target: { value: "NLP" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).toHaveBeenLastCalledWith(["Python", "Docker", "NLP"]);
  });
});
