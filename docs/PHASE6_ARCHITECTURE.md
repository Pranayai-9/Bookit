# Phase 6 System Architecture, Data-Flow, Trust-Boundary & Booking State Diagrams

## 1. Complete System Architecture & Trust Boundaries

```
[React/TS/Tailwind UI (frontend/src/App.tsx)]
        │  HTTPS / WebAuthn Passkey + Transaction-Bound Consent
        ▼
[API Gateway (services/gateway/main.py)]  <-- Public Trust Boundary
        │  Bearer Workload JWT (service://hub)
        ▼
[Group Orchestrator (services/hub/main.py)] ──► [TravelSearchService (travel/search/search_service.py)]
        │                                              │  QuarantinedVendorParser (DATA_ONLY)
        │  Star Topology: PA_i <-> Hub ONLY            ▼
        ├──► [PA-u1..u4] ──► [Sealed Vault + KMS]     [Duffel Flights/Stays + Mock Ecosystem]
        │
        ▼
[LiveBookingSaga (travel/booking/live_saga.py)]
  ├── Revalidate Flight Offer + Final Stay Quote
  ├── Verify 4-of-4 Passkey Consent + Separate Payer Authorization
  └── Hold-First (if supported) OR Instant Order (after consent) -> Reconcile -> Compensate
```

## 2. Booking Transaction State Diagram

```
OFFER_SELECTED ──► PRICE_REVALIDATION
                        │
          ┌─────────────┴─────────────┐
   (Price Changed)             (Price Validated)
          │                           │
          ▼                           ▼
   CONSENT_PENDING ◄──(Missing)── CONSENT_COMPLETE ──► PAYMENT_AUTHORIZED
                                                              │
                                          ┌───────────────────┴───────────────────┐
                                  (Hold Supported)                         (Instant Only)
                                          │                                       │
                                          ▼                                       ▼
                                    HOLD_PENDING ──► HELD ──► COMMIT_PENDING ◄────┘
                                                                    │
                                                  ┌─────────────────┼─────────────────┐
                                          (Confirmed)        (HTTP 500/Timeout)  (Stay Failed)
                                                  │                 │                 │
                                                  ▼                 ▼                 ▼
                                         BOOKING_CONFIRMED  RECONCILIATION_PENDING  COMPENSATION_PENDING
                                                                                      │
                                                                          ┌───────────┴───────────┐
                                                                    (Cancel OK)             (Cancel Failed)
                                                                          ▼                       ▼
                                                                    COMPENSATED      MANUAL_INTERVENTION_REQUIRED
```
