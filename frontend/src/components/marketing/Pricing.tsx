"use client";

import { motion } from "framer-motion";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const PLANS = [
  { name: "Free", price: "£0", description: "Career profile, resume tailoring, and job search essentials." },
  { name: "Pro", price: "Coming soon", description: "Higher search limits and advanced AI features." },
  { name: "Team", price: "Coming soon", description: "For career coaches and agencies managing multiple candidates." },
];

const container = {
  hidden: {},
  show: {
    transition: { staggerChildren: 0.1 },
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

export function Pricing() {
  return (
    <section id="pricing" className="mx-auto max-w-6xl px-6 py-24 sm:py-28">
      <h2 className="mb-14 text-center text-3xl font-semibold tracking-tight sm:text-4xl">
        Pricing
      </h2>
      <motion.div
        variants={container}
        initial="hidden"
        whileInView="show"
        viewport={{ once: true, amount: 0.2 }}
        className="grid grid-cols-1 gap-6 sm:grid-cols-3"
      >
        {PLANS.map((plan) => {
          const isFree = plan.name === "Free";
          return (
            <motion.div key={plan.name} variants={item} className="relative h-full">
              {isFree && (
                <span className="absolute -top-3 left-1/2 z-10 -translate-x-1/2 rounded-full bg-primary px-3 py-1 text-xs font-medium text-primary-foreground shadow-md shadow-primary/30">
                  Recommended
                </span>
              )}
              <Card
                className={cn(
                  "h-full transition-all duration-300",
                  isFree
                    ? "border-primary/50 shadow-lg shadow-primary/15 ring-2 ring-primary/20"
                    : "border-border/60 opacity-80 shadow-sm"
                )}
              >
                <CardHeader>
                  <CardTitle>{plan.name}</CardTitle>
                  <p className="text-2xl font-semibold tracking-tight">{plan.price}</p>
                </CardHeader>
                <CardContent className="flex flex-col gap-4">
                  <p className="text-sm text-muted-foreground">{plan.description}</p>
                  <Button
                    variant={isFree ? "default" : "outline"}
                    disabled={!isFree}
                    className={isFree ? "shadow-md shadow-primary/25" : undefined}
                  >
                    {isFree ? "Get Started" : "Coming soon"}
                  </Button>
                </CardContent>
              </Card>
            </motion.div>
          );
        })}
      </motion.div>
    </section>
  );
}
