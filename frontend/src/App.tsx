import React, { useState } from "react";
import { GroupProposalView, PageId, PrivacyReceiptEntryView } from "./types";

const NAV_ITEMS: { id: PageId; label: string }[] = [
  { id: "login", label: "1. Passkey Auth" },
  { id: "pa_dashboard", label: "2. Personal Agent" },
  { id: "create_trip", label: "3. Create Trip" },
  { id: "participation", label: "4. Group Mesh" },
  { id: "comparison", label: "5. Top-3 Plans" },
  { id: "approval", label: "6. 4/4 Approval" },
  { id: "privacy_receipt", label: "7. Privacy Receipt" },
  { id: "my_trips", label: "8. My Trips" },
];

const INITIAL_PROPOSALS: GroupProposalView[] = [
  {
    proposalId: "gp_opt_a",
    version: 1,
    tierLabel: "OPTION_A_BUDGET",
    title: "IndiGo + Panjim Heritage Guesthouse",
    flightSummary: "BLR -> GOI (09:30 IST, 1h 30m non-stop)",
    staySummary: "Panjim Heritage Guesthouse (Step-free, Free cancel 48h)",
    activitiesSummary: "Old Goa Food & Spice Walk",
    totalGroupCostInr: 32400,
    perPersonCostInr: 8100,
    nswScore: 0.78,
    leastMisery: 0.68,
    snapshotHash: "sha256:9a4f...c12e",
    tradeOffs: "Lowest cost; fewer adventure activities.",
  },
  {
    proposalId: "gp_opt_b",
    version: 1,
    tierLabel: "OPTION_B_BALANCED",
    title: "Air India + Goa Courtyard Resort",
    flightSummary: "BLR -> GOI (14:15 IST, 1h 30m non-stop)",
    staySummary: "Goa Courtyard Resort (Step-free, Vegan-friendly, Free cancel 24h)",
    activitiesSummary: "Old Goa Food Walk + Mandovi Sunset Kayaking",
    totalGroupCostInr: 49600,
    perPersonCostInr: 12400,
    nswScore: 0.86,
    leastMisery: 0.77,
    snapshotHash: "sha256:3e8b...771a",
    tradeOffs: "Best balance of afternoon departure, comfort, and group equity.",
  },
  {
    proposalId: "gp_opt_c",
    version: 1,
    tierLabel: "OPTION_C_SATISFACTION",
    title: "Air India + Beachfront Suite Experience",
    flightSummary: "BLR -> GOI (14:15 IST, 1h 30m non-stop)",
    staySummary: "Accessible Garden Suite (Step-free, Vegan-friendly)",
    activitiesSummary: "Food Walk + Sunset Kayaking + Private Transfer",
    totalGroupCostInr: 56000,
    perPersonCostInr: 14000,
    nswScore: 0.89,
    leastMisery: 0.72,
    snapshotHash: "sha256:7d12...440c",
    tradeOffs: "Highest overall satisfaction; closer to strict budget ceiling.",
  },
];

export function App() {
  const [page, setPage] = useState<PageId>("login");
  const [authenticated, setAuthenticated] = useState(false);
  const [vaultLocked, setVaultLocked] = useState(false);
  const [selectedProposalId, setSelectedProposalId] = useState("gp_opt_b");
  const [approvals, setApprovals] = useState<Record<string, boolean>>({
    u1: true,
    u2: true,
    u3: true,
    u4: false,
  });
  const [payerAuthorized, setPayerAuthorized] = useState(false);
  const [revoked, setRevoked] = useState(false);

  const approvalCount = Object.values(approvals).filter(Boolean).length;
  const selectedProposal = INITIAL_PROPOSALS.find((p) => p.proposalId === selectedProposalId) ?? INITIAL_PROPOSALS[1];

  const receiptEntries: PrivacyReceiptEntryView[] = [
    {
      queryId: "elicit-goa-u1",
      field: "budget",
      levelLabel: "L2_BUCKET",
      purpose: "group_trip_elicit",
      recipient: "GroupOrchestrator",
      decision: revoked ? "deny" : "allow",
      timestamp: "2026-11-27 13:20 IST",
    },
    {
      queryId: "elicit-goa-u1",
      field: "health",
      levelLabel: "L0_NONE",
      purpose: "group_trip_elicit",
      recipient: "GroupOrchestrator",
      decision: "redact",
      timestamp: "2026-11-27 13:20 IST",
    },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-6 font-sans">
      <header className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4 mb-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-emerald-400">Bookit</h1>
          <p className="text-xs text-slate-400">Federated Zero-Trust Multiplayer Travel Agent</p>
        </div>
        <nav className="flex flex-wrap gap-2">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => setPage(item.id)}
              className={`px-3 py-1.5 rounded text-xs font-medium ${
                page === item.id ? "bg-emerald-500 text-slate-950" : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="max-w-6xl mx-auto">
        {page === "login" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 max-w-md">
            <h2 className="text-lg font-semibold mb-2">Passkey Authentication (WebAuthn)</h2>
            <p className="text-sm text-slate-400 mb-4">
              Authenticate your Personal Agent session. Passkey login does not grant booking consent.
            </p>
            <button
              onClick={() => setAuthenticated(true)}
              className="w-full py-2 rounded bg-emerald-500 text-slate-950 font-semibold"
            >
              {authenticated ? "Authenticated via Passkey (u1)" : "Sign In with Passkey"}
            </button>
          </section>
        )}

        {page === "pa_dashboard" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Personal Agent Dashboard (PA-u1)</h2>
              <button
                onClick={() => setVaultLocked((v) => !v)}
                className="px-3 py-1.5 rounded bg-amber-500 text-slate-950 text-xs font-semibold"
              >
                {vaultLocked ? "Unlock Vault for Trip" : "Lock Vault"}
              </button>
            </div>
            <p className="text-sm text-slate-300">
              Vault Status: <span className="font-mono text-emerald-400">{vaultLocked ? "LOCKED" : "UNLOCKED_FOR_TRIP"}</span>
            </p>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-sm">
              <div className="p-3 bg-slate-800 rounded">Budget (Personal → L2_BUCKET)</div>
              <div className="p-3 bg-slate-800 rounded">Diet (Personal → L2_BUCKET)</div>
              <div className="p-3 bg-slate-800 rounded">Health Notes (Secret → L0_NONE)</div>
            </div>
          </section>
        )}

        {page === "create_trip" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-4">
            <h2 className="text-lg font-semibold">Create Group Trip Brief</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
              <div className="p-3 bg-slate-800 rounded">Route: Bengaluru (BLR) → Goa (GOI)</div>
              <div className="p-3 bg-slate-800 rounded">Dates: 12 Dec – 17 Dec 2026 (IST)</div>
              <div className="p-3 bg-slate-800 rounded">Participants: 4 Friends (Invitations Token-Verified)</div>
              <div className="p-3 bg-slate-800 rounded">Budget Band: ₹10,000 – ₹15,000 / person</div>
            </div>
          </section>
        )}

        {page === "participation" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-3">
            <h2 className="text-lg font-semibold">Group Participation & Hub-and-Spoke Status</h2>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
              {["u1 (Asha)", "u2 (Ravi)", "u3 (Meera)", "u4 (Kiran)"].map((u) => (
                <div key={u} className="p-3 bg-slate-800 rounded border border-emerald-700/40">
                  <div className="font-semibold">{u}</div>
                  <div className="text-xs text-emerald-400">PA Connected • Blinded Capsule Sent</div>
                </div>
              ))}
            </div>
          </section>
        )}

        {page === "comparison" && (
          <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {INITIAL_PROPOSALS.map((p) => (
              <div
                key={p.proposalId}
                className={`p-5 rounded-xl border ${
                  selectedProposalId === p.proposalId ? "border-emerald-400 bg-slate-900" : "border-slate-800 bg-slate-900/60"
                }`}
              >
                <div className="text-xs font-mono text-emerald-400 mb-1">{p.tierLabel} (v{p.version})</div>
                <h3 className="font-semibold mb-2">{p.title}</h3>
                <p className="text-xs text-slate-300 mb-1">{p.flightSummary}</p>
                <p className="text-xs text-slate-300 mb-1">{p.staySummary}</p>
                <p className="text-xs text-slate-400 mb-3">{p.activitiesSummary}</p>
                <div className="text-sm font-bold mb-1">₹{p.perPersonCostInr.toLocaleString()} / person</div>
                <div className="text-xs text-slate-400 mb-3">
                  NSW Fairness: {p.nswScore} • Min Satisfaction: {p.leastMisery}
                </div>
                <button
                  onClick={() => setSelectedProposalId(p.proposalId)}
                  className="w-full py-1.5 rounded bg-emerald-500 text-slate-950 text-xs font-semibold"
                >
                  {selectedProposalId === p.proposalId ? "Selected for Approval" : "Select Option"}
                </button>
              </div>
            ))}
          </section>
        )}

        {page === "approval" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-4">
            <h2 className="text-lg font-semibold">Transaction-Bound Approval ({approvalCount} / 4 APPROVALS)</h2>
            <p className="text-xs font-mono text-slate-400">
              Bound Snapshot: {selectedProposal.snapshotHash} • Total Group: ₹{selectedProposal.totalGroupCostInr.toLocaleString()}
            </p>
            <div className="flex gap-2">
              {Object.keys(approvals).map((uid) => (
                <button
                  key={uid}
                  onClick={() => setApprovals((prev) => ({ ...prev, [uid]: !prev[uid] }))}
                  className={`px-3 py-1.5 rounded text-xs font-semibold ${
                    approvals[uid] ? "bg-emerald-500 text-slate-950" : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {uid}: {approvals[uid] ? "APPROVED" : "PENDING"}
                </button>
              ))}
            </div>
            <div className="pt-3 border-t border-slate-800 flex items-center gap-4">
              <button
                disabled={approvalCount < 4}
                onClick={() => setPayerAuthorized(true)}
                className="px-4 py-2 rounded bg-sky-500 disabled:bg-slate-700 text-slate-950 text-sm font-semibold"
              >
                {payerAuthorized ? "Payment Authorized by Instrument Owner" : "Authorize Payment (Separate Action)"}
              </button>
            </div>
          </section>
        )}

        {page === "privacy_receipt" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Verifiable Privacy Receipt</h2>
              <button
                onClick={() => setRevoked(true)}
                className="px-3 py-1.5 rounded bg-rose-500 text-white text-xs font-semibold"
              >
                {revoked ? "Consent Revoked" : "One-Tap Revoke Future Disclosure"}
              </button>
            </div>
            <div className="space-y-2 text-xs">
              {receiptEntries.map((e, i) => (
                <div key={i} className="p-3 bg-slate-800 rounded flex justify-between">
                  <span>{e.field} → {e.recipient} ({e.levelLabel})</span>
                  <span className="font-mono">{e.decision.toUpperCase()}</span>
                </div>
              ))}
            </div>
          </section>
        )}

        {page === "my_trips" && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-2">
            <h2 className="text-lg font-semibold">My Trips</h2>
            <div className="p-4 bg-slate-800 rounded text-sm">
              <div className="font-semibold">BLR → GOI • {selectedProposal.title}</div>
              <div className="text-xs text-slate-400">
                Status: {payerAuthorized && approvalCount === 4 ? "CONFIRMED" : "AWAITING_APPROVAL"}
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
