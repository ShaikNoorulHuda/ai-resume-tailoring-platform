"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import { Button } from "@/components/ui/button";

const container = {
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: { staggerChildren: 0.12, delayChildren: 0.05 },
  },
};

const item = {
  hidden: { opacity: 0, y: 16 },
  show: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.45, ease: "easeOut" as const },
  },
};

export function Hero() {
  return (
    <section className="relative overflow-hidden">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 -z-10 flex justify-center"
      >
        <div className="mt-[-8rem] h-[32rem] w-[32rem] rounded-full bg-primary/25 blur-[110px] sm:h-[40rem] sm:w-[40rem]" />
      </div>
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(circle_at_top,transparent_0%,var(--background)_75%)]"
      />

      <motion.div
        variants={container}
        initial="hidden"
        animate="show"
        className="mx-auto flex max-w-5xl flex-col items-center gap-7 px-6 py-28 text-center sm:py-36"
      >
        <motion.span
          variants={item}
          className="rounded-full border border-border bg-card/60 px-3 py-1 text-xs font-medium text-muted-foreground shadow-sm backdrop-blur"
        >
          AI Career Intelligence
        </motion.span>
        <motion.h1
          variants={item}
          className="text-5xl leading-[1.05] font-semibold tracking-tight sm:text-6xl lg:text-7xl"
        >
          <span className="bg-gradient-to-br from-foreground via-foreground to-primary bg-clip-text text-transparent">
            Your AI-Powered Career Intelligence Platform
          </span>
        </motion.h1>
        <motion.p
          variants={item}
          className="max-w-2xl text-lg text-muted-foreground sm:text-xl"
        >
          Tailor your resume to any job description in seconds, and let AI
          surface the roles that actually fit your career profile — never
          fabricated, always traceable back to your real experience.
        </motion.p>
        <motion.div
          variants={item}
          className="flex flex-wrap items-center justify-center gap-3 pt-2"
        >
          <Button asChild size="lg" className="shadow-lg shadow-primary/25">
            <Link href="/register">Get Started</Link>
          </Button>
          <Button asChild size="lg" variant="outline">
            <Link href="#features">Explore Features</Link>
          </Button>
        </motion.div>
      </motion.div>
    </section>
  );
}
