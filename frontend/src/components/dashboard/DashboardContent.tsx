"use client";

import { motion } from "framer-motion";
import { FileText, Search, Sparkles, UserRound } from "lucide-react";
import Link from "next/link";

import { TargetCareerFitTile } from "@/components/profile/TargetCareerFitTile";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDate } from "@/lib/formatDate";
import type { Profile, Resume, User } from "@/lib/types";

const cardMotion = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0 },
};

export function DashboardContent({
  user,
  greeting,
  firstName,
  resume,
  profile,
}: {
  user: User | null;
  greeting: string;
  firstName: string;
  resume: Resume | null;
  profile: Profile | null;
}) {
  const completeness = user?.profile_completeness ?? 0;

  return (
    <>
      <motion.h1
        initial={{ opacity: 0, y: -6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="mb-8 text-2xl font-semibold"
      >
        {greeting}, {firstName}
      </motion.h1>

      <div className="mb-8 grid grid-cols-1 gap-6 sm:grid-cols-3">
        <motion.div {...cardMotion} transition={{ delay: 0, duration: 0.35 }}>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <CardTitle className="text-sm text-muted-foreground">Profile completeness</CardTitle>
              <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <UserRound className="size-4" />
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-3xl font-semibold">{completeness}%</p>
              <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-primary transition-[width] duration-500"
                  style={{ width: `${Math.min(100, Math.max(0, completeness))}%` }}
                />
              </div>
            </CardContent>
          </Card>
        </motion.div>

        <motion.div {...cardMotion} transition={{ delay: 0.08, duration: 0.35 }}>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <CardTitle className="text-sm text-muted-foreground">Resume status</CardTitle>
              <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <FileText className="size-4" />
              </div>
            </CardHeader>
            <CardContent>
              {resume ? (
                <>
                  <p className="truncate text-sm font-medium">{resume.original_filename}</p>
                  <p className="text-sm text-muted-foreground">
                    Updated {formatDate(resume.updated_at)}
                  </p>
                </>
              ) : (
                <p className="text-sm text-muted-foreground">No resume uploaded yet</p>
              )}
            </CardContent>
          </Card>
        </motion.div>

        <motion.div {...cardMotion} transition={{ delay: 0.16, duration: 0.35 }}>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <CardTitle className="text-sm text-muted-foreground">Job discovery</CardTitle>
              <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <Search className="size-4" />
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">0 jobs found so far</p>
            </CardContent>
          </Card>
        </motion.div>
      </div>

      <motion.div
        {...cardMotion}
        transition={{ delay: 0.22, duration: 0.35 }}
        className="mb-8 flex flex-col gap-4 rounded-xl border border-dashed border-primary/30 bg-primary/[0.03] p-6 sm:flex-row sm:items-center sm:justify-between"
      >
        <div>
          <p className="font-medium">Your career profile is ready to grow.</p>
          <p className="text-sm text-muted-foreground">
            Complete your career profile, then unlock resume tailoring and job matching.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button asChild>
            <Link href="/profile">Complete Career Profile</Link>
          </Button>
          <Button asChild variant="outline">
            <Link href="/resume">Upload Resume</Link>
          </Button>
          <Button variant="outline" disabled title="Coming soon">
            Find Matching Jobs
          </Button>
        </div>
      </motion.div>

      <motion.div {...cardMotion} transition={{ delay: 0.28, duration: 0.35 }}>
        <Card>
          <CardHeader className="flex flex-row items-center gap-2">
            <Sparkles className="size-4 text-primary" />
            <CardTitle className="text-sm text-muted-foreground">Recent activity</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">
              Nothing here yet — activity like resume uploads and job searches will show up here once those
              features ship.
            </p>
          </CardContent>
        </Card>
      </motion.div>

      {profile?.target_roles[0] && (
        <motion.div {...cardMotion} transition={{ delay: 0.34, duration: 0.35 }} className="mt-6">
          <TargetCareerFitTile
            targetRole={profile.target_roles[0]}
            score={profile.target_career_fit_score}
            computedAt={profile.target_career_fit_computed_at}
          />
        </motion.div>
      )}
    </>
  );
}
