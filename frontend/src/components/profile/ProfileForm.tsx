"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { Profile } from "@/lib/types";
import {
  profileFormSchema,
  toFormValues,
  toProfileUpdatePayload,
  type ProfileFormValues,
} from "@/lib/validation/profile";

function Field({
  name,
  label,
  register,
  error,
  placeholder,
}: {
  name: keyof ProfileFormValues;
  label: string;
  register: ReturnType<typeof useForm<ProfileFormValues>>["register"];
  error?: string;
  placeholder?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={name}>{label}</Label>
      <Input id={name} placeholder={placeholder} {...register(name)} />
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}

export function ProfileForm({ profile }: { profile: Profile }) {
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProfileFormValues>({
    resolver: zodResolver(profileFormSchema),
    defaultValues: toFormValues(profile),
  });

  async function onSubmit(values: ProfileFormValues) {
    setStatus("saving");
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(toProfileUpdatePayload(values)),
    });
    setStatus(res.ok ? "saved" : "error");
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-10">
      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Personal</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field name="phone" label="Phone" register={register} error={errors.phone?.message} />
          <Field name="location" label="Location" register={register} error={errors.location?.message} />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Professional</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field name="current_role" label="Current role" register={register} error={errors.current_role?.message} />
          <Field
            name="years_experience"
            label="Years of experience"
            register={register}
            error={errors.years_experience?.message}
          />
          <Field
            name="target_roles"
            label="Target roles"
            placeholder="AI Engineer, ML Engineer"
            register={register}
            error={errors.target_roles?.message}
          />
          <Field
            name="industries"
            label="Industries"
            placeholder="Tech, Finance"
            register={register}
            error={errors.industries?.message}
          />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Skills</h2>
        <p className="text-sm text-muted-foreground">Comma-separated, grouped by category.</p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field name="skills_programming" label="Programming" register={register} error={errors.skills_programming?.message} />
          <Field name="skills_data" label="Data" register={register} error={errors.skills_data?.message} />
          <Field name="skills_cloud" label="Cloud" register={register} error={errors.skills_cloud?.message} />
          <Field name="skills_ai_ml" label="AI / ML" register={register} error={errors.skills_ai_ml?.message} />
          <Field name="skills_databases" label="Databases" register={register} error={errors.skills_databases?.message} />
          <Field name="skills_tools" label="Tools" register={register} error={errors.skills_tools?.message} />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Preferences</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field
            name="preferred_countries"
            label="Preferred countries"
            placeholder="UK, Ireland"
            register={register}
            error={errors.preferred_countries?.message}
          />
          <Field
            name="preferred_cities"
            label="Preferred cities"
            placeholder="London, Manchester"
            register={register}
            error={errors.preferred_cities?.message}
          />
          <Field
            name="remote_preference"
            label="Remote preference"
            placeholder="remote, hybrid, onsite, or any"
            register={register}
            error={errors.remote_preference?.message}
          />
          <Field
            name="job_types"
            label="Job types"
            placeholder="full_time, contract"
            register={register}
            error={errors.job_types?.message}
          />
          <Field name="salary_min" label="Salary min" register={register} error={errors.salary_min?.message} />
          <Field name="salary_max" label="Salary max" register={register} error={errors.salary_max?.message} />
          <Field
            name="salary_currency"
            label="Salary currency"
            placeholder="GBP"
            register={register}
            error={errors.salary_currency?.message}
          />
          <Field
            name="work_authorization"
            label="Work authorization"
            register={register}
            error={errors.work_authorization?.message}
          />
        </div>
      </section>

      <div className="flex items-center gap-3">
        <Button type="submit" disabled={status === "saving"}>
          {status === "saving" ? "Saving..." : "Save profile"}
        </Button>
        {status === "saved" && <p className="text-sm text-muted-foreground">Saved.</p>}
        {status === "error" && <p className="text-sm text-destructive">Couldn&apos;t save — try again.</p>}
      </div>
    </form>
  );
}
