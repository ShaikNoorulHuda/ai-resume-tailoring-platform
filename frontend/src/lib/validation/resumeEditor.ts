export function skillsToFormText(skills: Record<string, string[]>, category: string): string {
  return (skills[category] ?? []).join(", ");
}

export function skillsFromFormText(
  current: Record<string, string[]>,
  category: string,
  text: string
): Record<string, string[]> {
  const parsed = text
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  return { ...current, [category]: parsed };
}

export function listToFormText(items: string[]): string {
  return items.join("\n");
}

export function listFromFormText(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}
