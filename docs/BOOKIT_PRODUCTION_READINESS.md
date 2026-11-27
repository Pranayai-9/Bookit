# Bookit Production Readiness Checklist

## Release Gate Requirements (Before Switching from Sandbox to Live Payments)
1. **Vendor Production Access**: Obtain Duffel Flights & Stays production tokens and verify live `create_hold`, `request_final_quote`, and `cancel_order` behavior.
2. **Payment Service Provider**: Wire tokenized/hosted PSP checkout so neither Hub, PAs, nor LLMs ever handle raw card numbers or CVVs.
3. **Database & KMS**: Run `alembic upgrade head` against PostgreSQL 16 with `FORCE ROW LEVEL SECURITY` and `bookit_app` role; configure Google Cloud KMS + Secret Manager.
4. **Frontend Build & E2E**: Run `npm install && npm run build` in `frontend/` and execute Playwright browser E2E tests against the Gateway.
5. **Legal & Compliance Review**: Review privacy notices, consent records, retention schedules, and processor inventories against India's DPDP Act & Rules commencement schedule.
