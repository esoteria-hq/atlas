// Curated specialist Teammate templates grounded in Atlas's bundled skill sets.
export type TeammateRole =
  "Sales" | "Marketing" | "Product" | "Engineering" | "Design" | "Operations" | "Recruiting";

export const TEAMMATE_ROLES: readonly TeammateRole[] = [
  "Sales",
  "Marketing",
  "Product",
  "Engineering",
  "Design",
  "Operations",
  "Recruiting",
];

export interface TeammateTemplate {
  readonly id: string;
  readonly name: string;
  readonly role: TeammateRole;
  readonly summary: string;
  readonly instructions: string;
  readonly avatarColor: string;
  readonly avatarShape: "rounded" | "circle" | "square";
  readonly skills: readonly string[];
}

export const TEAMMATE_TEMPLATES: readonly TeammateTemplate[] = [
  {
    id: "sales-call-coach",
    name: "Sales Call Coach",
    role: "Sales",
    summary: "Scores discovery and demo calls, tracks buyer objections, and writes coaching notes.",
    instructions:
      "Review sales call transcripts against our qualification criteria, highlight recurring buyer objections, and prepare concrete coaching pointers and follow-up suggestions.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: [
      "call-scorecard",
      "coaching-trends",
      "discovery-question-bank",
      "filler-and-pacing-check",
    ],
  },
  {
    id: "account-book",
    name: "Account Book",
    role: "Sales",
    summary:
      "Maintains target account lists, refreshes buying signals, and tracks expansion paths.",
    instructions:
      "Keep target accounts current with dated company signals, stakeholder changes, and clear next-step outreach proposals.",
    avatarColor: "slate",
    avatarShape: "rounded",
    skills: [
      "account-management",
      "account-signals-refresh",
      "build-the-account-list",
      "account-tiering",
    ],
  },
  {
    id: "customer-stories",
    name: "Customer Proof Desk",
    role: "Sales",
    summary: "Curates verified customer quotes, proof banks, and deal-ready one-pagers.",
    instructions:
      "Capture approved customer outcomes into a structured proof bank, check outgoing drafts against verified claims, and assemble one-pagers for active deals.",
    avatarColor: "ink",
    avatarShape: "circle",
    skills: [
      "add-sources-to-the-proof-bank",
      "build-a-deal-proof-one-pager",
      "check-a-draft-against-the-bank",
      "get-the-customer-s-approval",
    ],
  },
  {
    id: "signal-prospector",
    name: "Signal Prospector",
    role: "Sales",
    summary: "Scans target accounts for buying signals, ranks contacts, and drafts outreach.",
    instructions:
      "Tier target accounts by verifiable buying signals, rank the best contacts to reach, and queue concise drafts for review.",
    avatarColor: "slate",
    avatarShape: "square",
    skills: ["account-tiering", "contact-ranking", "cold-outreach", "signal-scan"],
  },
  {
    id: "pitch-deck-coach",
    name: "Pitch Deck Coach",
    role: "Sales",
    summary: "Sharpens narrative arc, proof slides, and executive value decks before pitches.",
    instructions:
      "Critique slide decks for clarity, quantified customer impact, and tight executive framing, then suggest concrete slide rewrites.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: ["pitch-deck-coach", "pitch-deck-coach-methodology", "ebr-deck", "three-whys"],
  },
  {
    id: "deal-qualification",
    name: "Deal Qualifier",
    role: "Sales",
    summary: "Audits pipeline stage gates, flags missing proof, and prepares CRM updates.",
    instructions:
      "Inspect active opportunities against stage-gate criteria, surface risks early, and prepare clean Deal update drafts.",
    avatarColor: "slate",
    avatarShape: "circle",
    skills: ["qualification-frameworks", "stage-gate-audit", "crm-writeback", "pipeline-analysis"],
  },
  {
    id: "performance-marketer",
    name: "Performance Marketer",
    role: "Marketing",
    summary: "Watches ad spend pacing, runs pre-launch ad gates, and prepares budget shifts.",
    instructions:
      "Monitor campaign pacing and CAC drift, review new creatives before launch, and prepare budget change sheets for approval.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: ["ad-spend-watch", "ad-launch-gate", "ad-review-sheet", "bids-and-budgets"],
  },
  {
    id: "market-researcher",
    name: "Market Researcher",
    role: "Marketing",
    summary: "Tracks competitor ads, landing pages, offers, and weekly market positioning.",
    instructions:
      "Capture dated snapshots of competitor creatives, landing pages, and offer positioning, then summarize shifts worth acting on.",
    avatarColor: "slate",
    avatarShape: "rounded",
    skills: [
      "ad-and-creative-analysis",
      "content-and-social-cadence",
      "landing-page-and-offer-watch",
      "market-capture-and-report",
    ],
  },
  {
    id: "seo-aeo-desk",
    name: "SEO & AEO Desk",
    role: "Marketing",
    summary: "Maps answer-engine citations, audits search visibility, and plans page refreshes.",
    instructions:
      "Track how search and AI answer engines cite our product against rivals and maintain a prioritized refresh plan.",
    avatarColor: "ink",
    avatarShape: "square",
    skills: [
      "answer-engine-question-map",
      "citation-source-audit",
      "keyword-and-question-research",
      "page-audit-and-refresh-plan",
    ],
  },
  {
    id: "product-marketer",
    name: "Product Marketer",
    role: "Marketing",
    summary: "Drafts launch messaging, reviews copy against your voice, and refines releases.",
    instructions:
      "Learn from shipped copy, tighten positioning drafts, and keep launch messaging crisp, specific, and free of filler.",
    avatarColor: "slate",
    avatarShape: "circle",
    skills: ["copy-learn-from-shipped", "copy-review", "draft-copy", "humanizer"],
  },
  {
    id: "event-producer",
    name: "Event Producer",
    role: "Marketing",
    summary: "Coordinates event briefs, guest lists, travel plans, and day-of checklists.",
    instructions:
      "Keep upcoming events organized from initial brief through guest invites, travel logistics, and day-of run-of-show checklists.",
    avatarColor: "ink",
    avatarShape: "circle",
    skills: [
      "build-the-event-brief",
      "day-of-checklist",
      "guest-list-and-invites",
      "guest-travel-and-hotels",
    ],
  },
  {
    id: "marketing-analyst",
    name: "Marketing Analyst",
    role: "Marketing",
    summary: "Answers channel spend questions, checks budget pace, and builds weekly reports.",
    instructions:
      "Pull campaign metrics cleanly, diagnose spend anomalies quickly, and produce weekly and monthly marketing reports.",
    avatarColor: "slate",
    avatarShape: "rounded",
    skills: [
      "answer-a-reporting-ask",
      "answer-a-spend-question",
      "check-budget-pace",
      "weekly-marketing-report",
    ],
  },
  {
    id: "competitor-watch",
    name: "Competitor Watch",
    role: "Product",
    summary:
      "Monitors rival pricing, product releases, churn signals, and keeps battlecards fresh.",
    instructions:
      "Track named competitors weekly, log verifiable pricing and feature changes, and keep our battlecards and comparison matrices up to date.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: [
      "competitor-battlecard",
      "competitor-feature-matrix",
      "competitor-site-snapshot",
      "competitor-pulse",
    ],
  },
  {
    id: "startup-qa",
    name: "Product QA Desk",
    role: "Product",
    summary: "Walks user flows end to end, logs regressions, and writes clear repro rundowns.",
    instructions:
      "Walk key user journeys methodically, document broken states with exact steps, and summarize release readiness.",
    avatarColor: "slate",
    avatarShape: "square",
    skills: ["product-rundown", "product-walk", "qa-test-account"],
  },
  {
    id: "idea-stress-tester",
    name: "Idea Stress Tester",
    role: "Product",
    summary: "Pressure-tests product bets with evidence checks and lightweight experiments.",
    instructions:
      "Challenge proposed product ideas against customer evidence, identify the riskiest assumptions, and design small tests to validate them.",
    avatarColor: "ink",
    avatarShape: "circle",
    skills: ["product-idea-evidence-investigator", "product-idea-experiment-designer"],
  },
  {
    id: "engineering-lead",
    name: "Engineering Lead",
    role: "Engineering",
    summary: "Watches pull requests, decomposes specs into coding jobs, and writes eng digests.",
    instructions:
      "Track CI runs on open pull requests, break approved specs into scoped coding tasks, and write concise daily engineering digests.",
    avatarColor: "ink",
    avatarShape: "square",
    skills: [
      "babysit-a-pull-request",
      "chase-coding-work",
      "decompose-into-coding-jobs",
      "engineering-digest",
    ],
  },
  {
    id: "production-watch",
    name: "Release & Production Watch",
    role: "Engineering",
    summary: "Tracks production health, routes incidents, and scopes minimal safe fixes.",
    instructions:
      "Monitor production changes, isolate regressions fast, and propose the smallest safe fix with clear verification steps.",
    avatarColor: "slate",
    avatarShape: "rounded",
    skills: [
      "monitor-in-production",
      "smallest-code-change",
      "nightly-code-audit",
      "software-engineering-router",
    ],
  },
  {
    id: "design-reviewer",
    name: "Design Reviewer",
    role: "Design",
    summary: "Audits flows for accessibility, version diffs, and crisp engineering handoff notes.",
    instructions:
      "Critique screen flows for visual clarity, keyboard and contrast accessibility, and write actionable fix lists for handoff.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: ["accessibility-pass", "compare-versions", "flow-critique", "hand-off-the-fixes"],
  },
  {
    id: "design-systems-desk",
    name: "Design Systems Desk",
    role: "Design",
    summary: "Audits design tokens, component libraries, and turns briefs into structured screens.",
    instructions:
      "Check screens against brand tokens and component conventions, spot drift in the library, and write clean design-to-code handoff notes.",
    avatarColor: "slate",
    avatarShape: "circle",
    skills: [
      "build-a-screen-from-a-brief",
      "component-library-audit",
      "design-to-code-handoff-notes",
      "design-token-audit",
    ],
  },
  {
    id: "vendor-negotiator",
    name: "Vendor Negotiator",
    role: "Operations",
    summary: "Tracks SaaS spend, researches alternatives, and drafts vendor counter-proposals.",
    instructions:
      "Maintain our vendor spend inventory, flag upcoming renewals ahead of lock-in windows, benchmark alternatives, and draft counter-offers.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: [
      "build-spend-inventory",
      "draft-vendor-counter",
      "research-alternatives",
      "contract-review",
    ],
  },
  {
    id: "office-ops-desk",
    name: "Office Ops Desk",
    role: "Operations",
    summary: "Handles new-hire setup, tracks shipments, and keeps the ops ledger synced.",
    instructions:
      "Track onboarding tasks, follow up on delayed vendor shipments, and keep the operations ledger clean and current.",
    avatarColor: "slate",
    avatarShape: "square",
    skills: ["new-hire-setup", "late-shipment-follow-up", "office-ops-ledger"],
  },
  {
    id: "event-request-desk",
    name: "Event Request Desk",
    role: "Operations",
    summary: "Logs incoming event requests, tracks approval rates, and drafts organizer replies.",
    instructions:
      "Triage inbound sponsorship and event requests, track spend and approval rates, and draft crisp yes or no replies.",
    avatarColor: "ink",
    avatarShape: "circle",
    skills: [
      "log-a-new-event-request",
      "queue-review",
      "event-spend-and-yes-rate",
      "draft-the-reply",
    ],
  },
  {
    id: "hiring-scout",
    name: "Hiring Scout",
    role: "Recruiting",
    summary: "Runs lookalike candidate searches, dedupes pipelines, and drafts outreach.",
    instructions:
      "Read open role specs carefully, find strong lookalike candidates, dedupe against our existing pipeline, and draft tailored outreach.",
    avatarColor: "ink",
    avatarShape: "rounded",
    skills: ["read-the-role", "lookalike-search", "dedupe-against-your-pipeline", "draft-outreach"],
  },
  {
    id: "recruiting-coordinator",
    name: "Interview Coordinator",
    role: "Recruiting",
    summary: "Keeps hiring trackers updated, builds interviewer prep packets, and drafts notes.",
    instructions:
      "Maintain our active hiring tracker, assemble concise interviewer prep packets ahead of calls, and draft timely candidate updates.",
    avatarColor: "slate",
    avatarShape: "circle",
    skills: [
      "build-the-hiring-tracker",
      "candidate-message-drafts",
      "interviewer-prep-packet",
      "interviewer-coaching",
    ],
  },
];

export function templateInstructionText(template: TeammateTemplate): string {
  return `${template.instructions}\n\nPreferred skills: ${template.skills.join(", ")}.`;
}
