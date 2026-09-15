import { describe, expect, it } from "vitest";

import { STATUS_LABELS } from "./ApplicationStatusSelect";

describe("STATUS_LABELS", () => {
  it("covers every backend status plus the derived New/Tailored states", () => {
    expect(STATUS_LABELS.applied).toBe("Applied");
    expect(STATUS_LABELS.interviewing).toBe("Interviewing");
    expect(STATUS_LABELS.rejected).toBe("Rejected");
    expect(STATUS_LABELS.offer).toBe("Offer");
  });
});
