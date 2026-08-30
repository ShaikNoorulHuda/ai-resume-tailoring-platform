import { describe, expect, it } from "vitest";

import { changePasswordSchema, loginSchema, registerSchema } from "./auth";

describe("registerSchema", () => {
  it("accepts valid input", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "jane@example.com",
      password: "supersecret123",
      confirm_password: "supersecret123",
    });
    expect(result.success).toBe(true);
  });

  it("rejects mismatched passwords", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "jane@example.com",
      password: "supersecret123",
      confirm_password: "different123",
    });
    expect(result.success).toBe(false);
  });

  it("rejects passwords under 8 characters", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "jane@example.com",
      password: "short",
      confirm_password: "short",
    });
    expect(result.success).toBe(false);
  });

  it("rejects an invalid email", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "not-an-email",
      password: "supersecret123",
      confirm_password: "supersecret123",
    });
    expect(result.success).toBe(false);
  });

  it("rejects a blank full name", () => {
    const result = registerSchema.safeParse({
      full_name: "   ",
      email: "jane@example.com",
      password: "supersecret123",
      confirm_password: "supersecret123",
    });
    expect(result.success).toBe(false);
  });
});

describe("loginSchema", () => {
  it("accepts valid input", () => {
    expect(loginSchema.safeParse({ email: "a@example.com", password: "x" }).success).toBe(true);
  });

  it("rejects an invalid email", () => {
    expect(loginSchema.safeParse({ email: "nope", password: "x" }).success).toBe(false);
  });

  it("rejects an empty password", () => {
    expect(loginSchema.safeParse({ email: "a@example.com", password: "" }).success).toBe(false);
  });
});

describe("changePasswordSchema", () => {
  it("accepts matching, sufficiently long passwords", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "oldpassword1",
      new_password: "newpassword1",
      confirm_new_password: "newpassword1",
    });
    expect(result.success).toBe(true);
  });

  it("rejects mismatched confirmation", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "oldpassword1",
      new_password: "newpassword1",
      confirm_new_password: "different1",
    });
    expect(result.success).toBe(false);
  });

  it("rejects a short new password", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "oldpassword1",
      new_password: "short",
      confirm_new_password: "short",
    });
    expect(result.success).toBe(false);
  });

  it("rejects a blank current password", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "",
      new_password: "newpassword1",
      confirm_new_password: "newpassword1",
    });
    expect(result.success).toBe(false);
  });
});
