# Master Prompt

Original product specification for the AI Career Intelligence Platform, provided 2026-09-01. This is the authoritative source for the 6-phase decomposition that every spec/plan doc in `docs/superpowers/` cites by number (they never reproduce this text) — see section 65, "Implementation Order", below.

## The 6 phases (section 65, "Implementation Order")

1. **Foundation** — project setup, design system, auth, database, user roles, dashboard, user profile. DONE, merged, UI restyled to match sibling project TalentOS AI.
2. **Resume Engine** — resume upload/parsing/structured-profile-extraction/editor, JD upload/extraction, resume-JD matching, ATS analysis, AI resume generation, PDF generation, resume versioning. IN PROGRESS — split into 4 specs (see [[career_intel_phase2_progress]]): Spec 1 (upload/parsing) done; Spec 2 (JD input + LLMProvider abstraction) done, in final whole-branch review as of this note; Spec 3 (resume-JD matching + ATS scoring) not started; Spec 4 (AI tailoring + PDF + versioning) not started.
3. **Job Engine** — job provider abstraction, first job provider integration, job normalization, search, filters, deduplication, job matching, job cards, job details, save jobs. NOT STARTED.
4. **Export** — Excel export, full JD export, search criteria sheet, summary sheet. NOT STARTED.
5. **Admin** — admin dashboard, user management, provider management, AI configuration, usage analytics, audit logs. NOT STARTED.
6. **Hardening** — security, rate limiting, validation, error handling, logging, tests, performance optimization. NOT STARTED (deferred full E2E automation per Phase 1's design doc lands here).

## Full text

# MASTER PROMPT — AI CAREER INTELLIGENCE & RESUME PLATFORM

## ROLE

You are a **senior SaaS product architect, UI/UX designer, full-stack engineer, AI engineer, database architect, security engineer, and DevOps engineer**.

I want you to design and build a production-quality, multi-user SaaS web application called:

# **AI Career Intelligence Platform**

The platform should allow users to:

1. Create an account and securely log in.
2. Upload their master/base resume.
3. Upload or paste a Job Description.
4. Automatically analyse the Job Description using an LLM.
5. Analyse the user's resume.
6. Generate a highly tailored, ATS-friendly resume specifically for that Job Description.
7. Preserve the user's factual career information and never fabricate experience.
8. Generate the final resume as a professionally formatted PDF.
9. Build a user career profile from their resume.
10. Search for relevant jobs based on their profile.
11. Allow users to configure job-search filters.
12. Search multiple job sources/APIs.
13. Deduplicate and rank jobs.
14. Show matching jobs in an interactive dashboard.
15. Allow users to export matching jobs to Excel.
16. Include the exact/available Job Description and job metadata in the export.
17. Provide an admin dashboard for managing the platform.

The system must be designed so that additional AI career features can be added later without rewriting the entire application.

---

# 1. PRODUCT VISION

Build a premium AI-powered career platform rather than a basic resume generator.

The core user journey should be:

**SIGN UP → BUILD PROFILE → UPLOAD RESUME → ANALYSE PROFILE → FIND JOBS → SELECT JOB → TAILOR RESUME → DOWNLOAD PDF → APPLY**

The application should feel like a modern commercial SaaS product.

The UI should be:

* Beautiful
* Modern
* Premium
* Minimal
* Highly interactive
* Responsive
* Fast
* Accessible
* Mobile friendly
* Desktop optimized
* Consistent
* Professional enough to be used as a real commercial product

Do NOT create a generic template-looking dashboard.

---

# 2. IMPORTANT DEVELOPMENT PRINCIPLE

Build this as a **real scalable application**, not a prototype with fake functionality.

Do not hard-code data.

Do not create fake job listings pretending they are real.

Do not fabricate user experience.

Do not fabricate resume information.

Clearly separate:

* Frontend
* Backend
* Database
* Authentication
* AI/LLM layer
* Job provider integrations
* File processing
* PDF generation
* Excel generation
* Admin functionality
* Configuration/secrets

All external services must be configurable through environment variables.

---

# 3. RECOMMENDED ARCHITECTURE

Use a modern production-ready architecture.

Preferred stack:

### Frontend

* Next.js
* React
* TypeScript
* Tailwind CSS
* shadcn/ui
* Framer Motion
* Lucide icons

### Backend

Use either:

* Next.js API routes/server actions

or a separate:

* FastAPI Python backend

Choose the architecture that provides the best maintainability.

Python can be used heavily for:

* Resume parsing
* PDF processing
* NLP
* Job processing
* AI orchestration
* Excel generation

### Database

Prefer:

* PostgreSQL

Use a proper ORM such as:

* Prisma
  or
* SQLAlchemy

### Authentication

Implement secure authentication with:

* Email/password
* Secure password hashing
* Session management
* Role-based access control

Roles:

* USER
* ADMIN

Design the authentication layer so OAuth providers can be added later.

---

# 4. UI/UX DESIGN

The design is extremely important.

Create a premium SaaS interface inspired by the best modern productivity and AI applications.

Use:

* Clean typography
* Large whitespace
* Subtle gradients
* Glass effects only where appropriate
* Smooth transitions
* Elegant cards
* Animated progress indicators
* Interactive charts
* Skeleton loaders
* Toast notifications
* Empty states
* Error states
* Confirmation dialogs
* Responsive tables
* Drag-and-drop file upload
* Command/search functionality where useful

Avoid:

* Excessive gradients
* Excessive animations
* Clutter
* Giant unnecessary illustrations
* Generic Bootstrap-style layouts
* Poor spacing
* Inconsistent typography

The application should look credible enough for a startup launch.

---

# 5. LANDING PAGE

Create a beautiful public landing page.

Sections:

### Hero

Headline:

**Your AI-Powered Career Intelligence Platform**

Subheading explaining that users can tailor resumes to specific jobs and discover relevant opportunities automatically.

Primary CTA:

**Get Started**

Secondary CTA:

**Explore Features**

### Feature sections

Show:

* AI Resume Tailoring
* ATS Optimization
* Intelligent Job Matching
* Multi-source Job Search
* Salary & Location Filters
* Job Match Scoring
* Excel Job Export
* Career Profile Intelligence

### How it works

Show a 4–5 step visual process:

1. Upload Resume
2. Build Career Profile
3. Discover Matching Jobs
4. Tailor Resume
5. Apply

### Dashboard preview

Create a visual mock dashboard section.

### Pricing

Build the UI so subscription plans can be added later.

Do not implement payment functionality unless necessary.

### Footer

Include:

* About
* Contact
* Privacy
* Terms
* Careers
* Help

---

# 6. AUTHENTICATION

Implement:

### Registration

Fields:

* Full Name
* Email
* Password
* Confirm Password

### Login

* Email
* Password
* Remember session

### Password reset

Implement the architecture for password reset.

### User roles

USER

ADMIN

Protect all admin routes using server-side authorization.

Never rely only on frontend route protection.

---

# 7. USER DASHBOARD

After login, users should land on:

# Dashboard

Show:

### Welcome section

Example:

"Good afternoon, Noorul"

But dynamically use the user's name.

### Career profile summary

Display:

* Target roles
* Years of experience
* Primary skills
* Locations
* Preferred industries
* Education
* Work authorization if user chooses to provide it

### Resume status

Show:

* Resume uploaded
* Last updated
* Resume version
* Profile completeness %

### Job discovery summary

Show:

* Jobs found
* High-match jobs
* Applications tracked
* Saved jobs

### Recent activity

Examples:

* Resume tailored
* Job search completed
* Resume uploaded
* Job saved

---

# 8. RESUME MANAGEMENT

Create:

# My Resume

Allow users to:

* Upload PDF
* Upload DOCX
* Upload TXT
* Replace resume
* Download original
* View extracted information
* Edit extracted information
* Delete resume

The system should extract structured information from the resume.

Create a structured profile such as:

```json
{
  "personal_information": {},
  "summary": "",
  "education": [],
  "experience": [],
  "projects": [],
  "skills": {
    "programming": [],
    "data": [],
    "cloud": [],
    "ai_ml": [],
    "databases": [],
    "tools": []
  },
  "certifications": [],
  "languages": [],
  "achievements": []
}
```

The extracted profile must be editable by the user.

IMPORTANT:

The AI must distinguish between:

* Explicit information
* Inferred information
* Missing information

Never silently invent information.

---

# 9. JOB DESCRIPTION INPUT

Create:

# Tailor Resume

Allow the user to:

### Option A

Upload Job Description:

* PDF
* DOCX
* TXT

### Option B

Paste Job Description.

### Option C

Provide a Job URL if supported by the integration.

The system should extract:

* Job title
* Company
* Location
* Salary
* Employment type
* Required skills
* Preferred skills
* Responsibilities
* Qualifications
* Education requirements
* Experience requirements
* Technologies
* Certifications
* Keywords
* Soft skills
* ATS keywords

---

# 10. AI JOB DESCRIPTION ANALYSIS

Send the extracted JD to the configured LLM.

Create a structured JD analysis.

Example:

```json
{
  "job_title": "",
  "company": "",
  "location": "",
  "employment_type": "",
  "salary": {
    "min": null,
    "max": null,
    "currency": ""
  },
  "required_skills": [],
  "preferred_skills": [],
  "responsibilities": [],
  "qualifications": [],
  "experience_requirements": [],
  "technologies": [],
  "certifications": [],
  "keywords": [],
  "soft_skills": []
}
```

The LLM provider must be configurable.

Design an abstraction such as:

```text
LLMProvider
    ├── ClaudeProvider
    ├── OpenAIProvider
    ├── GeminiProvider
    └── FutureProvider
```

Do not hard-code Claude directly into the business logic.

---

# 11. RESUME-JD MATCHING ENGINE

Compare:

USER RESUME

against

JOB DESCRIPTION

Calculate:

### Overall Match Score

0–100

Break the score into:

* Skills Match
* Experience Match
* Education Match
* Technology Match
* Keyword Match
* Responsibilities Match
* ATS Compatibility

Example:

```text
Overall Match: 87%

Skills:             92%
Experience:         84%
Education:          100%
Technology:         90%
Keywords:           81%
Responsibilities:   85%
ATS Compatibility:  91%
```

Show missing requirements.

Example:

### Missing / Weak Areas

* Kubernetes
* Azure Data Factory
* Financial modelling

Clearly distinguish between:

* Missing
* Weakly evidenced
* Strongly matched

---

# 12. AI RESUME TAILORING ENGINE

This is the core feature.

Generate a new resume specifically targeted to the supplied Job Description.

Rules:

### NEVER FABRICATE

Do not create:

* Fake companies
* Fake job titles
* Fake projects
* Fake certifications
* Fake achievements
* Fake technologies
* Fake employment dates
* Fake education

The AI may:

* Rewrite existing bullet points
* Improve wording
* Reorder content
* Emphasize relevant experience
* Improve measurable impact when supported by the source resume
* Incorporate keywords that are genuinely supported by the user's experience
* Improve professional summary
* Improve skills ordering
* Improve project descriptions
* Remove irrelevant information
* Optimize ATS readability

If a JD requests a skill the user genuinely does not have, do NOT claim they have it.

---

# 13. ATS OPTIMIZATION

The generated resume should optimize for:

* ATS parsing
* Keyword relevance
* Job-title alignment
* Skill relevance
* Clear section headings
* Standard formatting
* Readability
* Appropriate keyword density
* Achievement-oriented bullet points
* Relevant terminology

Avoid:

* Tables when they hurt ATS parsing
* Text embedded inside images
* Complex graphics
* Unnecessary icons
* Multiple columns unless proven safe
* Decorative elements that interfere with parsing

Provide an:

# ATS Score

Example:

**ATS Score: 94/100**

Also explain:

* Matched keywords
* Missing keywords
* Improvements made
* Potential risks

---

# 14. RESUME PREVIEW

Before generating PDF, show:

### LEFT

Resume preview.

### RIGHT

AI optimization panel.

Show:

* ATS score
* Match score
* Keywords added
* Sections improved
* Missing requirements
* Recommendations

Allow:

* Regenerate
* Edit
* Compare with original
* Download PDF

---

# 15. RESUME VERSIONING

Every generated resume should be stored as a version.

Example:

```text
Resume v1
Resume v2
Resume v3
```

Each version should contain:

* Target job
* Company
* JD
* Generated resume
* ATS score
* Match score
* Timestamp

Users should be able to:

* View
* Download
* Delete
* Duplicate
* Compare versions

---

# 16. PDF GENERATION

Generate a professional PDF.

The PDF must:

* Be ATS-friendly
* Have clean typography
* Have consistent spacing
* Be printable
* Have selectable text
* Avoid rasterized text
* Use proper page breaks
* Prevent orphaned headings
* Prevent broken bullets

The resume should look like a professionally designed modern CV.

Create a reusable resume template engine so multiple templates can be added later.

Example:

```text
Template 1 — Classic ATS
Template 2 — Modern Professional
Template 3 — Technical
```

Architecture should support additional templates later.

---

# 17. JOB DISCOVERY ENGINE

Create:

# Find Jobs

This is the second major engine.

The user should be able to use:

### Search from profile

Automatically use their uploaded resume/profile.

OR

### Manual search

Allow:

* Job title
* Skills
* Keywords

---

# 18. JOB SEARCH FILTERS

Create comprehensive filters.

### Location

* Country
* City
* Region
* Remote
* Hybrid
* On-site

Allow multiple locations.

### Salary

* Minimum salary
* Maximum salary
* Currency

### Job type

* Full-time
* Part-time
* Contract
* Temporary
* Internship
* Graduate

### Experience

* Entry
* Junior
* Mid
* Senior
* Lead
* Principal

### Date posted

* Last 24 hours
* Last 3 days
* Last 7 days
* Last 14 days
* Last 30 days

### Company

Allow company filtering.

### Industry

Allow industry filtering.

### Skills

Allow multiple skills.

### Work authorization

Optional user-controlled filter.

### Remote preferences

* Remote only
* Hybrid
* On-site
* Any

### Additional filters

Design architecture so more filters can be added later.

---

# 19. JOB PROVIDER INTEGRATION ARCHITECTURE

Do NOT tightly couple the application to one job website.

Create:

```text
JobProvider
    ├── IndeedProvider
    ├── GlassdoorProvider
    ├── LinkedInProvider
    ├── AdzunaProvider
    ├── CompanyCareerProvider
    └── FutureProvider
```

Each provider should return a common structure:

```json
{
  "external_id": "",
  "source": "",
  "title": "",
  "company": "",
  "location": "",
  "salary_min": null,
  "salary_max": null,
  "currency": "",
  "employment_type": "",
  "description": "",
  "requirements": [],
  "skills": [],
  "url": "",
  "posted_at": "",
  "remote_type": ""
}
```

IMPORTANT:

Only integrate job sources through APIs, licensed feeds, or other methods permitted by their terms.

Do not build functionality intended to bypass CAPTCHA, authentication, anti-bot systems, paywalls, or access restrictions.

Make every provider independently configurable.

---

# 20. JOB NORMALIZATION

Different job providers will return different data.

Normalize all incoming jobs into the common schema.

Normalize:

* Job title
* Company
* Location
* Salary
* Currency
* Skills
* Description
* Employment type
* Remote type
* Posting date
* URL
* Source

---

# 21. JOB DEDUPLICATION

The same job may appear on multiple platforms.

Implement deduplication.

Use combinations of:

* Company
* Normalized job title
* Location
* External ID
* Canonical URL
* Description similarity

Show:

**Available on 3 sources**

rather than displaying three identical jobs.

---

# 22. AI JOB MATCHING

For every job, calculate a personalized match score.

Example:

# 91% Match

Break down:

```text
Skills              94%
Experience          88%
Education           100%
Location            100%
Salary              90%
Technology          95%
Responsibilities    89%
```

Also show:

### Why this job matches

Short AI-generated explanation.

### Missing skills

Clearly identify missing requirements.

### Strengths

Show why the candidate is competitive.

---

# 23. JOB RESULTS DASHBOARD

Create an elegant job discovery interface.

Left sidebar:

Filters.

Main area:

Job cards/table.

Each job should show:

* Job title
* Company
* Location
* Salary
* Remote type
* Posted date
* Source
* Match %
* Key matching skills

Actions:

* View Job
* Save
* Tailor Resume
* Open Original
* Hide

---

# 24. JOB DETAIL PAGE

When a user opens a job:

Display:

### Job Overview

* Title
* Company
* Location
* Salary
* Employment type
* Remote type
* Posted date

### Match Analysis

Show personalized score.

### Skills

Matched vs missing.

### AI Explanation

"Why this job is relevant to you."

### Job Description

Display the available source JD.

### Actions

* Tailor Resume
* Save Job
* Apply
* Export
* Hide

"Apply" should take the user to the legitimate source/application URL rather than pretending the platform itself submitted an application.

---

# 25. EXCEL EXPORT

This is an important feature.

Allow users to:

**Export Matching Jobs to Excel**

Generate `.xlsx`.

Columns should include:

* Job Title
* Company
* Location
* Country
* Salary Min
* Salary Max
* Currency
* Employment Type
* Remote Type
* Experience Level
* Posted Date
* Source
* Job URL
* Match Score
* Skills Match
* Experience Match
* Education Match
* Technology Match
* Missing Skills
* Matching Skills
* AI Recommendation
* Full Job Description
* Job Requirements
* Search Date

Make the Excel file professionally formatted.

Use:

* Frozen headers
* Filters
* Auto-width
* Wrapped text
* Proper date formatting
* Separate worksheets if useful

Possible sheets:

```text
Matched Jobs
Job Descriptions
Search Criteria
Summary
```

---

# 26. SAVED JOBS

Create:

# Saved Jobs

Users can:

* Save
* Remove
* Sort
* Filter
* Add notes
* Track status

Statuses:

* Saved
* Interested
* Applied
* Interview
* Rejected
* Offer

This should prepare the architecture for a future application tracking system.

---

# 27. SEARCH HISTORY

Store previous searches.

Example:

```text
Data Scientist — UK — £40k–£70k
AI Engineer — Scotland — Remote
Data Engineer — Netherlands — €50k–€80k
```

Allow:

* Re-run
* Edit
* Delete
* Schedule later

---

# 28. USER PROFILE

Create:

# Career Profile

Sections:

### Personal

* Name
* Email
* Phone
* Location

### Professional

* Current role
* Target roles
* Experience
* Industries

### Skills

* Technical
* AI/ML
* Data
* Cloud
* Programming
* Databases
* Tools

### Preferences

* Preferred countries
* Preferred cities
* Remote preference
* Salary range
* Job types
* Industries

### Resume

Uploaded master resume.

---

# 29. ADMIN DASHBOARD

Create a completely separate:

# Admin Portal

Only ADMIN users can access it.

Dashboard metrics:

* Total users
* Active users
* New users
* Resume uploads
* Resumes generated
* Jobs searched
* Jobs returned
* Jobs exported
* LLM usage
* API usage
* Errors
* Provider health

---

# 30. ADMIN USER MANAGEMENT

Admin can:

* View users
* Search users
* Filter users
* Disable account
* Enable account
* Delete account
* View usage
* View registration date
* View last login

Do not expose sensitive user information unnecessarily.

---

# 31. JOB PROVIDER MANAGEMENT

Admin should see:

```text
Indeed       Connected
Glassdoor    Connected
LinkedIn     Not configured
Adzuna       Connected
```

Allow admin to:

* Enable provider
* Disable provider
* Test provider
* View errors
* View request counts
* View last successful sync

Never display secret API keys in plain text.

---

# 32. LLM MANAGEMENT

Create an admin configuration page.

Allow the architecture to support:

* Claude
* OpenAI
* Gemini
* Other providers

Settings:

* Provider
* Model
* Temperature where applicable
* Maximum tokens
* Retry count
* Timeout

API keys must come from secure environment configuration or a secure secrets mechanism.

Do not expose API keys to frontend clients.

---

# 33. USAGE TRACKING

Track:

* AI requests
* Tokens where available
* Resume generations
* Job searches
* Job exports
* API calls

This will allow future subscription/billing implementation.

---

# 34. DATABASE DESIGN

Design a proper relational schema.

At minimum consider:

```text
users
roles
user_profiles
resumes
resume_versions
job_descriptions
job_searches
jobs
job_sources
job_matches
saved_jobs
applications
llm_requests
usage_records
admin_actions
system_settings
```

Create proper:

* Primary keys
* Foreign keys
* Indexes
* Unique constraints
* Timestamps
* Soft deletion where appropriate

Optimize indexes for:

* User searches
* Job matching
* Company
* Location
* Skills
* Posted date

---

# 35. FILE STORAGE

Uploaded resumes and generated files should NOT simply be stored in the public frontend directory.

Design a storage abstraction supporting:

* Local development
* S3-compatible storage
* Cloud storage

Example:

```text
StorageProvider
    ├── LocalStorage
    └── S3Storage
```

Files must not become publicly accessible by default.

---

# 36. SECURITY

Treat this as a real multi-user SaaS.

Implement:

* Password hashing
* Secure sessions
* RBAC
* Input validation
* File validation
* File size limits
* MIME validation
* SQL injection protection
* XSS protection
* CSRF protection where applicable
* Rate limiting
* Secure headers
* API authentication
* Authorization checks
* Audit logging
* Secure secrets management

Users must NEVER be able to access another user's:

* Resume
* Profile
* Jobs
* Search history
* Generated PDFs
* Usage data

Verify ownership server-side for every protected resource.

---

# 37. PRIVACY

Resumes contain sensitive personal information.

Design privacy-conscious architecture.

Provide:

* Delete resume
* Delete generated resumes
* Delete account
* Data retention configuration
* Privacy settings

Do not use user resumes to train models unless the user has explicitly consented and the system actually supports such a policy.

---

# 38. AI ORCHESTRATION

Create a clean AI service layer.

For example:

```text
AIService
│
├── ResumeParser
├── JDParser
├── ProfileExtractor
├── ResumeMatcher
├── ResumeOptimizer
├── ATSAnalyzer
├── JobMatcher
└── CareerAdvisor
```

Each component should have:

* Input schema
* Output schema
* Validation
* Error handling
* Logging

Use structured JSON outputs from LLMs whenever possible.

Validate LLM responses against schemas before storing them.

---

# 39. ASYNCHRONOUS PROCESSING

Some operations may take time.

Examples:

* Large resume parsing
* Job searches
* Searching multiple providers
* LLM analysis
* Resume generation
* PDF generation
* Excel generation

Do not freeze the UI.

Use background jobs/queues where appropriate.

Display:

```text
Analysing resume...
Extracting skills...
Analysing Job Description...
Calculating match...
Generating optimized resume...
Creating PDF...
```

Use real progress states rather than fake progress.

---

# 40. ERROR HANDLING

Every external dependency can fail.

Handle:

* LLM timeout
* API timeout
* Job provider unavailable
* Invalid resume
* Corrupted PDF
* Invalid Job Description
* Rate limits
* Empty job results
* PDF generation failure
* Excel generation failure

Show user-friendly errors.

Never expose stack traces or secrets to users.

---

# 41. EMPTY STATES

Design beautiful empty states.

Examples:

No resume:

"Upload your resume to unlock personalized job matching."

No jobs:

"No jobs matched your current filters. Try expanding your location or salary range."

No saved jobs:

"Save jobs here so you can come back to them later."

---

# 42. RESPONSIVE DESIGN

Desktop:

Full dashboard experience.

Tablet:

Responsive layout.

Mobile:

* Collapsible sidebar
* Mobile-friendly job cards
* Bottom navigation where useful
* Responsive resume preview
* Filter drawer

---

# 43. ACCESSIBILITY

Follow modern accessibility practices.

Include:

* Keyboard navigation
* Proper labels
* Focus states
* Semantic HTML
* Screen-reader-friendly controls
* Sufficient contrast
* Accessible modals
* Accessible forms

---

# 44. PERFORMANCE

Optimize:

* Lazy loading
* Code splitting
* Server-side rendering where appropriate
* Caching
* Database indexes
* Pagination
* Streaming AI responses where appropriate
* Background jobs
* Efficient API calls

Never load thousands of jobs into the browser at once.

Use pagination/infinite scrolling.

---

# 45. OBSERVABILITY

Create logging architecture for:

* Application errors
* API errors
* AI failures
* Provider failures
* User actions
* Performance issues

Prepare architecture for:

* Sentry
* OpenTelemetry
* Cloud logging

---

# 46. API DESIGN

Create clean APIs.

Examples:

```text
POST /api/auth/register
POST /api/auth/login

POST /api/resumes/upload
GET  /api/resumes
GET  /api/resumes/:id

POST /api/job-descriptions/analyze

POST /api/resumes/tailor

POST /api/jobs/search
GET  /api/jobs
GET  /api/jobs/:id

POST /api/jobs/:id/save
DELETE /api/jobs/:id/save

POST /api/jobs/export

GET /api/profile
PUT /api/profile

GET /api/admin/users
GET /api/admin/analytics
GET /api/admin/providers
```

Use consistent response formats.

---

# 47. SEARCH ENGINE

Implement efficient job search.

Support:

* Keyword search
* Semantic matching
* Structured filtering
* Sorting

Potential future architecture:

```text
PostgreSQL
+
Vector Database
```

Prepare the application for embeddings and semantic job matching later.

Do not make a vector database mandatory unless it provides clear value in the initial implementation.

---

# 48. JOB MATCHING ALGORITHM

Do not rely entirely on an LLM to rank jobs.

Create a hybrid matching architecture.

Example:

```text
Structured Matching
        +
Keyword Matching
        +
Semantic Similarity
        +
LLM Reasoning
        =
Final Match Score
```

Example weighting:

```text
Skills              25%
Experience          20%
Responsibilities    15%
Technology          15%
Location            10%
Salary               5%
Education            5%
Job preferences      5%
```

Make weights configurable.

The system should explain how the score was calculated.

---

# 49. ANTI-HALLUCINATION RULES

This is extremely important.

The AI must never:

* Invent experience
* Invent employers
* Invent dates
* Invent education
* Invent certifications
* Invent projects
* Invent achievements

For resume generation, every factual statement should be traceable to the user's source resume/profile.

Where a claim cannot be verified:

Do not include it.

---

# 50. RESUME QUALITY CHECK

Before allowing download, perform automated validation.

Check:

* Contact information
* Formatting
* ATS compatibility
* Keyword coverage
* Duplicate content
* Grammar
* Broken bullets
* Unsupported claims
* Missing sections
* Page layout
* PDF generation

If problems are found, automatically repair where safe.

---

# 51. ADMIN ANALYTICS

Create charts for:

* Users over time
* Resume generations
* Job searches
* Jobs discovered
* Most searched roles
* Most searched locations
* Most popular job sources
* AI usage
* Error rates

Use interactive charts.

---

# 52. FUTURE-READY ARCHITECTURE

Do not implement all of these now unless necessary.

However, design the architecture so future modules can be added:

### Career Copilot

AI assistant for career questions.

### Interview Preparation

JD-specific interview questions.

### Cover Letter Generator

Generate cover letters from resume + JD.

### LinkedIn Optimizer

Optimize LinkedIn profile.

### Application Tracker

Track applications.

### Email Assistant

Generate recruiter messages.

### Salary Intelligence

Compare salary against market data.

### Skill Gap Analysis

Identify skills required for target careers.

### Learning Recommendations

Recommend courses/projects to close skill gaps.

### Automated Job Alerts

Notify users when matching jobs appear.

### Resume A/B Testing

Compare multiple resume versions.

### Career Roadmap

Create a personalized roadmap.

The initial architecture must allow these to become separate modules.

---

# 53. NOTIFICATION SYSTEM

Design notification infrastructure for:

* New matching jobs
* Resume generation complete
* Export ready
* Job alerts
* System notifications

Future support:

* Email
* Push
* In-app notifications

---

# 54. CRON / SCHEDULED JOB SEARCH

Prepare architecture for users to create:

### Automated Job Alerts

Example:

```text
Role:
AI Engineer

Locations:
UK

Salary:
£45,000–£80,000

Remote:
Remote + Hybrid

Frequency:
Daily
```

The system can later automatically search and notify the user.

Do not require this feature for the first working version unless architecture makes it straightforward.

---

# 55. ADMIN SYSTEM CONFIGURATION

Admin should be able to configure:

* Feature flags
* Provider enable/disable
* AI provider
* Search limits
* Maximum file size
* Supported file types
* System announcements

Use feature flags rather than hard-coded conditions.

---

# 56. TESTING

Create:

### Unit tests

For:

* JD parsing
* Resume parsing
* Match calculation
* Job normalization
* Deduplication
* Excel generation
* PDF generation

### Integration tests

For:

* Authentication
* Resume upload
* AI generation
* Job search
* Export

### End-to-end tests

Cover:

```text
Register
→ Upload Resume
→ Search Jobs
→ Open Job
→ Tailor Resume
→ Download PDF
→ Export Jobs
```

---

# 57. SEED DATA

For development only, create clearly labelled sample/demo data.

Never present fake data as live jobs.

The application should work without job-provider API keys in development mode by using a clearly identified demo provider.

Example:

```text
DemoJobProvider
```

Make it easy to disable.

---

# 58. ENVIRONMENT CONFIGURATION

Create:

```text
.env.example
```

Include placeholders such as:

```text
DATABASE_URL=

AUTH_SECRET=

CLAUDE_API_KEY=

OPENAI_API_KEY=

GEMINI_API_KEY=

INDEED_API_KEY=

GLASSDOOR_API_KEY=

ADZUNA_API_KEY=

S3_ENDPOINT=
S3_ACCESS_KEY=
S3_SECRET_KEY=
S3_BUCKET=
```

Only include providers that are actually supported.

Never commit real secrets.

---

# 59. PROJECT STRUCTURE

Use a clean modular structure.

Example:

```text
app/
components/
features/
services/
lib/
database/
models/
api/
workers/
providers/
ai/
resume/
jobs/
auth/
admin/
storage/
pdf/
excel/
tests/
config/
```

Separate business logic from UI.

---

# 60. DESIGN SYSTEM

Create reusable:

* Buttons
* Cards
* Inputs
* Selects
* Modals
* Tables
* Tabs
* Badges
* Progress bars
* Charts
* File upload components
* Job cards
* Resume preview components
* Score components

Create a consistent design token system.

---

# 61. IMPORTANT USER EXPERIENCE

The application should always make the next action obvious.

For example:

After uploading resume:

**"Your career profile is ready → Find matching jobs"**

After finding a job:

**"87% Match → Tailor Resume"**

After generating resume:

**"Resume ready → Download PDF"**

Create this flow throughout the application.

---

# 62. CORE NAVIGATION

Sidebar:

```text
Dashboard

My Resume
Career Profile

Find Jobs
Saved Jobs
Applications

Resume Tailor

Search History

Settings
```

Admin:

```text
Overview
Users
Jobs
Providers
AI Configuration
Usage
Analytics
System Settings
Audit Logs
```

---

# 63. SETTINGS

User settings:

* Profile
* Password
* Job preferences
* Resume preferences
* Notification preferences
* Privacy
* Delete account

---

# 64. FINAL PRODUCT QUALITY

The finished application should feel like a real SaaS product.

Do not create:

* Placeholder screens
* Dead buttons
* Fake loading animations
* Fake statistics
* Broken navigation
* Hard-coded user data
* Hard-coded job data
* Unprotected admin pages
* Client-only authorization
* Insecure API keys
* Poor mobile design

Every visible button should either work or clearly indicate that the feature is coming later.

---

# 65. IMPLEMENTATION ORDER

Build in phases.

## PHASE 1 — FOUNDATION

Implement:

* Project setup
* Design system
* Authentication
* Database
* User roles
* Dashboard
* User profile

## PHASE 2 — RESUME ENGINE

Implement:

* Resume upload
* Resume parsing
* Structured profile extraction
* Resume editor
* JD upload
* JD extraction
* Resume-JD matching
* ATS analysis
* AI resume generation
* PDF generation
* Resume versioning

## PHASE 3 — JOB ENGINE

Implement:

* Job provider abstraction
* First job provider integration
* Job normalization
* Search
* Filters
* Deduplication
* Job matching
* Job cards
* Job details
* Save jobs

## PHASE 4 — EXPORT

Implement:

* Excel export
* Full JD export
* Search criteria sheet
* Summary sheet

## PHASE 5 — ADMIN

Implement:

* Admin dashboard
* User management
* Provider management
* AI configuration
* Usage analytics
* Audit logs

## PHASE 6 — HARDENING

Implement:

* Security
* Rate limiting
* Validation
* Error handling
* Logging
* Tests
* Performance optimization

---

# 66. HOW YOU SHOULD WORK

Do NOT attempt to generate the entire project blindly in one response if doing so would compromise quality.

Instead:

### Step 1

Analyse the requirements.

### Step 2

Produce:

* Architecture
* Technology choices
* Database schema
* API architecture
* Folder structure
* AI architecture
* Job-provider architecture
* UI/UX architecture

### Step 3

Identify potential technical problems.

### Step 4

Build Phase 1.

### Step 5

Test Phase 1.

### Step 6

Continue to Phase 2.

And so on.

When generating code:

* Give complete files
* Clearly identify file paths
* Do not omit important code with "etc."
* Do not use pseudo-code for core functionality
* Explain dependencies
* Explain environment variables
* Include database migrations
* Include setup commands
* Include tests

---

# 67. CRITICAL API PRINCIPLE

The platform will eventually connect to external job APIs and LLM APIs.

Therefore, design everything behind interfaces.

For example:

```typescript
interface JobProvider {
    searchJobs(query: JobSearchQuery): Promise<Job[]>;
}

interface LLMProvider {
    analyzeJobDescription(jd: string): Promise<JobDescriptionAnalysis>;
    analyzeResume(resume: string): Promise<ResumeProfile>;
    tailorResume(
        resume: ResumeProfile,
        jd: JobDescriptionAnalysis
    ): Promise<TailoredResume>;
}
```

This allows me to change providers without rewriting the platform.

---

# 68. FINAL DELIVERABLE

At the end of implementation I should have:

### Public website

Landing page.

### Authentication

Registration/login.

### User dashboard

Career intelligence dashboard.

### Resume engine

Resume upload + AI tailoring + ATS + PDF.

### Job engine

Profile-based job discovery.

### Filters

Location, salary, experience, remote, etc.

### Job intelligence

AI matching and scoring.

### Export

Professional Excel export containing matching jobs and available Job Descriptions.

### Admin portal

Full administration and analytics.

### Scalable architecture

Ready for future AI career features.

---

# 69. FIRST TASK

Before writing the application code, do the following:

1. Analyse this complete specification.
2. Identify missing technical decisions.
3. Identify potential scalability problems.
4. Identify security/privacy risks.
5. Identify external API limitations that could affect job searching.
6. Recommend the best technology stack.
7. Design the complete system architecture.
8. Design the database schema.
9. Design the API architecture.
10. Design the AI architecture.
11. Design the job-provider abstraction.
12. Design the UI/UX information architecture.
13. Design the folder structure.
14. Create the implementation roadmap.
15. Then begin implementing **PHASE 1**.

Do not simplify the product into a basic resume generator.

Treat this as the foundation of a **real multi-user AI career SaaS platform** that can eventually support thousands of users.

Most importantly:

**Build the architecture so that I can keep adding new AI-powered career features later without rebuilding the application from scratch.**
