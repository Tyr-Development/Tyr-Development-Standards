#!/usr/bin/env python3
"""Narrow owner-authorized module release dispatch; never execute comment text."""
import datetime as dt
import json
import os
import re
import subprocess

from tyr_repository_identity import (
    HUMAN_LOGIN as OWNER, HUMAN_ID as OWNER_ID, namespace, owner_matches,
    validate_environment, human, authorized_comment, corroborated_comment, authorized_dispatch_actor,
)
SHA = r"[0-9a-f]{40}"
NUMBER = r"[1-9][0-9]*"
ACTIVE = ("queued", "in_progress", "waiting", "pending", "requested")
WORKFLOW = ".github/workflows/release.yml"

def require(ok, message):
    if not ok:
        raise ValueError(message)

def owner(user):
    return human(user)

def parse(body, e=None):
    import module_release as release
    publish = re.fullmatch(r"/tyr publish-dev ("+SHA+r") ([0-9.]+(?:-dev)?) ("+NUMBER+r") ("+NUMBER+r") rights-unchanged", body.strip())
    if publish:
        sha, version, run, attempt = publish.groups()
        return dict(mode="publish-dev", source_sha=sha, version=release.dev_release_version(e or {}, version),
                    ci_run_id=run, ci_attempt=int(attempt))
    match = re.fullmatch(r"/tyr (check|stage) ("+SHA+r") ([A-Za-z0-9.-]+) ("+NUMBER+r")", body.strip())
    require(match, "Expected /tyr check|stage <SHA> <version> <CI-run-ID>")
    mode, sha, version, run = match.groups()
    release.valid_version(version)
    return dict(mode=mode, source_sha=sha, version=version, ci_run_id=run)

def console(repo, issue):
    namespace(repo)
    require(re.fullmatch(NUMBER, str(issue)), "Invalid console issue")

def live_comment(api, repo, issue, comment_id, now, expected=None, *, event_created_at=None, e=None):
    console(repo, issue)
    require(re.fullmatch(NUMBER, str(comment_id)), "Invalid comment ID")
    c = api(f"repos/{repo}/issues/comments/{comment_id}")
    # Report only fixed field names, never raw payloads, credentials or bodies.
    require(c.get("id") == int(comment_id), "Comment provenance: ID mismatch")
    require(c.get("issue_url") == f"https://api.github.com/repos/{repo}/issues/{issue}", "Comment provenance: console URL mismatch")
    require(human(c.get("user", {})), "Comment provenance: human identity mismatch")
    require(corroborated_comment(repo, c), "Comment provenance: REST association mismatch")
    require(isinstance(c.get("created_at"), str) and c["created_at"] == c.get("updated_at"), "Comment provenance: edited or missing timestamp")
    require(event_created_at is None or c["created_at"] == event_created_at, "Comment provenance: event timestamp mismatch")
    require(expected is None or c["body"] == expected, "Comment body changed")
    timestamp = dt.datetime.fromisoformat(c["created_at"].replace("Z", "+00:00"))
    require(dt.timedelta(0) <= now-timestamp <= dt.timedelta(minutes=30), "Request expired; obtain fresh approval")
    i = api(f"repos/{repo}/issues/{issue}")
    require(i["state"] == "open" and not i.get("pull_request"), "Console not an open ordinary issue")
    return parse(c["body"], e)

def validate_event(event, repo, issue, e=None):
    console(repo, issue)
    r, i, c = event["repository"], event["issue"], event["comment"]
    require(event["action"] == "created" and r["full_name"] == repo and owner_matches(repo, r["owner"]) and i["number"] == int(issue) and i["state"] == "open" and not i.get("pull_request") and authorized_comment(repo, c) and owner(event["sender"]) and isinstance(c["id"], int), "Untrusted dispatch event")
    return parse(c["body"], e)

def receipt_ref(comment_id):
    require(re.fullmatch(NUMBER, str(comment_id)), "Invalid receipt ID")
    return "refs/tags/tyr-release-request/"+str(comment_id)

def verify_bridge_request(e, api, now):
    """Called at preflight, artifact preparation and final draft staging."""
    repo, issue, comment = e["GITHUB_REPOSITORY"], e.get("CONSOLE_ISSUE", ""), e.get("BRIDGE_REQUEST", "")
    require(e["GITHUB_EVENT_NAME"] == "workflow_dispatch" and e["GITHUB_REF"] == "refs/heads/main" and e.get("GITHUB_RUN_ATTEMPT") == "1", "Bridge requires first main dispatch attempt")
    validate_environment(repo, e)
    require(authorized_dispatch_actor(e, allow_bot=True), "Unexpected bridge actor")
    req = live_comment(api, repo, issue, comment, now, e=e)
    mode = e.get("MODE", "stage")
    attempt = req.pop("ci_attempt", None)
    require(mode in ("stage", "publish-dev") and req == dict(mode=mode, source_sha=e["SOURCE_SHA"], version=e["VERSION"], ci_run_id=e["CI_RUN_ID"]), "Owner request differs from dispatch")
    ref = receipt_ref(comment)
    obj = api(f"repos/{repo}/git/ref/{ref.removeprefix('refs/')}")["object"]
    require(obj["type"] == "commit" and obj["sha"] == req["source_sha"], "Missing or mismatched atomic receipt")
    # Dispatch cannot be replayed via workflow reruns or a second run for this receipt.
    title = f"Tyr release {mode} {req['source_sha']} {comment}"
    runs = api(f"repos/{repo}/actions/workflows/release.yml/runs?event=workflow_dispatch&head_sha={req['source_sha']}&per_page=100")
    require(runs["total_count"] == len(runs["workflow_runs"]), "Incomplete dispatch run inventory")
    matches = [r for r in runs["workflow_runs"] if r["display_title"] == title]
    require(len(matches) == 1 and str(matches[0]["id"]) == e["GITHUB_RUN_ID"] and matches[0]["run_attempt"] == 1, "Ambiguous or replayed dispatch receipt")

    if mode == "publish-dev":
        import module_release as release
        release.check_dev_request(e, req, api, attempt)

def no_active(api, repo):
    for status in ACTIVE:
        r = api(f"repos/{repo}/actions/workflows/release.yml/runs?event=workflow_dispatch&status={status}&per_page=100")
        require(r["total_count"] == len(r["workflow_runs"]), "Incomplete active run inventory")
        require(not r["workflow_runs"], "Module release workflow already active")

def post(path, body):
    subprocess.run(["gh","api","--method","POST",path,"--input","-"],input=json.dumps(body),text=True,check=True)

def execute(event, e, api, write, now):
    import module_release as release
    repo, issue = e["GITHUB_REPOSITORY"], e["CONSOLE_ISSUE"]
    require(e["GITHUB_EVENT_NAME"] == "issue_comment" and e["GITHUB_REF"] == "refs/heads/main" and e["GITHUB_RUN_ATTEMPT"] == "1", "Wrong event or rerun")
    validate_environment(repo, e)
    req = validate_event(event, repo, issue, e=e)
    cid = event["comment"]["id"]
    event_comment = event["comment"]
    require(isinstance(event_comment.get("created_at"), str) and event_comment["created_at"] == event_comment.get("updated_at"), "Untrusted event comment timestamp")
    require(live_comment(api, repo, issue, cid, now, event_comment["body"], event_created_at=event_comment["created_at"], e=e) == req, "Live request mismatch")
    require(e.get("RELEASE_ENABLED") == "true", "Release enablement not configured")
    inputs = dict(e, SOURCE_SHA=req["source_sha"], VERSION=req["version"], CI_RUN_ID=req["ci_run_id"])
    require(e["GITHUB_SHA"] == req["source_sha"], "Bridge source does not match requested main")
    ci = release.verify_main_ci(inputs, api)
    if req["mode"] == "publish-dev":
        release.check_dev_request(inputs, req, api, req["ci_attempt"])
        require(ci["attempt"] == req["ci_attempt"], "CI attempt changed")
    elif req["mode"] == "check" and e.get("DEV_VERSION_SCHEME", release.DEFAULT_DEV_VERSION_SCHEME) != release.DEFAULT_DEV_VERSION_SCHEME:
        # The typed lane may be checked without a grant, receipt or write.
        release.check_dev_request(inputs, req, api, ci["attempt"])
    release.require_new_version(repo, "v"+req["version"])
    no_active(api, repo)
    release.main_current(repo, req["source_sha"])
    if req["mode"] == "check":
        result = dict(status="CHECK-PASS", request=req, ci=ci, dispatched=False)
        if e.get("DEV_VERSION_SCHEME", release.DEFAULT_DEV_VERSION_SCHEME) != release.DEFAULT_DEV_VERSION_SCHEME:
            result["dev_version_scheme"] = e["DEV_VERSION_SCHEME"]
        return result
    write(f"repos/{repo}/git/refs", dict(ref=receipt_ref(cid),sha=req["source_sha"]))
    release.main_current(repo, req["source_sha"])
    no_active(api, repo)
    write(f"repos/{repo}/actions/workflows/release.yml/dispatches", dict(ref="main",inputs=dict(mode=req["mode"],source_sha=req["source_sha"],version=req["version"],ci_run_id=req["ci_run_id"],bridge_request=str(cid))))
    return dict(status="DISPATCH-ACCEPTED",request=req,ci=ci,comment_id=cid,dispatched=True)

if __name__ == "__main__":
    import module_release as release
    event = json.load(open(os.environ["GITHUB_EVENT_PATH"],encoding="utf-8"))
    result = execute(event, os.environ, release.api, post, dt.datetime.now(dt.timezone.utc))
    print(json.dumps(result, indent=2))
