# Standards repository hardening (local contract)

Owner-approved workstream [#51](https://github.com/heatwaveqc/Tyr-Development-Standards/issues/51).
This is Standards-local administration; not a new consumer rule or a grant of
release/merge authority. The standalone provisioning script intentionally
excludes Standards. Follow existing [repository settings](repository-settings.md)
for the template baseline; adapt only the required context to this repository.

## Required validation

The local `.github/workflows/standards-gate.yml` emits `standards-required`
on every PR to main and every main push, including documentation-only changes. It also handles native
`merge_group: checks_requested` targeting main, once available and separately
activated. It verifies the exact prospective checkout and ordered PR parents;
on main pushes the before SHA must be an ancestor. For merge groups it binds
the event head/ref to the Actions SHA/ref and checkout, requires the event's
main base to be a distinct ancestor, records the exact Git tree, and evaluates
the full base-to-group delta (not merely the last PR). The existing dispatch
binding and all required checks are unchanged. It runs all discovered Python
regression suites in tests/ and scripts/ (Java 21 for the catalog tests), checks
embedded inventory parity, compiles Python tooling, and includes the existing
legacy Library Gradle test/jar command when Library or its workflow changes.
An unknown diff/identity or failed applicable step fails the job. Existing
path-filtered workflows retain their current purpose, including live lifecycle
reports; those reports are not the required context. Candidate tests are
read-only, checkout credentials not persisted, no deployment secrets or
privileged cache, third-party Actions pinned to reviewed commit SHAs in this
new gate. Do not use a path-filtered check or skipped job as required proof.

## Native queue source preparation (#135 / #51 / #48)

The source change alone neither activates nor accepts a native queue. Personal
ownership is not eligible for native merge queues. Keep existing protected
manual/legacy integration and revocation safeguards intact; no overlapping
write routes. Standards transfer remains held until reusable workflow caller
continuity and owner-bound trust transition are verified. After separately
approved eligible activation, verify actual reviewed group and main CI before
retiring the old route. Fixtures and ordinary PR/main CI cannot establish hosted
merge-group acceptance.

## Administrative handoff (owner-local gh CLI/Codex)

After this gate is merged and its exact current-main run is successful:
1. Read live repo, template Protect Main ruleset, current rulesets/classic
   protection, check-runs (including app ID and head SHA), and Actions settings.
   Stop on incompatible preexisting rules; do not replace or weaken them.
2. Create active Protect Main targeting only refs/heads/main, no bypass actors,
   deletion and non-fast-forward protections, PR required, and strict required
   status checks with the observed `standards-required` context from the
   GitHub Actions app (normally 15368). Preserve merge commits for ancestry.
   Follow the template's zero mandatory GitHub approving-review count for the
   single owner account; designated semantic review and exact candidate evidence
   remain mandatory. Do not enable native auto-merge or the executor.
3. Set Actions default permissions read, no Actions-created PR approval;
   restrict Actions to GitHub-owned and explicitly needed reviewed patterns
   (inspect actual uses in live workflows, include gradle/actions/* and needed
   Tyr reusable refs; do not allow all verified publishers). Check whether
   existing workflow pins are supported by the chosen allowlist. No blanket
   force-SHA-only admin toggle until existing reusable/tag references are
   migrated and tested. Do not break known consumer workflows.
4. Verify auto-delete of safely merged feature heads remains enabled; review
   outstanding branch dependencies per lifecycle before any cleanup. Read back
   exact settings, check protection enforcement and a harmless test PR if
   authorized. Do not probe with direct protected-main writes, add admin tokens
   to CI, change releases, delete refs, or modify other repositories.
   Record evidence and blockers in #51; update the local canonical settings mirror in [repository settings](repository-settings.md) after verified readback and integrate its scoped source change before completing the administrative task. Keep #48's write-mode pilot disabled.

Settings may require repository owner administration; normal connector writes
cannot configure these endpoints. Default token restrictions are not equivalent
to restricting an individual workflow's explicit permissions. Existing reusable
workflows have specific write jobs for authorized publication, extraction and
reconciliation and remain unchanged; current tag-based action references remain
technical debt to migrate separately. Workflow-source edits require independent
designated integration review and explicit scope; no assumed platform-enforced
file restriction or automatic approval of changed CI definitions. If file-level
rules are available and can be enforced without blocking legitimate maintenance,
evaluate them in a separate reviewed slice. Automated write-mode pilot must
independently corroborate trusted workflow identity and strict base/head
enforcement; an ordinary green check alone is not sufficient.
