"use client";

import { motion } from "framer-motion";

const STEPS = [
  { step: "1", title: "Upload Resume", description: "Upload your master resume — PDF, DOCX, or TXT." },
  { step: "2", title: "Build Career Profile", description: "We extract a structured profile you can review and edit." },
  { step: "3", title: "Discover Matching Jobs", description: "See jobs ranked by how well they match your profile." },
  { step: "4", title: "Tailor Resume", description: "Generate a version of your resume targeted to one job description." },
  { step: "5", title: "Apply", description: "Download the ATS-ready PDF and apply on the source site." },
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

export function HowItWorks() {
  return (
    <section className="mx-auto max-w-6xl px-6 py-24 sm:py-28">
      <h2 className="mb-14 text-center text-3xl font-semibold tracking-tight sm:text-4xl">
        How it works
      </h2>
      <motion.div
        variants={container}
        initial="hidden"
        whileInView="show"
        viewport={{ once: true, amount: 0.2 }}
        className="relative grid grid-cols-1 gap-10 sm:grid-cols-5 sm:gap-6"
      >
        <div
          aria-hidden
          className="absolute top-5 right-[10%] left-[10%] hidden h-px bg-gradient-to-r from-primary/0 via-primary/40 to-primary/0 sm:block"
        />
        {STEPS.map((step) => (
          <motion.div
            key={step.step}
            variants={item}
            className="relative flex flex-col items-center text-center"
          >
            <div className="relative mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-gradient-to-br from-primary to-primary/70 text-sm font-semibold text-primary-foreground shadow-md shadow-primary/30 ring-4 ring-background">
              {step.step}
            </div>
            <h3 className="mb-1 font-medium">{step.title}</h3>
            <p className="text-sm text-muted-foreground">{step.description}</p>
          </motion.div>
        ))}
      </motion.div>
    </section>
  );
}
