# Brand Guidelines v1.0

> Last updated: 2026-09-12
> Status: Draft — extracted from the live design tokens in `frontend/src/app/globals.css`, not invented. Sections with no real counterpart in this app (logo, photography, AI image generation) are marked N/A rather than filled with template placeholders.

## Quick Reference

| Element | Value |
|---------|-------|
| Product name | AI Career Intelligence Platform |
| Primary Color | #5358ee (Indigo) |
| Secondary/Accent | Near-neutral cool grays (see below) |
| Primary Font | Geist Sans |
| Voice | Direct, plain-language, action-first |

---

## 1. Color Palette

Extracted from `globals.css`'s CSS custom properties (OKLCH source values, converted to hex below for reference — **the CSS variables are the source of truth; this table is documentation, not a second source to hand-edit**). Light and dark are both first-class — the app ships a real dark mode, not a light-only palette with a dark mode bolted on.

### Primary Colors

| Name | Hex (light) | Hex (dark) | Usage |
|------|------|------|-------|
| Primary Indigo | `#5358ee` | `#7989ff` | Buttons, active nav state, links, focus ring |

### Neutrals

| Name | Hex (light) | Hex (dark) | Usage |
|------|------|------|-------|
| Background | `#f9fafb` | `#090c11` | Page background |
| Card | `#ffffff` | dark card surface | Card/panel background |
| Foreground | `#131822` | `#e6e8eb` | Primary text |
| Muted-foreground | `#6c727b` | `#94999f` | Secondary/caption text, chart axis labels |
| Border | `#e0e3e7` | `#282b32` | Hairline borders (`border-border/60` is the standard opacity used throughout) |
| Secondary/Accent | near-white cool gray (light) / near-black cool gray (dark) | | Subtle backgrounds — badges, hover states, muted sections. Deliberately NOT a second brand color — this app has one brand hue (indigo), not a two-tone palette. |

### Semantic

| State | Hex (light) | Hex (dark) | Usage |
|-------|------|------|-------|
| Destructive | `#e7000b` | `#ff6467` | Delete/disable actions, error banners, destructive dialog confirm buttons |

No dedicated Success/Warning/Info tokens exist yet — the app currently expresses success via `text-emerald-600`/`bg-emerald-*` (Tailwind's default emerald scale, not a custom token) in a handful of places (e.g. `ProviderCard`'s "Connected" badge). If a Success/Warning/Info system is needed later, define it as new named tokens rather than continuing to reach for ad hoc Tailwind colors.

### Accessibility

Not independently audited as part of this document — run this repo's existing `web-design-guidelines` skill against the live app for a real contrast/accessibility pass rather than assuming the numbers above meet WCAG AA; OKLCH lightness values were tuned by eye during Phase 1, not validated against a contrast checker.

---

## 2. Typography

### Font Stack (real, from `globals.css`)

```css
--font-sans: var(--font-geist-sans), ui-sans-serif, system-ui, sans-serif;
--font-mono: var(--font-geist-mono);
--font-heading: var(--font-sans); /* headings use the same sans, no separate display face */

/* Literal names, for tooling that needs a quoted font name rather than a var() reference: */
--font-heading: 'Geist Sans';
--font-body: 'Geist Sans';
```

**Geist**, loaded via `next/font` (Vercel's font, not Google Fonts — no `<link>` tag needed, it's bundled). One family for everything, matching this session's `frontend-design` skill guidance: "you don't need a different typeface for display or headline text and body content."

### Type Scale

Not yet formally documented as a scale — the app uses Tailwind's default text-size utilities (`text-sm`, `text-2xl`, `text-xs`, etc.) directly rather than a named heading scale. Observed in practice: page `<h1>` = `text-2xl font-semibold`, section labels = `text-sm font-medium text-muted-foreground`, body/table text = `text-sm`, captions/metadata = `text-xs`. Formalizing a named scale (H1-H4) is future work, not retrofitted here to avoid documenting a scale the codebase doesn't actually enforce.

---

## 3. Logo Usage

**N/A.** No logo asset exists in this repo (`grep -r` for `logo` under `frontend/public` and `frontend/src` returns nothing). The app currently identifies itself by text only (`<title>AI Career Intelligence Platform</title>`, sidebar/header text). If a logo is commissioned later, this section gets filled in against the real files — not before.

---

## 4. Voice & Tone

Extracted from actual copy already shipped in the app (not invented) — `ProviderCard`, `AdminUsersTable`, empty-state and error-banner text across Phase 1-5:

### Brand Personality

| Trait | Evidence in the app |
|-------|--------|
| **Direct** | "Enable, disable, change roles, or delete accounts." — states what a page does, no marketing preamble |
| **Plain-language** | "Couldn't load overview metrics." / "No audit log entries match these filters." — errors and empty states explain what happened, not generic "Oops!" |
| **Action-first buttons** | "Save changes", "Disable", "Test" — button labels name the action, not "Submit"/"OK" |
| **Unadorned** | No tracked-out ALL-CAPS eyebrow labels, no middle-dot-joined meta strings, no decorative icons-as-labels — confirmed absent by design in this session's Spec 4 work |

### Tone by Context

| Context | Tone | Real example from this app |
|---------|------|---------|
| Page intros | Terse, states the page's job in one sentence | "Trends and breakdowns across the selected window." |
| Empty states | Plain statement + implicit next step | "No audit log entries match these filters." |
| Errors | States what failed, no apology | "Update failed" / "Network error — update may not have been saved" |
| Confirmations | Names the exact consequence, not vague | Self-disable confirm dialog explains the acting admin will lose their own session |

### Prohibited Terms

Not derived from real usage (nothing in this codebase currently uses these terms) — carried over from the template as a forward-looking guardrail since they're generic SaaS-copy tells this app's existing voice already avoids:

| Avoid | Reason |
|-------|--------|
| Seamless | Overused, vague |
| Leverage | Use "use" |
| Best-in-class | Unverifiable claim |
| Revolutionary | Overused |

---

## 5. Imagery Guidelines

**N/A.** This is an internal/admin-and-user data tool, not a marketing site — no photography or illustration system exists or is currently planned. Skip rather than invent a photography style for a product with no image content.

---

## 6. Design Components

Extracted from `globals.css` and the shadcn `Card`/`Button` components actually in use, not template defaults:

### Border Radius

```css
--radius: 0.75rem;              /* base */
--radius-sm:  calc(var(--radius) * 0.6);   /* 0.45rem */
--radius-md:  calc(var(--radius) * 0.8);   /* 0.6rem  */
--radius-lg:  var(--radius);               /* 0.75rem — Cards use rounded-xl, close to this */
--radius-xl:  calc(var(--radius) * 1.4);   /* 1.05rem */
--radius-2xl: calc(var(--radius) * 1.8);   /* 1.35rem */
```

Cards use `rounded-xl` with `ring-1 ring-foreground/10` (a hairline ring, not a drop shadow) — this app deliberately avoids the generic "SaaS-card kit" soft-grey-shadow look; every card boundary is a 1px ring or a `border-border/60` hairline, never `box-shadow`.

### Spacing

No custom spacing scale — Tailwind's default spacing scale (`gap-1` through `gap-8`, `p-4`/`p-6`, etc.) used directly, observed consistently across `AdminUsersTable`, `ProviderCard`, and the Spec 4 pages.

---

## AI Image Generation

**N/A.** No AI-generated imagery is used anywhere in this app.

---

## Changelog

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-09-12 | Initial guidelines, extracted from live `globals.css` tokens and real shipped copy rather than a generic template fill-in. |
