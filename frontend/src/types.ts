export type PageId =
  | "login"
  | "pa_dashboard"
  | "create_trip"
  | "participation"
  | "comparison"
  | "approval"
  | "privacy_receipt"
  | "my_trips";

export type SocialContext = "FRIENDS" | "FAMILY" | "COLLEAGUES";
export type DisclosureLevel = "L0_NONE" | "L1_FEASIBILITY" | "L2_BUCKET" | "L3_EXACT";

export interface PersonalPreferenceItem {
  id: string;
  field: string;
  label: string;
  valueSummary: string;
  sensitivity: "PUBLIC" | "PERSONAL" | "SENSITIVE" | "SECRET";
  baseLevel: DisclosureLevel;
}

export interface GroupParticipant {
  id: string;
  name: string;
  role: string;
  paStatus: "CONNECTED" | "TIMEOUT_ABSTAIN";
  capsuleLevel: DisclosureLevel;
}

export interface GroupProposalView {
  proposalId: string;
  version: number;
  tierLabel: "OPTION_A_BUDGET" | "OPTION_B_BALANCED" | "OPTION_C_SATISFACTION";
  badgeText: string;
  title: string;
  flightSummary: string;
  staySummary: string;
  activitiesSummary: string;
  cancellationPolicy: string;
  totalGroupCostInr: number;
  perPersonCostInr: number;
  nswScore: number;
  leastMisery: number;
  individualScores: Record<string, number>;
  snapshotHash: string;
  tradeOffs: string;
}

export interface PrivacyReceiptEntryView {
  queryId: string;
  field: string;
  levelLabel: DisclosureLevel;
  purpose: string;
  recipient: string;
  decision: "allow" | "redact" | "deny";
  timestamp: string;
}
