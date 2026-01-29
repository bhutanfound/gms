# BF Grant Management system

A modular-monolith grant management web application for the Bhutan Foundation. This repository documents the MVP architecture, workflow states, and feature scope for both the applicant portal and staff console.

## Product goals
- Provide an end-to-end, auditable grant lifecycle from opportunity setup through award closeout.
- Support role-based access and program-scoped permissions.
- Enable data-backed review, decisioning, award management, and reporting.

## System architecture (modular monolith)
The MVP is organized as a modular monolith with clear module boundaries for future extraction.

### Core modules and responsibilities
- **Auth & RBAC**: Identity, session management, scoped roles by program/opportunity, audit of privilege changes.
- **Programs & Opportunities**: Program hierarchy, opportunity setup, publish windows, form versioning, and eligibility guidance.
- **Applications**: Draft creation, autosave, validation, required documentation, submission, and withdrawal.
- **Review**: Assignment, reassignment, recusal workflow, rubric scoring, aggregation, and decision support.
- **Awards**: Award generation from approved applications, conditions, milestones, and closeout.
- **Agreements**: Template merge, PDF generation, signature tracking, countersignature, storage.
- **Finance**: Tranche planning, disbursement requests, approvals, and exports.
- **Reporting**: Report schedules, reminders, submission intake, review, and approval.
- **Documents**: Secure upload, virus scan, ACL enforcement, and signed URLs.
- **Notifications**: Email + in-app messaging, scheduled reminders, and status alerts.
- **Audit**: Immutable event log for security-sensitive changes and lifecycle transitions.

## Frontend structure
### Applicant portal
- **Opportunities list**: Filters + eligibility hints, publish window visibility.
- **Application builder**: Multi-step form, autosave, validation, saved drafts.
- **Upload checklist**: Required document list tied to opportunity rules.
- **Submission timeline**: Status history and messages.
- **Award workspace**: Agreement status, conditions, and tranche timeline.
- **Reports**: Report due list, report form, attachments.

### Staff console
- **Program & opportunity setup**: Form builder, publish windows, versioning.
- **Pipeline dashboard**: Filters by stage, type, amount, and program.
- **Application detail**: Answers, documents, risk flags, and tasks.
- **Review inbox**: Assigned applications, rubric scoring, recusal controls.
- **Decision capture**: Approve/decline/conditional + conditions.
- **Award detail**: Agreement status, conditions, report schedule.
- **Finance**: Tranche plan editor, disbursement approvals, exports.
- **Reporting inbox**: Overdue, submitted, changes requested.
- **Admin**: Roles, templates, and audit viewer.

## Workflow states
### Application
`draft → submitted → under_review → approved | declined | withdrawn`

### Award
`drafting → active → closed | terminated`

### Agreement
`draft → sent → signed → countersigned`

### Condition
`open → cleared`

### Disbursement
`requested → approved → paid → void(optional)`

### Report
`draft → submitted → under_review → approved | changes_requested`

## Suggested next steps
- Create the data model and API contracts aligned to the module boundaries.
- Implement role-scoped authorization policies and audit event schema.
- Build the application builder UX and document upload pipeline.

## BF Grant Management system demo (functional MVP)
This repository now includes a working Flask application that implements the core workflow for grants, including applications, reviews, awards, agreements, disbursements, reports, document uploads, and audit logging.

### Demo features
- Role-based dashboards and seeded demo users (admin, program admin, reviewer, applicant, finance).
- Program + opportunity setup with publish windows.
- Applicant application flow (draft → submit), document uploads, and submission tracking.
- Staff review assignment, scoring, decision capture, and award generation.
- Award workspace with agreements, conditions, tranche/disbursement workflow, and reporting.
- Audit log for workflow events.

### Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open `http://localhost:5000` and sign in with one of the seeded usernames:
`admin`, `program_admin`, `reviewer`, `applicant`, or `finance`.

## Data model (MVP)
The data model prioritizes workflow lifecycles, program scoping, and traceability across grants.

### Core entities
- **User**: id, name, email, status, last_login_at.
- **Role**: id, name, scope_type (global/program/opportunity), permissions[].
- **Program**: id, name, description, owner_team_id.
- **Opportunity**: id, program_id, name, status, publish_window_start/end, eligibility_summary, form_version_id.
- **Application**: id, opportunity_id, applicant_org_id, status, submitted_at, withdrawn_at.
- **ApplicationSection**: id, application_id, section_key, answers_json, updated_at.
- **ReviewAssignment**: id, application_id, reviewer_id, status, recused_at, assigned_at.
- **ReviewScore**: id, application_id, reviewer_id, rubric_version_id, total_score, scores_json.
- **Decision**: id, application_id, decision, decided_by, decided_at, rationale.
- **Award**: id, application_id, status, start_date, end_date, total_amount.
- **AwardCondition**: id, award_id, status, description, cleared_at.
- **Agreement**: id, award_id, status, template_id, merged_pdf_id, sent_at, signed_at.
- **TranchePlan**: id, award_id, name, total_amount.
- **Tranche**: id, tranche_plan_id, due_date, amount, status.
- **Disbursement**: id, tranche_id, requested_by, status, approved_at, paid_at.
- **ReportSchedule**: id, award_id, cadence, next_due_at.
- **ReportSubmission**: id, report_schedule_id, status, submitted_at, reviewed_at.
- **Document**: id, owner_type, owner_id, filename, mime_type, storage_key, virus_scan_status, acl_scope.
- **Notification**: id, recipient_id, channel, template_key, scheduled_for, sent_at, status.
- **AuditEvent**: id, actor_id, action, entity_type, entity_id, occurred_at, payload_json.

### Relationships (high level)
- Program 1→N Opportunities.
- Opportunity 1→N Applications; Opportunity 1→1 FormVersion.
- Application 1→N ApplicationSections, Documents, ReviewAssignments, ReviewScores.
- Application 1→1 Decision; Application 1→0/1 Award.
- Award 1→N Conditions, Agreements, TranchePlans, ReportSchedules.
- TranchePlan 1→N Tranches; Tranche 1→N Disbursements.
- ReportSchedule 1→N ReportSubmissions; ReportSubmission 1→N Documents.
- All entities emit AuditEvents.

## API contracts (REST MVP)
All endpoints are versioned under `/api/v1` and scoped with program/opportunity IDs when relevant.

### Auth & RBAC
- `POST /auth/login` → access + refresh token.
- `POST /auth/logout`
- `GET /me` → user profile, roles, permissions.
- `POST /roles` / `PATCH /roles/{roleId}` (admin only).

### Programs & opportunities
- `GET /programs`
- `POST /programs`
- `GET /programs/{programId}/opportunities`
- `POST /programs/{programId}/opportunities`
- `PATCH /opportunities/{opportunityId}` (publish window, status, eligibility).
- `POST /opportunities/{opportunityId}/form-versions`
- `GET /opportunities/{opportunityId}/form-versions/{formVersionId}`

### Applications
- `GET /opportunities/{opportunityId}/applications` (staff view).
- `POST /opportunities/{opportunityId}/applications` (create draft).
- `GET /applications/{applicationId}`
- `PATCH /applications/{applicationId}` (autosave sections).
- `POST /applications/{applicationId}/submit`
- `POST /applications/{applicationId}/withdraw`

### Reviews & decisions
- `POST /applications/{applicationId}/assignments`
- `PATCH /assignments/{assignmentId}` (reassign/recuse).
- `POST /applications/{applicationId}/reviews` (rubric scoring).
- `POST /applications/{applicationId}/decision`

### Awards & agreements
- `POST /applications/{applicationId}/award`
- `PATCH /awards/{awardId}` (status, conditions).
- `POST /awards/{awardId}/agreements` (template merge).
- `POST /agreements/{agreementId}/send`
- `POST /agreements/{agreementId}/status` (signed/countersigned)

### Finance & reporting
- `POST /awards/{awardId}/tranche-plans`
- `POST /tranche-plans/{planId}/tranches`
- `POST /tranches/{trancheId}/disbursements`
- `PATCH /disbursements/{disbursementId}` (approve/pay/void)
- `POST /awards/{awardId}/report-schedules`
- `POST /report-schedules/{scheduleId}/submissions`
- `PATCH /report-submissions/{submissionId}` (review outcome)

### Documents & notifications
- `POST /documents` (request upload) → signed URL + metadata.
- `POST /documents/{documentId}/complete` (confirm upload).
- `GET /documents/{documentId}` (signed download URL).
- `POST /notifications/send`
- `POST /notifications/schedule`

### Audit
- `GET /audit-events` (filters by actor, entity, date range).

## Role-scoped authorization policies (MVP)
Authorization is enforced by policy checks at the module boundary.

- **Global admin**: manage programs, roles, templates, audit viewer.
- **Program admin**: manage opportunities, publish windows, form versions, staff access for a program.
- **Opportunity manager**: manage applications, assignments, decisions, awards, agreements.
- **Reviewer**: view assigned applications, submit scores, recuse.
- **Applicant**: create/edit draft applications, submit, upload docs, submit reports.
- **Finance**: view awards, manage tranche plans, approve disbursements.

### Policy rules (examples)
- Users can only access programs/opportunities they have explicit roles for.
- Reviewers can only view applications with active assignments.
- Applicants can only see their own applications and awards.
- Finance roles cannot alter application answers or decisions.

## Audit event schema (MVP)
Audit events are immutable and written on lifecycle changes or privileged actions.

```json
{
  "id": "evt_123",
  "actor_id": "user_456",
  "action": "application.submitted",
  "entity_type": "application",
  "entity_id": "app_789",
  "program_id": "prog_101",
  "opportunity_id": "opp_202",
  "occurred_at": "2025-01-29T07:20:00Z",
  "ip_address": "203.0.113.42",
  "user_agent": "Mozilla/5.0",
  "payload": {
    "previous_status": "draft",
    "new_status": "submitted"
  }
}
```

## Application builder UX
### Multi-step builder flow
1. **Eligibility check** → confirm eligibility + show opportunity rules.
2. **Project basics** → applicant/org details, project summary.
3. **Programmatic questions** → dynamic form sections per opportunity.
4. **Budget** → line-item entry + totals validation.
5. **Upload checklist** → required docs and templates.
6. **Review & submit** → validation summary, attestation, submit.

### UX expectations
- Autosave on each section with status indicators.
- Inline validation and completion percentage.
- Draft resume and collaboration-friendly locks (soft locking).

## Document upload pipeline
1. **Request upload** → API returns document record + signed URL.
2. **Client upload** → direct-to-storage upload with checksum.
3. **Virus scan** → async scan job updates `virus_scan_status`.
4. **ACL enforcement** → document scoped to owner and program/opportunity.
5. **Signed download** → short-lived URL for viewers.
6. **Audit write** → `document.uploaded` and `document.scanned` events.
