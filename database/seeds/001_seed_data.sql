-- SerbisyoQ Seed Data: Strict 7 Supported PESO Transactions & Processing Times

INSERT INTO service_categories (
    code, name, description, processing_minutes, processing_time_label, required_docs, show_on_monitor, is_active
)
VALUES
    (
        'J',
        'Employer Application for Job Fair',
        'Employer registration and clearance for participation in PESO Job Fairs.',
        450,
        '7 hours, 30 minutes',
        '["Letter of Intent", "SEC / DTI Registration", "Mayor / Business Permit", "BIR Form 2303", "Job Vacancy List"]'::jsonb,
        TRUE,
        TRUE
    ),
    (
        'L',
        'Employer Application for Local Recruitment Activity (LRA)',
        'Application and clearance for conducting a Local Recruitment Activity.',
        276,
        '4 hours, 36 minutes',
        '["LRA Request Letter", "Business Permit", "SEC / DTI Certificate", "List of Job Vacancies"]'::jsonb,
        TRUE,
        TRUE
    ),
    (
        'S',
        'Employer Application for Special Recruitment Activity (SRA)',
        'Application and endorsement for Special Recruitment Activity.',
        276,
        '4 hours, 36 minutes',
        '["SRA Request Letter", "POEA / DMW License", "Job Order / Manpower Request", "Valid Company ID"]'::jsonb,
        TRUE,
        TRUE
    ),
    (
        'R',
        'Issuance of Recommendation Letter for Employment',
        'Issuance of official PESO recommendation letter for jobseekers.',
        27,
        '27 minutes',
        '["Valid Government-Issued ID", "Updated Resume / Bio-data", "Barangay Clearance"]'::jsonb,
        TRUE,
        TRUE
    ),
    (
        'K',
        'Kasama Ka, Kabataan Application',
        'Youth employment and Kasama Ka, Kabataan program registration.',
        132,
        '2 hours, 12 minutes',
        '["School ID or Proof of Enrollment", "PSA Birth Certificate", "Barangay Certificate of Indigency"]'::jsonb,
        FALSE,
        TRUE
    ),
    (
        'C',
        'Labor Complaints Settlement Assistance',
        'Initial intake and conciliation-mediation assistance for labor complaints.',
        96,
        '1 hour, 36 minutes',
        '["Valid Government ID", "Written Statement / Complaint Details", "Employment Records (if available)"]'::jsonb,
        FALSE,
        TRUE
    ),
    (
        'E',
        'Processing of Employer Accreditation',
        'Verification and accreditation of employers under PESO partner registry.',
        51,
        '51 minutes',
        '["SEC / DTI Registration", "Business Permit", "BIR Form 2303", "Company Profile"]'::jsonb,
        FALSE,
        TRUE
    )
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    description = EXCLUDED.description,
    processing_minutes = EXCLUDED.processing_minutes,
    processing_time_label = EXCLUDED.processing_time_label,
    required_docs = EXCLUDED.required_docs;

INSERT INTO counters (counter_number, label, default_category_code, status)
VALUES
    (1, 'Counter 1 - Job Fair & Accreditation', 'J', 'ONLINE'),
    (2, 'Counter 2 - LRA & SRA Recruitment', 'L', 'ONLINE'),
    (3, 'Counter 3 - Employment & Youth', 'R', 'ONLINE'),
    (4, 'Counter 4 - Labor Complaints', 'C', 'ONLINE')
ON CONFLICT (counter_number) DO NOTHING;

INSERT INTO monitor_settings (id, announcement_text, slide_duration_seconds)
VALUES (
    1,
    'Welcome to PESO! Please prepare your required documents and monitor this screen for your queue number.',
    8
)
ON CONFLICT (id) DO NOTHING;
