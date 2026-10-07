import { describe, expect, it } from "vitest";

import { providerEnvSetting, providerName } from "./providerNames";

describe("providerName", () => {
  it("names every backend provider id", () => {
    expect(providerName("adzuna")).toBe("Adzuna");
    expect(providerName("demo-jobs")).toBe("Demo jobs");
    expect(providerName("anthropic")).toBe("Anthropic");
    expect(providerName("ollama")).toBe("Ollama (local)");
    expect(providerName("demo-ai")).toBe("Demo AI");
  });

  it("falls back to the raw id for an unknown provider", () => {
    expect(providerName("new-thing")).toBe("new-thing");
  });
});

describe("providerEnvSetting", () => {
  it("returns the env setting that selects the provider", () => {
    expect(providerEnvSetting("ollama")).toBe("AI_PROVIDER=ollama");
    expect(providerEnvSetting("demo-jobs")).toBe("JOB_PROVIDER=demo");
    expect(providerEnvSetting("new-thing")).toBeNull();
  });
});
