"use client";

import { motion } from "framer-motion";
import { FileCheck2, Sparkles, Target } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const STATS = [
  { label: "Profile completeness", value: "72%", icon: Sparkles },
  { label: "High-match jobs", value: "14", icon: Target },
  { label: "Resumes tailored", value: "6", icon: FileCheck2 },
];

export function DashboardPreview() {
  return (
    <section className="mx-auto max-w-5xl px-6 py-24 sm:py-28">
      <h2 className="mb-14 text-center text-3xl font-semibold tracking-tight sm:text-4xl">
        See it in action
      </h2>
      <motion.div
        initial={{ opacity: 0, y: 24 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.3 }}
        transition={{ duration: 0.5, ease: "easeOut" }}
        className="relative"
      >
        <div
          aria-hidden
          className="absolute inset-x-8 -top-6 -z-10 h-24 rounded-full bg-primary/20 blur-3xl"
        />
        <Card className="overflow-hidden border-border/60 py-0 shadow-2xl shadow-primary/10 ring-1 ring-primary/10">
          <CardHeader className="gap-0 border-b border-border/60 bg-muted/40 px-4 py-3">
            <div className="flex items-center gap-3">
              <div className="flex gap-1.5">
                <span className="size-2.5 rounded-full bg-destructive/50" />
                <span className="size-2.5 rounded-full bg-chart-4/60" />
                <span className="size-2.5 rounded-full bg-chart-3/60" />
              </div>
              <CardTitle className="text-xs font-normal text-muted-foreground">
                Dashboard preview
              </CardTitle>
            </div>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-4 bg-gradient-to-b from-transparent to-muted/20 p-6 sm:grid-cols-3">
            {STATS.map((stat) => {
              const Icon = stat.icon;
              return (
                <div
                  key={stat.label}
                  className="rounded-lg border border-border/60 bg-card p-4 shadow-sm"
                >
                  <div className="mb-2 flex items-center gap-2">
                    <div className="flex size-7 items-center justify-center rounded-md bg-primary/10 text-primary">
                      <Icon className="size-4" strokeWidth={2} />
                    </div>
                    <p className="text-xs text-muted-foreground">{stat.label}</p>
                  </div>
                  <p className="text-2xl font-semibold tracking-tight">{stat.value}</p>
                </div>
              );
            })}
          </CardContent>
        </Card>
      </motion.div>
    </section>
  );
}
