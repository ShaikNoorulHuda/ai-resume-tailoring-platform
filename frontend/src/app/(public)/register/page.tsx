"use client";

import { motion } from "framer-motion";
import { Sparkles } from "lucide-react";
import Link from "next/link";

import { RegisterForm } from "@/components/auth/RegisterForm";

export default function RegisterPage() {
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#0b0c1a] px-4 py-12">
      {/* Animated aurora background */}
      <div className="absolute inset-0">
        <div className="aurora-blob absolute -left-24 top-1/4 h-96 w-96 rounded-full bg-indigo-600/40" />
        <div className="aurora-blob absolute right-0 top-0 h-[28rem] w-[28rem] rounded-full bg-violet-600/30 [animation-delay:-5s]" />
        <div className="aurora-blob absolute bottom-0 left-1/3 h-80 w-80 rounded-full bg-sky-500/25 [animation-delay:-9s]" />
        <div
          className="absolute inset-0 opacity-[0.15]"
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.06) 1px, transparent 1px)",
            backgroundSize: "48px 48px",
          }}
        />
      </div>

      <motion.div
        initial={{ opacity: 0, y: 24 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: "easeOut" }}
        className="relative z-10 w-full max-w-md"
      >
        <div className="mb-8 text-center">
          <motion.div
            initial={{ scale: 0.8, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ delay: 0.15, duration: 0.4 }}
            className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-500/30"
          >
            <Sparkles className="h-7 w-7 text-white" />
          </motion.div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            AI Career Intelligence Platform
          </h1>
          <p className="mt-1.5 text-sm text-slate-400">
            Create your account and let AI surface the roles that actually fit you.
          </p>
        </div>

        {/* Glass card */}
        <div className="rounded-2xl border border-white/10 bg-white/[0.06] p-7 shadow-2xl backdrop-blur-xl">
          <h2 className="mb-5 text-lg font-semibold text-white">Create your account</h2>
          <RegisterForm />
        </div>

        <p className="mt-6 text-center text-sm text-slate-400">
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-white underline underline-offset-4 hover:text-indigo-300">
            Sign in
          </Link>
        </p>
      </motion.div>
    </div>
  );
}
