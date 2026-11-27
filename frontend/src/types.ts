export type PageId =
  | "login"
  | "pa_dashboard"
  | "create_trip"
  | "participation"
  | "comparison"
  | "approval"
  | "privacy_receipt"
  | "my_trips";

export interface GroupProposalView {
  proposalId: string;
  version: number;
  tierLabel: "OPTION_A_BUDGET" | "OPTION_B_BALANCED" | "OPTION_C_SATISFACTION";
  title: string;
  flightSummary: string;
  staySummary: string;
  activitiesSummary: string;
  totalGroupCostInr: number;
  perPersonCostInr: number;
  nswScore: number;
  leastMisery: number;
  snapshotHash: string;
  tradeOffs: string;
}

export interface PrivacyReceiptEntryView {
  queryId: string;
  field: string;
  levelLabel: "L0_NONE" | "L1_FEASIBILITY" | "L2_BUCKET" | "L3_EXACT";
  purpose: string;
  recipient: string;
  decision: "allow" | "redact" | "deny";
  timestamp: string;
}
