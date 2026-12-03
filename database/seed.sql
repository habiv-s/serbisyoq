-- SerbisyoQ Seed Data (SQLite)
-- Office of the City Public Employment Service Manager (PESO) - Carmona, Cavite
-- Citizen's Charter (2026): Clean descriptions, structured document checklists, and counter assignments

INSERT OR IGNORE INTO counters (counter_number, label, default_category_code, assigned_categories, status) VALUES
    (1, 'Counter 1 - Employer Accreditation & Job Fair', 'J', '["J","E"]', 'ONLINE'),
    (2, 'Counter 2 - Local & Special Recruitment (LRA / SRA)', 'L', '["L","S"]', 'ONLINE'),
    (3, 'Counter 3 - Jobseekers & Youth Programs', 'R', '["R","P","K","O"]', 'ONLINE'),
    (4, 'Counter 4 - Labor Relations & OFW Welfare', 'C', '["C","D"]', 'ONLINE');

INSERT OR IGNORE INTO service_categories
    (code, name, description, processing_minutes, processing_time_label, required_docs, assigned_counter_id, show_on_monitor, is_active, sort_order)
VALUES
(
    'J',
    'Employer Application for Job Fair',
    'Participation clearance for PESO-accredited local companies and overseas recruitment agencies joining City Job Fairs.',
    450, '7 hours, 30 minutes',
    '[
        "For PESO-Accredited Local Company / Agency:",
        "Letter of Intent addressed to City PESO Manager Edwin E. Tolentino (1 original or e-mail) — Applicant",
        "Job Fair Pledge of Commitment (1 original or e-mail) — City PESO Office",
        "For PESO-Accredited Overseas Agency:",
        "Letter of Intent addressed to City PESO Manager Edwin E. Tolentino (1 original or e-mail) — Applicant",
        "Job Fair Pledge of Commitment (1 original or e-mail) — City PESO Office",
        "Approved Job Order with Principal''s Stamp (1 original or e-mail) — Foreign Principal",
        "Special Recruitment Authority (1 original or e-mail) — Dept. of Migrant Workers (DMW)",
        "Note: Non-accredited companies and agencies must complete Employer Accreditation first."
    ]',
    1, 1, 1, 1
),
(
    'L',
    'Employer Application for Local Recruitment Activity (LRA)',
    'Permit and scheduling for companies conducting in-house or barangay local recruitment in Carmona.',
    276, '4 hours, 36 minutes',
    '[
        "For Accredited Company / Agency:",
        "Letter of Intent addressed to City PESO Manager Edwin E. Tolentino (1 original or e-mail) — Applicant",
        "List of Job Vacancies (1 original or e-mail) — Applicant",
        "For Non-Accredited Company / Agency:",
        "Letter of Intent addressed to City PESO Manager Edwin E. Tolentino (1 original or e-mail) — Applicant",
        "Company Profile (1 photocopy or e-mail) — Applicant",
        "List of Job Vacancies (1 original or e-mail) — Applicant",
        "Updated Business Permits & Licenses (1 photocopy or e-mail) — Issuing LGU / Government Office",
        "Certificate of No Pending Case (1 photocopy or e-mail) — DOLE",
        "Approved PhilJobNet Accreditation (1 photocopy or e-mail) — DOLE"
    ]',
    2, 1, 1, 2
),
(
    'S',
    'Employer Application for Special Recruitment Activity (SRA)',
    'Endorsement and permit verification for DMW-licensed overseas recruitment agencies.',
    276, '4 hours, 36 minutes',
    '[
        "For Accredited Agency (Pre-Application & Formal):",
        "Letter of Intent addressed to City PESO Manager Edwin E. Tolentino (1 original or e-mail) — City PESO Office",
        "Approved Job Orders & Verified Manpower Request (1 photocopy or e-mail) — DMW",
        "Updated Certificate of Good Standing (1 photocopy or e-mail) — DMW",
        "Special Recruitment Activity (SRA) Permit (1 photocopy or e-mail) — DMW",
        "For Non-Accredited Agency (Additional Requirements):",
        "Company Profile (1 photocopy or e-mail) — Applicant",
        "Updated Business Permits & Licenses (1 photocopy or e-mail) — Issuing LGU / Government Office"
    ]',
    2, 1, 1, 3
),
(
    'R',
    'Issuance of Recommendation Letter for Employment',
    'Official City PESO referral and recommendation letter for jobseekers applying to partner employers.',
    27, '27 minutes',
    '[
        "Required for All Applicants:",
        "Bio-data, Resume, or CV (1 original copy) — Applicant",
        "Duly Accomplished NSRP Form (1 original copy) — City PESO Office",
        "Additional if Non-Carmona Resident (Endorsement Letter from home PESO, OR any ONE below):",
        "NBI Clearance (1 photocopy) — NBI",
        "Police Clearance (1 photocopy) — PNP",
        "Barangay Clearance (1 photocopy) — Applicant''s Barangay Hall",
        "5th District Endorsement Slip, if GMA or Silang resident (1 original) — 5th Legislative District Office",
        "Certificate of Good Moral Character (1 photocopy) — School / University",
        "Valid Government-Issued ID (1 photocopy) — Issuing Government Agency"
    ]',
    3, 1, 1, 4
),
(
    'K',
    'Kasama Ka, Kabataan Application',
    'Registration and intake for Carmona youth employment under the Kasama Ka, Kabataan program.',
    132, '2 hours, 12 minutes',
    '[
        "Kasama Ka, Kabataan Online Application Form — City PESO Kiosk",
        "Affidavit of Undertaking (1 original copy) — City PESO Office"
    ]',
    3, 0, 1, 5
),
(
    'C',
    'Labor Complaints Settlement Assistance',
    'Initial conciliation and referral assistance for workplace concerns and labor standards inquiries.',
    96, '1 hour, 36 minutes',
    '[
        "Duly Accomplished Labor Complaint Settlement Form (1 original copy) — City PESO Office"
    ]',
    4, 0, 1, 6
),
(
    'E',
    'Processing of Employer Accreditation',
    'Official partner registration for local employers, manpower agencies, and overseas recruitment agencies.',
    51, '51 minutes',
    '[
        "Core Requirements (All Employers):",
        "Letter of Intent addressed to City PESO Manager Edwin E. Tolentino (1 original or e-mail) — Applicant",
        "Employer Profile & Job Vacancy Form OCPESM.FRM.002 (via peso@carmona.gov.ph) — City PESO Office",
        "Updated Company / Agency Profile (1 photocopy or e-mail) — Applicant",
        "Valid Business Permit & Licenses (1 photocopy or e-mail) — Issuing LGU / Government Office",
        "Certificate of No Pending Case (1 photocopy or e-mail) — DOLE",
        "Approved PhilJobNet Accreditation (via peso@carmona.gov.ph) — PhilJobNet Portal",
        "Carmona PESO E-Plus Registration Screenshot (via peso@carmona.gov.ph) — Carmona PESO E-Plus Portal",
        "Additional for Local & Overseas Agencies:",
        "List of Clients with Deployment Locations (1 photocopy or e-mail) — Agency",
        "DMW License, Approved Job Orders & Certificate of Good Standing (for overseas agencies) — DMW"
    ]',
    1, 0, 1, 7
),
(
    'D',
    'Referral Assistance to Distressed/Displaced OFWs',
    'Welfare case intake and inter-agency referral for distressed or displaced Overseas Filipino Workers and their families.',
    45, '45 minutes',
    '[
        "Core Requirements:",
        "Duly Accomplished Case Intake Sheet (1 original copy) — City PESO Office",
        "Valid Government ID of the OFW (1 photocopy) — Issuing Government Agency",
        "Valid Government ID of Requesting Family Member, if applicable (1 photocopy) — Issuing Government Agency",
        "Supporting Case Documents (1 photocopy each, as applicable):",
        "Overseas Employment Certificate (OEC) — OWWA",
        "Employment Contract — Foreign Principal / Recruitment Agency",
        "Medical Certificate (for medical assistance cases) — Healthcare Institution",
        "Certificate of Distress / Displacement (for financial assistance) — Employer / Agency"
    ]',
    4, 0, 1, 8
),
(
    'P',
    'Special Program for Employment of Students (SPES) Application',
    'DOLE-SPES intake and documentary verification for qualified students and Out-of-School Youth (OSY).',
    45, '45 minutes',
    '[
        "Resume or CV (1 original copy) — Applicant",
        "SPES Application Form (1 original copy) — City PESO Office",
        "PSA Birth Certificate (2 photocopies) — PSA",
        "School Card / Grades (2 photocopies, if Student) OR OSY Certification (1 original & 1 photocopy, if OSY) — School / Barangay Hall",
        "Certificate of Indigency for Parent/Guardian with Purpose: \"DOLE-SPES\" (1 original & 1 photocopy) — Barangay Hall",
        "Two (2) Passport-Sized Colored Photos — Applicant"
    ]',
    3, 0, 1, 9
),
(
    'O',
    'Others (General PESO Inquiry / Assistance)',
    'General employment inquiries, livelihood questions, and walk-in concerns automatically routed to a PESO officer.',
    30, '30 minutes',
    '[
        "Valid Government-Issued ID (1 photocopy) — Issuing Government Agency",
        "Any supporting documents relevant to your inquiry — Applicant"
    ]',
    3, 0, 1, 99
);

INSERT OR IGNORE INTO monitor_settings
    (id, draft_announcement, draft_slide_seconds, draft_transition_effect, draft_panel_count,
     draft_voice_enabled, draft_voice_volume, draft_voice_rate, draft_voice_pitch, draft_chime_style,
     has_unpublished_changes, announcement_text, slide_duration_seconds, transition_effect,
     visible_panel_count, voice_enabled, voice_volume, voice_rate, voice_pitch, chime_style,
     published_media_json, published_at, published_by, updated_at)
VALUES (
    1,
    'Welcome to City PESO Carmona, Cavite! Please prepare your required Citizen''s Charter documents before approaching your counter.',
    8, 'cascade', 4, 1, 100, 0.92, 1.0, 'chime',
    0,
    'Welcome to City PESO Carmona, Cavite! Please prepare your required Citizen''s Charter documents before approaching your counter.',
    8, 'cascade', 4, 1, 100, 0.92, 1.0, 'chime',
    '[]',
    datetime('now', 'localtime'),
    'system',
    datetime('now', 'localtime')
);

INSERT OR IGNORE INTO system_preferences
    (id, appearance, timezone, date_format, sound_enabled, default_admin_page, updated_at)
VALUES (
    1, 'light', 'Asia/Manila', 'YYYY-MM-DD', 1, 'queue', datetime('now', 'localtime')
);
