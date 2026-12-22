# Engineering

Deliver correct, maintainable and performant software that satisfies its intended requirements. Apply the relevant product profile and local contracts.

Prefer the minimum sufficient implementation, established interfaces and native platform capabilities. Add complexity for actual requirements or material risks, not speculative scenarios. Inspect relevant implementation, dependencies and the [class catalog](../docs/class-catalog.md) before introducing competing mechanisms. Keep ownership and dependency direction coherent.

Verify intended behavior with evidence and proportionate tests; preserve established contracts unless intentionally changing them. Record material architectural decisions and rationale. Resolve routine engineering decisions independently.

## Proportionate safeguards (owner decision, 2026-12-22)

A safeguard whose total cost exceeds the credible worst-case loss it is intended to prevent is a bad implementation of that safeguard. Redesign it; this does not imply abandoning prevention. Compare the incremental cost of the control (development, recurring agent usage, time, maintenance, delays, and foregone learning or opportunity) against the incremental avoided loss, including recovery, propagation and effects on others. Account for likelihood, detectability, reversibility, uncertainty and aggregate exposure; do not require false numerical precision or discount severe or irreversible consequences merely because they are unlikely.

Use the cheapest sufficient safeguard for the actual context. For bounded, observable, reversible failures, prefer inexpensive automated tests, native guarantees, monitoring, isolation and recovery over repeated preflight rehearsals that cost as much as failure itself. Once the relevant mechanics are demonstrated, graduate to the intended bounded pilot and learn from actual execution; a failed trial may be valuable evidence, provided it is identified and not misrepresented as success. Reassess temporary controls as evidence and exposure change. Required authorization, security, privacy, rights, financial and other consequential protections remain in force; propose a reviewed alternative rather than bypassing them. Do not create a new calculation or approval ritual for routine work; record material tradeoffs in the existing ledger.

## Design intent discovery (owner decision, 2026-12-09)

When unclear intent could materially change the solution, consult established decisions and reason about the purpose. Confirm the inferred rationale or ask a focused open question before committing to the affected design; inference, silence or approval of a different requirement does not establish confirmation. Challenge literal implementations that defeat the purpose, and propose better alternatives with tradeoffs. Obtain owner agreement before materially changing intent.

Record confirmed rationale and material operational objectives as verifiable acceptance constraints in the existing ledger (e.g. work that must not run between scheduled cycles, resource budgets and failure behavior). Test at the relevant composition boundary where practical. Review later slices against original intent. Do not repeatedly question settled rationale or routine decisions; consolidate questions and continue independent approved work.

## Modular extension contract (owner decision, 2026-12-01)

Use cohesive modules, explicit contracts and appropriate composition; prefer extensions that do not require unrelated core edits. Demonstrate extensibility where it is an actual requirement; test changes to public contracts and affected consumers. Do not require speculative extension frameworks or universal extension fixtures.

## Coherent delivery and same-repository tooling adoption (owner decision, 2026-12-04)

Follow [branch lifecycle](../workflows/branch-lifecycle.md) and [adoption](../workflows/adoption.md#same-repository-source-and-adoption).

## Licensing and attribution (owner decision, 2026-12-01)

Original Tyr software defaults to MIT where authorized. Preserve upstream/component licenses, copyright, notices, provenance and prior grants; review rights for source, assets and redistributed dependencies before licensing changes or distribution. Non-code content follows its applicable rights. Existing GPL-covered components retain their terms. Credit AI assistance without asserting legal authorship or imposing extra MIT restrictions. Product distribution enablement and actual release authorization remain separate; see applicable local attribution and release contracts.
