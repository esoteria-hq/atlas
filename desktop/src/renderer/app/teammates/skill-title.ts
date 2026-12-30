// A skill's name as its row and its window say it: "crm-work" is "CRM work".
const WRITTEN: Readonly<Record<string, string>> = Object.fromEntries(
  (
    "AEO AI API CRM CSV DOCX EBR GTM HTML ICP PDF PG PPTX PR PRD QA SEO SF SMB SOT SWE UI US VIP " +
    "XLSX Apollo Asana Atlassian Canva ClickUp Figma Glean HubSpot Instantly LinkedIn Linear " +
    "Mercury Notion QuickBooks Ramp Salesforce Slack Stripe Twilio"
  )
    .split(" ")
    .map((word) => [word.toLowerCase(), word]),
);

export function skillTitle(name: string): string {
  const words = name
    .replaceAll("-", " ")
    .trim()
    .split(/\s+/)
    .map((word) => WRITTEN[word.toLowerCase()] ?? word)
    .join(" ")
    .replace(/\b(write|follow) up\b/g, "$1-up")
    .replace(/\bpre call\b/g, "pre-call");
  return words ? words.slice(0, 1).toUpperCase() + words.slice(1) : name;
}
