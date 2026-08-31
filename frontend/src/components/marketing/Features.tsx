"use client";

import { motion } from "framer-motion";
import {
  BarChart3,
  FileSpreadsheet,
  FileText,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Target,
  UserRoundCheck,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const FEATURES = [
  {
    title: "AI Resume Tailoring",
    description: "Rewrites and reorders your real experience to match a specific job description — never invents it.",
    icon: FileText,
  },
  {
    title: "ATS Optimization",
    description: "Clean, parseable formatting and keyword coverage scored against the job description.",
    icon: ShieldCheck,
  },
  {
    title: "Intelligent Job Matching",
    description: "Personalized match scores across skills, experience, education, and technology.",
    icon: Target,
  },
  {
    title: "Multi-source Job Search",
    description: "Search across configured job providers from one dashboard.",
    icon: Search,
  },
  {
    title: "Salary & Location Filters",
    description: "Filter by location, remote type, salary range, and experience level.",
    icon: SlidersHorizontal,
  },
  {
    title: "Job Match Scoring",
    description: "See exactly why a job matches — and what's missing — before you apply.",
    icon: BarChart3,
  },
  {
    title: "Excel Job Export",
    description: "Export matching jobs, with full descriptions, to a professionally formatted spreadsheet.",
    icon: FileSpreadsheet,
  },
  {
    title: "Career Profile Intelligence",
    description: "One structured profile built from your resume, reused across every search.",
    icon: UserRoundCheck,
  },
];

const container = {
  hidden: {},
  show: {
    transition: { staggerChildren: 0.08 },
  },
};

const item = {
  hidden: { opacity: 0, y: 20 },
  show: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.4, ease: "easeOut" as const },
  },
};

export function Features() {
  return (
    <section id="features" className="mx-auto max-w-6xl px-6 py-24 sm:py-28">
      <h2 className="mb-14 text-center text-3xl font-semibold tracking-tight sm:text-4xl">
        Everything you need to land the right role
      </h2>
      <motion.div
        variants={container}
        initial="hidden"
        whileInView="show"
        viewport={{ once: true, amount: 0.2 }}
        className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4"
      >
        {FEATURES.map((feature) => {
          const Icon = feature.icon;
          return (
            <motion.div key={feature.title} variants={item}>
              <Card className="h-full border-border/60 shadow-sm transition-all duration-300 hover:-translate-y-1 hover:border-primary/40 hover:shadow-lg hover:shadow-primary/10">
                <CardHeader>
                  <div className="mb-3 flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-primary/15">
                    <Icon className="size-5" strokeWidth={2} />
                  </div>
                  <CardTitle className="text-base">{feature.title}</CardTitle>
                </CardHeader>
                <CardContent className="text-sm text-muted-foreground">
                  {feature.description}
                </CardContent>
              </Card>
            </motion.div>
          );
        })}
      </motion.div>
    </section>
  );
}
