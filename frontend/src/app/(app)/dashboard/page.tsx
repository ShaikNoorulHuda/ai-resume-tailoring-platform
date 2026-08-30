import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export default async function DashboardPage() {
  const { body } = await serverGet<User>("/api/auth/me");
  const user = body.data;
  const firstName = user?.full_name.split(" ")[0] ?? "there";

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">
        {greeting()}, {firstName}
      </h1>

      <div className="mb-8 grid grid-cols-1 gap-6 sm:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-muted-foreground">Profile completeness</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-3xl font-semibold">{user?.profile_completeness ?? 0}%</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-muted-foreground">Resume status</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">No resume uploaded yet</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-muted-foreground">Job discovery</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">0 jobs found so far</p>
          </CardContent>
        </Card>
      </div>

      <div className="mb-8 flex flex-col gap-3 rounded-lg border border-dashed border-border/60 p-6 sm:flex-row sm:items-center sm:justify-between">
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
          <Button variant="outline" disabled title="Coming soon">
            Upload Resume
          </Button>
          <Button variant="outline" disabled title="Coming soon">
            Find Matching Jobs
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm text-muted-foreground">Recent activity</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Nothing here yet — activity like resume uploads and job searches will show up here once those
            features ship.
          </p>
        </CardContent>
      </Card>
    </main>
  );
}
