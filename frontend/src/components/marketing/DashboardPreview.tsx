import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function DashboardPreview() {
  return (
    <section className="mx-auto max-w-5xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">See it in action</h2>
      <Card className="overflow-hidden border-border/60 shadow-lg">
        <CardHeader className="border-b border-border/60 bg-muted/40">
          <CardTitle className="text-sm text-muted-foreground">Dashboard preview</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-4 p-6 sm:grid-cols-3">
          <div className="rounded-lg border border-border/60 p-4">
            <p className="text-xs text-muted-foreground">Profile completeness</p>
            <p className="text-2xl font-semibold">72%</p>
          </div>
          <div className="rounded-lg border border-border/60 p-4">
            <p className="text-xs text-muted-foreground">High-match jobs</p>
            <p className="text-2xl font-semibold">14</p>
          </div>
          <div className="rounded-lg border border-border/60 p-4">
            <p className="text-xs text-muted-foreground">Resumes tailored</p>
            <p className="text-2xl font-semibold">6</p>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
