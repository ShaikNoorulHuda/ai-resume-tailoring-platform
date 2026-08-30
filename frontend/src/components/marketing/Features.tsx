import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const FEATURES = [
  { title: "AI Resume Tailoring", description: "Rewrites and reorders your real experience to match a specific job description — never invents it." },
  { title: "ATS Optimization", description: "Clean, parseable formatting and keyword coverage scored against the job description." },
  { title: "Intelligent Job Matching", description: "Personalized match scores across skills, experience, education, and technology." },
  { title: "Multi-source Job Search", description: "Search across configured job providers from one dashboard." },
  { title: "Salary & Location Filters", description: "Filter by location, remote type, salary range, and experience level." },
  { title: "Job Match Scoring", description: "See exactly why a job matches — and what's missing — before you apply." },
  { title: "Excel Job Export", description: "Export matching jobs, with full descriptions, to a professionally formatted spreadsheet." },
  { title: "Career Profile Intelligence", description: "One structured profile built from your resume, reused across every search." },
];

export function Features() {
  return (
    <section id="features" className="mx-auto max-w-6xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">
        Everything you need to land the right role
      </h2>
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
        {FEATURES.map((feature) => (
          <Card key={feature.title}>
            <CardHeader>
              <CardTitle className="text-base">{feature.title}</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">{feature.description}</CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}
