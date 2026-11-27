import React, { useMemo, useState } from "react";
import { Badge } from "./components/Badge";
import { GROUP_PARTICIPANTS, INITIAL_PREFERENCES, INITIAL_PROPOSALS } from "./data/mockTrip";
import { PageId, PersonalPreferenceItem, PrivacyReceiptEntryView, SocialContext } from "./types";

const NAV_ITEMS: { id: PageId; step: string; label: string; subtitle: string }[] = [
  { id: "login", step: "01", label: "Passkey Identity", subtitle: "WebAuthn session" },
  { id: "pa_dashboard", step: "02", label: "Personal Agent", subtitle: "Sealed vault & norms" },
  { id: "create_trip", step: "03", label: "Create Group Trip", subtitle: "Trip brief & invites" },
  { id: "participation", step: "04", label: "Group Mesh", subtitle: "Hub-and-spoke status" },
  { id: "comparison", step: "05", label: "Top-3 Itineraries", subtitle: "Nash Social Welfare" },
  { id: "approval", step: "06", label: "4/4 Approval", subtitle: "Snapshot & payment" },
  { id: "privacy_receipt", step: "07", label: "Privacy Receipt", subtitle: "Audit & one-tap revoke" },
  { id: "my_trips", step: "08", label: "My Trips", subtitle: "Confirmed bookings" },
];

export function App() {
  const [page, setPage] = useState<PageId>("comparison");
  const [authenticated, setAuthenticated] = useState(true);
  const [vaultLocked, setVaultLocked] = useState(false);
  const [socialContext, setSocialContext] = useState<SocialContext>("FRIENDS");
  const [preferences, setPreferences] = useState<PersonalPreferenceItem[]>(INITIAL_PREFERENCES);

  const [origin, setOrigin] = useState("Bengaluru (BLR)");
  const [destination, setDestination] = useState("Goa (GOI)");
  const [dates, setDates] = useState("12 Dec – 17 Dec 2026 (IST)");
  const [budgetBand, setBudgetBand] = useState("₹10,000 – ₹15,000 / person");
  const [tripCreated, setTripCreated] = useState(true);

  const [selectedProposalId, setSelectedProposalId] = useState("gp_opt_b");
  const [priceDriftInr, setPriceDriftInr] = useState(0);
  const [approvals, setApprovals] = useState<Record<string, boolean>>({
    u1: true,
    u2: true,
    u3: true,
    u4: false,
  });
  const [payerAuthorized, setPayerAuthorized] = useState(false);
  const [revoked, setRevoked] = useState(false);

  const selectedProposal = useMemo(
    () => INITIAL_PROPOSALS.find((p) => p.proposalId === selectedProposalId) ?? INITIAL_PROPOSALS[1],
    [selectedProposalId]
  );

  const effectiveTotalInr = selectedProposal.totalGroupCostInr + priceDriftInr;
  const effectiveSnapshotHash =
    priceDriftInr === 0 ? selectedProposal.snapshotHash : `${selectedProposal.snapshotHash}-drift-${priceDriftInr}`;
  const approvalCount = Object.values(approvals).filter(Boolean).length;

  const triggerPriceDrift = () => {
    setPriceDriftInr((prev) => (prev === 0 ? 3200 : 0));
    setApprovals({ u1: false, u2: false, u3: false, u4: false });
    setPayerAuthorized(false);
  };

  const effectiveLevel = (item: PersonalPreferenceItem) => {
    if (item.sensitivity === "SECRET") return "L0_NONE";
    if (socialContext === "COLLEAGUES" && item.baseLevel === "L2_BUCKET") return "L1_FEASIBILITY";
    return item.baseLevel;
  };

  const receiptEntries: PrivacyReceiptEntryView[] = [
    {
      queryId: "elicit-goa-u1",
      field: "budget",
      levelLabel: socialContext === "COLLEAGUES" ? "L1_FEASIBILITY" : "L2_BUCKET",
      purpose: "group_trip_elicit",
      recipient: "GroupOrchestrator (hub)",
      decision: revoked ? "deny" : "allow",
      timestamp: "2026-11-27 14:20 IST",
    },
    {
      queryId: "elicit-goa-u1",
      field: "diet",
      levelLabel: socialContext === "COLLEAGUES" ? "L1_FEASIBILITY" : "L2_BUCKET",
      purpose: "group_trip_elicit",
      recipient: "GroupOrchestrator (hub)",
      decision: revoked ? "deny" : "allow",
      timestamp: "2026-11-27 14:20 IST",
    },
    {
      queryId: "elicit-goa-u1",
      field: "health",
      levelLabel: "L0_NONE",
      purpose: "group_trip_elicit",
      recipient: "GroupOrchestrator (hub)",
      decision: "redact",
      timestamp: "2026-11-27 14:20 IST",
    },
  ];

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Left Sidebar */}
      <aside className="lg:w-72 shrink-0 border-b lg:border-b-0 lg:border-r border-slate-800/80 bg-slate-900/60 backdrop-blur-xl p-5 flex flex-col justify-between">
        <div>
          <div className="flex items-center gap-3 pb-5 mb-5 border-b border-slate-800/80">
            <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-emerald-400 to-sky-500 flex items-center justify-center text-slate-950 font-bold text-lg shadow-lg shadow-emerald-500/20">
              B
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-white">Bookit</h1>
              <p className="text-xs text-slate-400">Zero-Trust Multiplayer Travel</p>
            </div>
          </div>

          <nav className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-1 gap-1.5">
            {NAV_ITEMS.map((item) => {
              const active = page === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setPage(item.id)}
                  className={`w-full text-left px-3 py-2.5 rounded-lg transition-all flex items-center gap-3 ${
                    active
                      ? "bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 shadow-sm"
                      : "border border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                  }`}
                >
                  <span
                    className={`font-mono text-xs px-1.5 py-0.5 rounded ${
                      active ? "bg-emerald-500 text-slate-950 font-semibold" : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {item.step}
                  </span>
                  <div className="min-w-0">
                    <div className="text-xs font-semibold truncate">{item.label}</div>
                    <div className="text-[11px] text-slate-500 truncate hidden lg:block">{item.subtitle}</div>
                  </div>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="hidden lg:block pt-5 mt-6 border-t border-slate-800/80 space-y-2 text-xs text-slate-400">
          <div className="flex items-center justify-between">
            <span>Topology</span>
            <Badge tone="emerald">PA ↔ Hub Only</Badge>
          </div>
          <div className="flex items-center justify-between">
            <span>Consensus</span>
            <span className="font-mono text-slate-300">Nash Social Welfare</span>
          </div>
          <div className="flex items-center justify-between">
            <span>Audit Chain</span>
            <Badge tone="sky">SHA-256 Verified</Badge>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Status Header */}
        <header className="border-b border-slate-800/80 bg-slate-900/40 backdrop-blur px-6 py-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-xs uppercase tracking-wider text-slate-400">Active Trip Workspace</div>
            <div className="text-base font-semibold text-white">
              {origin} → {destination} · <span className="text-slate-400 font-normal">{dates}</span>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={authenticated ? "emerald" : "rose"}>
              {authenticated ? "Passkey: u1 (Asha)" : "Unauthenticated"}
            </Badge>
            <Badge tone={vaultLocked ? "amber" : "emerald"}>
              Vault: {vaultLocked ? "LOCKED" : "UNLOCKED_FOR_TRIP"}
            </Badge>
            <Badge tone={approvalCount === 4 ? "emerald" : "sky"}>
              Approvals: {approvalCount} / 4
            </Badge>
          </div>
        </header>

        <main className="flex-1 p-6 max-w-6xl w-full mx-auto space-y-6">
          {/* PAGE 1: LOGIN & PASSKEY IDENTITY */}
          {page === "login" && (
            <section className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-4">
                <Badge tone="sky">WebAuthn / FIDO2</Badge>
                <h2 className="text-xl font-bold">Passkey Authentication</h2>
                <p className="text-sm text-slate-400 leading-relaxed">
                  Sign in with your hardware passkey to unlock your Personal Agent session. Authentication establishes
                  session identity only—it never grants automatic booking or payment consent.
                </p>
                <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 text-xs font-mono space-y-1">
                  <div>RP ID: bookit.local</div>
                  <div>Principal: spiffe://bookit.local/pa/u1</div>
                  <div>Session Scope: UNLOCKED_FOR_TRIP (TTL 900s)</div>
                </div>
                <button
                  onClick={() => setAuthenticated((a) => !a)}
                  className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm transition"
                >
                  {authenticated ? "Authenticated via Passkey ✓ (Click to Sign Out)" : "Authenticate with Passkey"}
                </button>
              </div>
              <div className="bg-slate-900/50 border border-slate-800 rounded-2xl p-6 space-y-3">
                <h3 className="text-sm font-semibold text-slate-200">Zero-Trust Identity Guarantees</h3>
                <ul className="text-sm text-slate-400 space-y-2.5 list-disc pl-4">
                  <li>Per-user AES-256-GCM DEK wrapped by KMS KEK; Hub has zero vault credentials.</li>
                  <li>Transaction-bound passkey challenges bind to immutable itinerary snapshot hashes.</li>
                  <li>Separate payment-instrument owner authorization required before any charge.</li>
                </ul>
              </div>
            </section>
          )}

          {/* PAGE 2: PERSONAL AGENT DASHBOARD */}
          {page === "pa_dashboard" && (
            <section className="space-y-6">
              <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h2 className="text-xl font-bold">Personal Agent Vault (PA-u1)</h2>
                  <p className="text-sm text-slate-400">
                    Deterministic Disclosure Gate enforces L0–L3 caps before any capsule leaves your PA.
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <select
                    value={socialContext}
                    onChange={(e) => setSocialContext(e.target.value as SocialContext)}
                    className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs font-semibold text-slate-200"
                  >
                    <option value="FRIENDS">Context: FRIENDS</option>
                    <option value="FAMILY">Context: FAMILY</option>
                    <option value="COLLEAGUES">Context: COLLEAGUES</option>
                  </select>
                  <button
                    onClick={() => setVaultLocked((v) => !v)}
                    className={`px-4 py-2 rounded-lg text-xs font-semibold transition ${
                      vaultLocked
                        ? "bg-emerald-500 text-slate-950 hover:bg-emerald-400"
                        : "bg-amber-500 text-slate-950 hover:bg-amber-400"
                    }`}
                  >
                    {vaultLocked ? "Unlock Vault" : "Lock Vault Now"}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {preferences.map((pref) => {
                  const lvl = effectiveLevel(pref);
                  return (
                    <div key={pref.id} className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 flex justify-between items-start gap-4">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-sm">{pref.label}</span>
                          <Badge tone={pref.sensitivity === "SECRET" ? "rose" : "slate"}>{pref.sensitivity}</Badge>
                        </div>
                        <p className="text-xs text-slate-400">
                          {vaultLocked ? "[ENCRYPTED — VAULT LOCKED]" : pref.valueSummary}
                        </p>
                        <div className="text-[11px] font-mono text-emerald-400 pt-1">
                          Outbound Gate Cap: {lvl}
                        </div>
                      </div>
                      {pref.sensitivity !== "SECRET" && (
                        <button
                          onClick={() => setPreferences((prev) => prev.filter((p) => p.id !== pref.id))}
                          className="text-xs text-rose-400 hover:text-rose-300 px-2 py-1 rounded bg-rose-500/10"
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* PAGE 3: CREATE GROUP TRIP */}
          {page === "create_trip" && (
            <section className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-5 max-w-3xl">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold">Create Group Trip Brief</h2>
                {tripCreated && <Badge tone="emerald">Session Active: trip_goa_2026</Badge>}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
                <label className="space-y-1">
                  <span className="text-xs text-slate-400">Origin City</span>
                  <input
                    value={origin}
                    onChange={(e) => setOrigin(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-slate-100"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-xs text-slate-400">Destination</span>
                  <input
                    value={destination}
                    onChange={(e) => setDestination(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-slate-100"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-xs text-slate-400">Travel Dates (IST)</span>
                  <input
                    value={dates}
                    onChange={(e) => setDates(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-slate-100"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-xs text-slate-400">Target Budget Band</span>
                  <input
                    value={budgetBand}
                    onChange={(e) => setBudgetBand(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-slate-100"
                  />
                </label>
              </div>
              <div className="flex items-center justify-between pt-2">
                <span className="text-xs text-slate-400">
                  Participants join via signed invitation tokens (never arbitrary email lookup).
                </span>
                <button
                  onClick={() => {
                    setTripCreated(true);
                    setPage("participation");
                  }}
                  className="px-5 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm"
                >
                  Launch Group Consultation →
                </button>
              </div>
            </section>
          )}

          {/* PAGE 4: GROUP PARTICIPATION */}
          {page === "participation" && (
            <section className="space-y-5">
              <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-xl font-bold">Hub-and-Spoke Group Mesh</h2>
                    <p className="text-sm text-slate-400">
                      Each Personal Agent scores candidates locally against private memory and returns only blinded scores.
                    </p>
                  </div>
                  <Badge tone="emerald">4 / 4 PAs Connected</Badge>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                  {GROUP_PARTICIPANTS.map((p) => (
                    <div key={p.id} className="bg-slate-950/80 border border-slate-800 rounded-xl p-4 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-sm">{p.name}</span>
                        <span className="font-mono text-xs text-emerald-400">{p.id}</span>
                      </div>
                      <div className="text-xs text-slate-400">{p.role}</div>
                      <div className="pt-2 flex items-center justify-between border-t border-slate-800/80">
                        <Badge tone="emerald">{p.paStatus}</Badge>
                        <span className="font-mono text-[11px] text-slate-400">{p.capsuleLevel}</span>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="p-3.5 rounded-xl bg-sky-500/10 border border-sky-500/30 text-xs text-sky-200">
                  Anonymous Compromise Engine: Zero raw personal constraints or individual vetoes are exposed to peers.
                </div>
              </div>
            </section>
          )}

          {/* PAGE 5: TOP-3 ITINERARY COMPARISON */}
          {page === "comparison" && (
            <section className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-xl font-bold">Top-3 Feasible Itineraries</h2>
                  <p className="text-sm text-slate-400">
                    Ranked deterministically by Nash Social Welfare &amp; Least-Misery equity across all 4 Personal Agents.
                  </p>
                </div>
                <button
                  onClick={() => setPage("approval")}
                  className="px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs"
                >
                  Proceed to 4/4 Approval →
                </button>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                {INITIAL_PROPOSALS.map((p) => {
                  const isSelected = selectedProposalId === p.proposalId;
                  return (
                    <div
                      key={p.proposalId}
                      className={`rounded-2xl p-5 border flex flex-col justify-between transition-all ${
                        isSelected
                          ? "bg-slate-900 border-emerald-400 shadow-lg shadow-emerald-500/10"
                          : "bg-slate-900/60 border-slate-800 hover:border-slate-700"
                      }`}
                    >
                      <div className="space-y-3">
                        <div className="flex items-center justify-between gap-2">
                          <Badge tone={p.tierLabel === "OPTION_B_BALANCED" ? "emerald" : "sky"}>
                            {p.badgeText}
                          </Badge>
                          <span className="font-mono text-[11px] text-slate-500">v{p.version}</span>
                        </div>
                        <h3 className="text-base font-bold text-white">{p.title}</h3>
                        <div className="space-y-1.5 text-xs text-slate-300 bg-slate-950/60 p-3 rounded-xl border border-slate-800/80">
                          <div><span className="text-slate-500">Flight:</span> {p.flightSummary}</div>
                          <div><span className="text-slate-500">Stay:</span> {p.staySummary}</div>
                          <div><span className="text-slate-500">Activities:</span> {p.activitiesSummary}</div>
                          <div className="text-slate-400 pt-1 border-t border-slate-800">{p.cancellationPolicy}</div>
                        </div>

                        <div className="grid grid-cols-2 gap-2 pt-1">
                          <div className="bg-slate-950/60 rounded-lg p-2.5 border border-slate-800/80">
                            <div className="text-[11px] text-slate-400">Per Person</div>
                            <div className="text-base font-bold text-white">₹{p.perPersonCostInr.toLocaleString()}</div>
                          </div>
                          <div className="bg-slate-950/60 rounded-lg p-2.5 border border-slate-800/80">
                            <div className="text-[11px] text-slate-400">Group Total (4)</div>
                            <div className="text-base font-bold text-slate-200">₹{p.totalGroupCostInr.toLocaleString()}</div>
                          </div>
                        </div>

                        <div className="space-y-1.5 pt-1">
                          <div className="flex justify-between text-xs">
                            <span className="text-slate-400">NSW Fairness</span>
                            <span className="font-mono text-emerald-400">{(p.nswScore * 100).toFixed(0)}%</span>
                          </div>
                          <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                            <div className="h-full bg-emerald-400 rounded-full" style={{ width: `${p.nswScore * 100}%` }} />
                          </div>
                          <div className="flex justify-between text-[11px] text-slate-400 pt-1">
                            <span>Individual: {Object.entries(p.individualScores).map(([k, v]) => `${k}:${Math.round(v * 100)}%`).join(" · ")}</span>
                          </div>
                        </div>

                        <p className="text-xs text-slate-400 italic">{p.tradeOffs}</p>
                      </div>

                      <button
                        onClick={() => setSelectedProposalId(p.proposalId)}
                        className={`mt-4 w-full py-2.5 rounded-xl text-xs font-semibold transition ${
                          isSelected
                            ? "bg-emerald-500 text-slate-950"
                            : "bg-slate-800 text-slate-200 hover:bg-slate-700"
                        }`}
                      >
                        {isSelected ? "Selected for Group Approval ✓" : "Select This Itinerary"}
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* PAGE 6: TRANSACTION-BOUND 4/4 APPROVAL */}
          {page === "approval" && (
            <section className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-xl font-bold">Transaction-Bound Group Approval ({approvalCount} / 4 APPROVALS)</h2>
                  <p className="text-sm text-slate-400">
                    Each participant signs the exact itinerary snapshot hash. Any price or itinerary change invalidates prior approvals.
                  </p>
                </div>
                <button
                  onClick={triggerPriceDrift}
                  className="px-3 py-1.5 rounded-lg bg-amber-500/15 border border-amber-500/40 text-amber-300 text-xs font-semibold hover:bg-amber-500/25"
                >
                  {priceDriftInr === 0 ? "Simulate Vendor Price Drift (+₹3,200)" : "Reset Price Drift"}
                </button>
              </div>

              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 flex flex-wrap justify-between gap-4 text-xs font-mono">
                <div>Selected: <span className="text-white font-sans font-semibold">{selectedProposal.title}</span></div>
                <div>Snapshot: <span className="text-sky-400">{effectiveSnapshotHash}</span></div>
                <div>Total: <span className="text-emerald-400">₹{effectiveTotalInr.toLocaleString()}</span></div>
              </div>

              {priceDriftInr > 0 && (
                <div className="p-3.5 rounded-xl bg-rose-500/15 border border-rose-500/40 text-xs text-rose-200">
                  Price revalidation detected +₹{priceDriftInr.toLocaleString()} vendor change. All prior 4/4 approvals were automatically invalidated.
                </div>
              )}

              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {Object.entries(approvals).map(([uid, ok]) => (
                  <button
                    key={uid}
                    onClick={() => setApprovals((prev) => ({ ...prev, [uid]: !prev[uid] }))}
                    className={`p-4 rounded-xl border text-left transition ${
                      ok
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                        : "bg-slate-950 border-slate-800 text-slate-400 hover:border-slate-700"
                    }`}
                  >
                    <div className="font-mono text-xs mb-1">{uid}</div>
                    <div className="text-sm font-semibold">{ok ? "Passkey Approved ✓" : "Tap to Approve"}</div>
                  </button>
                ))}
              </div>

              <div className="pt-4 border-t border-slate-800 flex flex-wrap items-center justify-between gap-4">
                <div className="text-xs text-slate-400">
                  Payment authorization is separate from 4/4 group consent and executed via hosted PSP token.
                </div>
                <button
                  disabled={approvalCount < 4}
                  onClick={() => setPayerAuthorized(true)}
                  className="px-5 py-2.5 rounded-xl bg-sky-500 hover:bg-sky-400 disabled:bg-slate-800 disabled:text-slate-500 text-slate-950 font-semibold text-sm transition"
                >
                  {payerAuthorized ? "Payment Authorized by Instrument Owner ✓" : "Authorize Payment (Separate Action)"}
                </button>
              </div>
            </section>
          )}

          {/* PAGE 7: PRIVACY RECEIPT */}
          {page === "privacy_receipt" && (
            <section className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-xl font-bold">Verifiable Privacy Receipt</h2>
                  <p className="text-sm text-slate-400">
                    Backed by SHA-256 hash-chained audit logs. Revoking stops future disclosures without silently cancelling confirmed tickets.
                  </p>
                </div>
                <button
                  onClick={() => setRevoked((r) => !r)}
                  className={`px-4 py-2 rounded-xl text-xs font-semibold transition ${
                    revoked ? "bg-slate-800 text-slate-200" : "bg-rose-500 hover:bg-rose-400 text-white"
                  }`}
                >
                  {revoked ? "Consent Revoked (Click to Restore)" : "One-Tap Revoke Future Disclosure"}
                </button>
              </div>

              <div className="overflow-x-auto border border-slate-800 rounded-xl">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-950 text-slate-400 uppercase font-mono">
                    <tr>
                      <th className="p-3">Field</th>
                      <th className="p-3">Level</th>
                      <th className="p-3">Recipient</th>
                      <th className="p-3">Purpose</th>
                      <th className="p-3">Timestamp</th>
                      <th className="p-3">Decision</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {receiptEntries.map((e, i) => (
                      <tr key={i} className="bg-slate-900/50">
                        <td className="p-3 font-semibold text-white">{e.field}</td>
                        <td className="p-3 font-mono text-sky-300">{e.levelLabel}</td>
                        <td className="p-3 text-slate-300">{e.recipient}</td>
                        <td className="p-3 text-slate-400">{e.purpose}</td>
                        <td className="p-3 font-mono text-slate-400">{e.timestamp}</td>
                        <td className="p-3">
                          <Badge tone={e.decision === "allow" ? "emerald" : e.decision === "redact" ? "amber" : "rose"}>
                            {e.decision.toUpperCase()}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* PAGE 8: MY TRIPS */}
          {page === "my_trips" && (
            <section className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold">My Trips</h2>
                <Badge tone={payerAuthorized && approvalCount === 4 ? "emerald" : "amber"}>
                  {payerAuthorized && approvalCount === 4 ? "BOOKING_CONFIRMED" : "CONSENT_PENDING"}
                </Badge>
              </div>
              <div className="p-5 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2 text-sm">
                <div className="font-bold text-white">{origin} → {destination} · {selectedProposal.title}</div>
                <div className="text-xs text-slate-400">{selectedProposal.flightSummary}</div>
                <div className="text-xs text-slate-400">{selectedProposal.staySummary}</div>
                <div className="text-xs text-slate-500 pt-2 border-t border-slate-800">
                  Cancellation: {selectedProposal.cancellationPolicy} · Total: ₹{effectiveTotalInr.toLocaleString()}
                </div>
              </div>
            </section>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
