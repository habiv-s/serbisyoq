const KEYWORD_RULES = [
  {
    code: 'D',
    keywords: [
      'distressed',
      'displaced ofw',
      'ofw',
      'owwa',
      'repatriation',
      'overseas worker',
      'maltreated',
      'abroad assistance',
    ],
  },
  {
    code: 'P',
    keywords: [
      'spes',
      'special program for employment of students',
      'student employment',
      'summer job',
      'out-of-school youth',
      'out of school youth',
      'osy',
      'dole-spes',
    ],
  },
  {
    code: 'K',
    keywords: ['kasama ka', 'kabataan', 'youth kiosk', 'kkk'],
  },
  {
    code: 'J',
    keywords: ['job fair', 'jobfair', 'career fair', 'booth', 'mega job', 'pledge of commitment'],
  },
  {
    code: 'L',
    keywords: ['local recruitment', 'lra', 'barangay recruitment', 'in-house recruitment', 'local hiring'],
  },
  {
    code: 'S',
    keywords: ['special recruitment', 'sra', 'sra permit', 'dmw recruitment', 'overseas recruitment'],
  },
  {
    code: 'R',
    keywords: [
      'recommendation',
      'endorsement',
      'referral letter',
      'employment letter',
      'nsrp',
      'looking for job',
      'job application',
      'apply work',
    ],
  },
  {
    code: 'C',
    keywords: [
      'complaint',
      'unpaid',
      'salary',
      'wage',
      'illegal dismissal',
      'settlement',
      'dispute',
      'termination',
      'labor issue',
      'reklamo',
      'sena',
    ],
  },
  {
    code: 'E',
    keywords: [
      'accreditation',
      'accredit',
      'philjobnet',
      'peso e-plus',
      'register company',
      'employer profile',
      'partner employer',
    ],
  },
];

export function categorizePurposeClient(text = '', categories = []) {
  const availableCodes = new Set(categories.map((c) => c.code));
  const normalized = String(text || '').trim().toLowerCase();

  if (normalized) {
    for (const rule of KEYWORD_RULES) {
      if (availableCodes.size === 0 || availableCodes.has(rule.code)) {
        if (rule.keywords.some((kw) => normalized.includes(kw))) {
          return rule.code;
        }
      }
    }
  }

  if (availableCodes.has('O')) return 'O';
  return categories[0]?.code || 'R';
}
