# Existing standalone repository settings

Owner-local administration only. The connector and ordinary Actions token cannot safely perform repository administrator settings changes. Use GitHub CLI authenticated locally as heatwaveqc; never send tokens to a chat or put them in workflow secrets for this task.

From a checked-out Development Standards repository:
```powershell
python scripts/provision_repository_settings.py
python scripts/provision_repository_settings.py --apply
```

The first command is read-only. The second re-plans, prints exact operations and requires typing APPLY. Use repeated `--repo Tyr-Library` / `--repo Tyr-Utilities` etc. to limit the batch. The explicit allowlist contains Garden, Library, Traders, Prefab and Utilities; no modpack, Economy, Progression, concepts, template or standards changes. Reads the live owner-configured template's Protect Main and Actions policy, adds actual product-specific always-run checks from successful exact-main GitHub Actions evidence, creates missing standard status labels (using template colors if present; neutral fallback otherwise), preserves existing labels. Does not change auto-delete (already enabled), merge policy, release settings, immutability, license, environments, variables, refs, source, permissions of individual workflows or user credentials.

Fails closed on changed template policy, absent required green checks, other/classic rules or divergent selected Actions policy; never overwrite existing rules. Existing matching configurations are no-ops. It intentionally uses separate API calls, not an atomic transaction: an interrupted Actions policy change may require owner review in Settings > Actions > General, and a failed create-only operation requires readback, not blind retries. Inspect actual state after an error. No automatic release, retry, deletion or rollback that would weaken security. Owner must verify that existing local branches/PRs and dependencies permit these settings before applying.

GitHub API reference: https://docs.github.com/en/rest/repos/rules , https://docs.github.com/en/rest/actions/permissions , https://docs.github.com/en/rest/issues/labels .


## Release safeguards (separate from general settings)

Run the companion owner-local script to audit or provision the five existing standalone mods:

```powershell
python scripts/provision_release_settings.py
python scripts/provision_release_settings.py --apply
```

This enables release immutability and creates a missing main-only `tyr-release` deployment environment/branch rule. A new environment has no extra reviewer requirement; existing environment protection rules are preserved, and conflicting branch/tag policies stop for manual review. The immutable-release GET documents 404 for disabled; lack of admin access can also mask state, so the script verifies a successful enabled readback after PUT. It never interprets a denied request as successful configuration. Only established standalone products are included; template, modpacks (including mutable rolling channels), active migrations and concept repos remain excluded. No parallel administrative edits during execution.

The default run does **not** create or change `TYR_RELEASE_ENABLED`. Once the owner has established standing product distribution clearance in a product issue and the exact current source is covered (including reviewed material rights deltas), opt in **one product at a time**, e.g.:

```powershell
python scripts/provision_release_settings.py --repo Tyr-Library --enable-release --rights-issue 11
python scripts/provision_release_settings.py --repo Tyr-Library --enable-release --rights-issue 11 --apply
```

The example does not assert Library issue #11 is complete. The script requires explicit owner attestation of the displayed source SHA, exact green main checks, live main-only environment and immutable-release readback before initial opt-in. This is a one-time administrative safeguard, not recurring per-version rights approval; standing clearance and targeted rights-delta review follow [module releases](module-releases.md#standing-distribution-clearance-owner-decision-2026-12-02). It does not adjudicate copyright or substitute for documented rights clearance. Ordinary security provisioning never enables distribution. Existing true/false values are preserved unless individually authorized. No draft stage or public release is performed; all exact per-version release gates continue to apply.

The script uses GitHub's documented repository immutable-release, deployment environment/branch policy and Actions variable endpoints. All operations are owner-local; no new PAT/secret in CI. If administrative permissions are missing or a partial apply stops, inspect the live settings and repeat the read-only plan before another authorized apply.

## Integration executor configuration baseline (owner decision 2026-12-03)

For each opted-in target, document the actual owner-verified GitHub repository configuration in the existing local settings/authority document or reviewed executor config: target and ruleset/branch protection identity, active enforcement, strict required status contexts and their trusted app/workflow identity, required reviews, no unapproved bypass, non-fast-forward/deletion restrictions, verification date and evidence source. GitHub remains the enforcement authority. An authorized settings change must update/reconcile that baseline and affected executor config before automatic integration resumes. Verify at installation, change, detected inconsistency or incident; use ordinary runner observations where available. Do not require admin-level ruleset visibility on every routine transaction or inject administrative tokens; a missing or contradicted baseline, known drift or absent required check stops automation. No permission/settings change is authorized by this documentation. See the [authorized integration contract](../workflows/continuous-integration.md#authorized-integration-execution-owner-decision-2026-12-03).

## Canonical local settings mirror (owner decision 2026-12-03, #73)

For each Tyr repository, the canonical lookup is its own `docs/repository-settings.md`. Mirror every nonsecret repository/environment variable or administrative setting needed by tooling or agents that ordinary reader permissions cannot reliably obtain. Never copy secret values, tokens, passwords, credentials, arbitrary environment dumps or API responses; secret presence/authentication status only. Variables classified nonsecret must actually be safe to publish in that repository. No new authority to change settings, release, or merge is implied.

The authorized administrator (including Codex) owns **both** the GitHub settings change and the mirror reconciliation in the same administrative task. Read live state with appropriate existing authority, apply only the approved change, verify actual readback, record account/workstream, authorization and evidence issue/comment and UTC timestamp, then update the local Markdown via scoped reviewed source PR before declaring the task complete or resuming dependent automation. A request or intended setting is not a verified value. If the task is interrupted, record actual verified changes and any unknowns in the existing issue; stop dependent execution until reconciled. No blind retry or rollback. Manual/UI settings changes must follow the same contract. If an agent cannot read or change the setting, send the exact readback/reconciliation handoff to the owner-authorized administrator, not an invented value or a privileged token. Existing owner-local provisioning scripts remain dry-run/apply with readback; the executing Codex must complete this Markdown handoff for every affected repo, including verified preexisting values that are required but missing. Do not treat their final console success as mirror completion. Do not use a central cross-repository list as a substitute for local evidence.

Use one visible fenced JSON block between the `tyr-settings:begin/end` HTML comments in that Markdown; preserve other prose. See `templates/repository-settings.md` and `scripts/repository_settings_mirror.py`. Keys are explicit scopes: `repository.allow_merge_commit`, `actions.setting.default_workflow_permissions`, `actions.variable.TYR_RELEASE_ENABLED`, `environment.tyr-release.variable.NAME`, `actions.secret.CURSEFORGE_API_KEY`. Values are reviewed nonsecret scalars (booleans, bounded integers/strings, or null for a verified unset value) or a secret-presence boolean. Never use null for unknown/denied visibility. Complex protection rules remain in their reviewed settings/authority contract; add structured capability support separately when needed rather than dump arbitrary data. The first mirror entry uses actual readback, not template assumptions. An unverified value is absent from the mirror and must be reported unknown. GitHub remains authoritative: exact visible mismatch (including explicit false/null) stops affected automation; do not override with the mirror. A missing field may use a valid reviewed mirror only when the applicable workflow policy expressly permits absence-based fallback. An arbitrary API error is not proof of omission; native protection/release gates remain mandatory. Reading the mirror does not grant permission.

Helper: `python scripts/repository_settings_mirror.py --repo heatwaveqc/REPO --file /path/to/repo/docs/repository-settings.md validate` returns structure and content digest; `lookup KEY` returns value/provenance, optionally `--observed-json VALUE` for exact live comparison. Use `update KEY --receipt /path/to/verified-nonsecret-receipt.json --expected-digest DIGEST` to edit the local worktree only; obtain the digest from the validate command and record the actual administrator's verified evidence. The helper validates the supplied receipt, not the truth of its readback. Review/commit normally; reject stale, conflicting same-time or malformed receipts. New repos initialize an empty block using the template with the exact repository name. Existing repos adopt under the downstream review contract without inventing history. Tooling pins remain immutable; do not duplicate the mirror into unrelated config except a transitional reviewed compatibility projection; future adoption should consume the Markdown lookup directly.

### Verified local settings — Tyr-Development-Standards

[Verified transfer receipt](https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357): repository 1469500330, organization 365746652. Protect Main 28670522 retains strict `standards-required` (Actions app 15368), mandatory PR, no bypass/force/deletion. Native queue MERGE/ALLGREEN, concurrency 2, groups 1–2, wait 0, timeout 30 minutes. Both legacy controllers disabled, no outstanding grants. First actual native group and target readback is required before routine admission.

<!-- tyr-settings:begin -->
```json
{
  "schema": 1,
  "repository": "Tyr-Development/Tyr-Development-Standards",
  "settings": {
    "repository.allow_merge_commit": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "repository.allow_auto_merge": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "repository.allow_rebase_merge": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "repository.allow_squash_merge": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "repository.delete_branch_on_merge": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "repository.allow_update_branch": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": false
    },
    "actions.setting.enabled": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "actions.setting.allowed_actions": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": "selected"
    },
    "actions.setting.github_owned_allowed": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": true
    },
    "actions.setting.verified_allowed": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": false
    },
    "actions.setting.sha_pinning_required": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": false
    },
    "actions.setting.patterns_allowed_count": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": 1
    },
    "actions.setting.patterns_allowed_1": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": "gradle/actions/*"
    },
    "actions.setting.default_workflow_permissions": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": "read"
    },
    "actions.setting.can_approve_pull_request_reviews": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": false
    },
    "actions.setting.workflow_440036379_state": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": "disabled_manually"
    },
    "actions.setting.workflow_441014624_state": {
      "kind": "nonsecret",
      "verified_at": "2026-12-15T23:23:56Z",
      "verified_by": "heatwaveqc",
      "workstream": "Standards #135 final transfer",
      "authorization": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7751013312",
      "evidence": "https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357",
      "value": "disabled_manually"
    }
  }
}
```
<!-- tyr-settings:end -->

## Organization migration settings mirrors (#135)
After an approved transfer, create/reconcile the mirror using the verified current Tyr-Development repository name and fresh administrator readback. Use evidence in the current repository or the existing authoritative Development Standards repository; do not copy pre-transfer values into a current mirror without verification. Old mirrors with the former repository identity do not satisfy the current repository lookup. Preserve original historical records in GitHub/Git history. Parser support for the organization is not permission to change settings or activate any workflow.
