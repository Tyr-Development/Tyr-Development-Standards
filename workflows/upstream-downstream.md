# Upstream/downstream feature development

Design downstream-to-upstream; implement and integrate upstream-to-downstream. Ownership follows the feature; release authority follows each repository ([#32](https://github.com/heatwaveqc/Tyr-Development-Standards/issues/32)).

## Ownership and boundaries

The requesting consumer owns parent acceptance; the feature writer coordinates approved delivery across repositories under the shared core and local contracts. Link independently actionable slices with owner, dependency, acceptance and evidence in the existing ledger. Do not hide unrelated ready work.

Requirements flow upstream; dependencies flow toward providers. Library owns genuinely reusable neutral mechanisms with demonstrated consumer need; product mods own domain behavior/APIs and packs own their configuration, balance, data and content. No circular dependencies, shadow implementations or duplicate shaded libraries. Reuse existing contracts.

## Contract first; integration in dependency order

1. Define consumer behavior, acceptance and narrow upstream API/semantics before dependent implementation.
2. Verify upstream changes under applicable review and CI. Library or a product dependency need not be independently playable; do not require downstream runtime acceptance before the dependency exists.
3. Integrate and, if needed, obtain a new immutable verified dependency release under [module releases](../docs/module-releases.md), including exact main CI, standing rights clearance and reviewed rights deltas, explicit version-specific staging authority, owner publication and verification. An opted-in product may instead use the [single exact development grant](../docs/module-releases.md#single-authorization-for-development-prereleases-63) for publication and verification. Record untested runtime behavior and linked consumer QA. No unrequested publication, build or boot.
4. Parallel downstream work may use an agreed API or approved exact candidate source/artifact isolated from accepted baselines. Before accepted integration/release, compile/test against the actual verified immutable upstream artifact. Record version, URL, source SHA, digest and public receipt. Native compatibility ranges differ from exact tested pins. Repeat gates for changed intermediate products.
5. Integrate consumer configuration/pins and validate the end-to-end dependency chain under authorized [QA](qa.md) and the product profile. Source and artifact slices can complete independently; parent acceptance requires actual consumer behavior.

## Handoff and feedback

Use linked human-readable cross-repository dependencies and artifact receipts; machine-readable `depends_on` remains same-repository only. Record blockers, owner and next action. Route upstream defects to the owning layer, add relevant regression evidence and repeat affected release/pin/QA gates. Never replace released artifacts or silently change pins. For breaking changes assess migrations, deprecation and compatibility; rollback only to compatible verified artifacts/config/data.
