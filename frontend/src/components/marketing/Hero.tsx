import Link from "next/link";
import { Button } from "@/components/ui/button";

export function Hero() {
  return (
    <section className="mx-auto flex max-w-5xl flex-col items-center gap-6 px-6 py-24 text-center">
      <span className="rounded-full border border-border px-3 py-1 text-xs font-medium text-muted-foreground">
        AI Career Intelligence
      </span>
      <h1 className="text-4xl font-semibold tracking-tight sm:text-6xl">
        Your AI-Powered Career Intelligence Platform
      </h1>
      <p className="max-w-2xl text-lg text-muted-foreground">
        Tailor your resume to any job description in seconds, and let AI
        surface the roles that actually fit your career profile — never
        fabricated, always traceable back to your real experience.
      </p>
      <div className="flex flex-wrap items-center justify-center gap-3">
        <Button asChild size="lg">
          <Link href="/register">Get Started</Link>
        </Button>
        <Button asChild size="lg" variant="outline">
          <Link href="#features">Explore Features</Link>
        </Button>
      </div>
    </section>
  );
}
