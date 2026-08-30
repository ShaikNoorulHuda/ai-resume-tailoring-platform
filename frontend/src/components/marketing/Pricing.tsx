import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const PLANS = [
  { name: "Free", price: "£0", description: "Career profile, resume tailoring, and job search essentials." },
  { name: "Pro", price: "Coming soon", description: "Higher search limits and advanced AI features." },
  { name: "Team", price: "Coming soon", description: "For career coaches and agencies managing multiple candidates." },
];

export function Pricing() {
  return (
    <section id="pricing" className="mx-auto max-w-6xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">Pricing</h2>
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-3">
        {PLANS.map((plan) => (
          <Card key={plan.name}>
            <CardHeader>
              <CardTitle>{plan.name}</CardTitle>
              <p className="text-2xl font-semibold">{plan.price}</p>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <p className="text-sm text-muted-foreground">{plan.description}</p>
              <Button variant={plan.name === "Free" ? "default" : "outline"} disabled={plan.name !== "Free"}>
                {plan.name === "Free" ? "Get Started" : "Coming soon"}
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}
