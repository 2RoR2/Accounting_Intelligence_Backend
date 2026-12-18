# 0005. Synthetic data only until SAIC approves a host

- Status: accepted, in force
- Date: 2026-12-16
- Decided by: Jonathan, in the agreed agentic plan (decisions 4.2 and 4.6 point 8); the plan is not in the
  repository, and this record carries the decision

## Context

SAIC has not chosen a production host or an account owner. The staging hosts (Render and Neon, an Oracle
server or a team laptop) sit outside SAIC's control, some outside Malaysia, and the free model tiers may keep
what they are sent. Real client documents hold personal and financial data covered by Malaysia's PDPA.

## Decision

The system is built, tested and shown on synthetic data only: the company packs
(`docs/COMPANY_PACKS.md`), the labelled public documents in `ai/` and generated documents. No package reads,
stores or tests with a real client document. Synthetic emails are plus-addresses on a team-owned inbox. This
holds until SAIC formally approves a host.

## Consequences

- A model service abroad is acceptable for now, because nothing real reaches it.
- Accuracy numbers come from synthetic and public documents and must say so; real-document results wait for
  SAIC.
- Moving to real data needs a new record: the approved host, the data agreement and a paid model tier or a
  local model.
