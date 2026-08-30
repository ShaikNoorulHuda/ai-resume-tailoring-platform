import { ChangePasswordForm } from "@/components/settings/ChangePasswordForm";
import { DeleteAccountSection } from "@/components/settings/DeleteAccountSection";

export default function SettingsPage() {
  return (
    <main className="mx-auto max-w-2xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Settings</h1>

      <section className="mb-12 flex flex-col gap-4">
        <h2 className="text-lg font-medium">Password</h2>
        <ChangePasswordForm />
      </section>

      <section className="flex flex-col gap-4 rounded-lg border border-destructive/30 p-6">
        <h2 className="text-lg font-medium text-destructive">Delete account</h2>
        <p className="text-sm text-muted-foreground">
          This deactivates your account and signs you out. Your data is retained per our privacy settings, not
          immediately erased.
        </p>
        <DeleteAccountSection />
      </section>
    </main>
  );
}
