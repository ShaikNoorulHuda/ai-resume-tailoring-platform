/** Display names for backend provider ids (app/core/provider_settings.py KNOWN_PROVIDERS). */
const PROVIDER_NAMES: Record<string, string> = {
  adzuna: "Adzuna",
  "demo-jobs": "Demo jobs",
  anthropic: "Anthropic",
  ollama: "Ollama (local)",
  "demo-ai": "Demo AI",
};

/** The env variable and value that selects each provider, shown on inactive cards. */
const PROVIDER_ENV: Record<string, string> = {
  adzuna: "JOB_PROVIDER=adzuna",
  "demo-jobs": "JOB_PROVIDER=demo",
  anthropic: "AI_PROVIDER=anthropic",
  ollama: "AI_PROVIDER=ollama",
  "demo-ai": "AI_PROVIDER=demo",
};

export function providerName(id: string): string {
  return PROVIDER_NAMES[id] ?? id;
}

export function providerEnvSetting(id: string): string | null {
  return PROVIDER_ENV[id] ?? null;
}
