#!/usr/bin/env python3
"""Trusted release preparation and verification for Tyr-owned module repositories."""
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from tyr_repository_identity import (validate_environment, authorized_dispatch_actor,
                                     owner_matches, HUMAN_LOGIN, ORG_LOGIN, BOT_ID)

SHA = re.compile(r"[0-9a-f]{40}\Z")
MOD = re.compile(r"[a-z][a-z0-9_]+\Z")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?\Z")
MANIFEST = "release-manifest.json"
SUMS = "SHA256SUMS"

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def valid_version(v):
    require(isinstance(v, str) and VERSION.fullmatch(v), "Expected SemVer MAJOR.MINOR.PATCH[-prerelease]")
    if "-" in v:
        for part in v.split("-", 1)[1].split("."):
            require(not (part.isdigit() and len(part) > 1 and part.startswith("0")), "Leading-zero numeric prerelease")
    return v

def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))

def pages(path):
    return json.loads(subprocess.check_output(["gh", "api", "--paginate", "--slurp", path], text=True))

def identity(e):
    repo, mod = e["GITHUB_REPOSITORY"], e["MOD_ID"]
    validate_environment(repo, e)
    require(MOD.fullmatch(mod), "Invalid native mod ID")
    return repo, mod

STAGING = ("stage", "publish-dev")

LIBRARY_REPOSITORY = "Tyr-Development/Tyr-Library"
LIBRARY_REPOSITORY_ID = "1479768009"
DEFAULT_DEV_VERSION_SCHEME = "suffix-dev"
LIBRARY_DEV_VERSION_SCHEME = "library-plain-prerelease"

def dev_release_version(e, version):
    """A development channel is a trusted caller policy, not a tag heuristic."""
    valid_version(version)
    scheme = e.get("DEV_VERSION_SCHEME", DEFAULT_DEV_VERSION_SCHEME)
    if scheme == DEFAULT_DEV_VERSION_SCHEME:
        require(version.endswith("-dev"), "Development release only")
    elif scheme == LIBRARY_DEV_VERSION_SCHEME:
        require(e.get("GITHUB_REPOSITORY") == LIBRARY_REPOSITORY
                and e.get("GITHUB_REPOSITORY_OWNER_ID") == "365746652"
                and e.get("GITHUB_REPOSITORY_ID") == LIBRARY_REPOSITORY_ID
                and e.get("DEV_REPOSITORY_ID") == LIBRARY_REPOSITORY_ID,
                "Plain development versions are exclusive to Tyr-Library")
        require("-" not in version, "Expected Library plain SemVer development prerelease")
    else:
        raise ValueError("Unrecognized development version scheme")
    return version

def check_dev_request(e, req, read, attempt):
    """Only a live, exact owner command can invoke the opted-in development channel."""
    repo = e["GITHUB_REPOSITORY"]
    require(e.get("DEV_REPOSITORY_ID") == e.get("GITHUB_REPOSITORY_ID")
            and re.fullmatch(r"[1-9][0-9]*", e.get("DEV_REPOSITORY_ID", ""))
            and SHA.fullmatch(e.get("DEV_RIGHTS_BASE", "")), "No reviewed development opt-in")
    dev_release_version(e, req["version"])
    require(attempt, "Exact development CI attempt required")
    current = read(f"repos/{repo}")
    require(current["full_name"] == repo and current["default_branch"] == "main"
            and str(current["id"]) == e["DEV_REPOSITORY_ID"] and current["visibility"] == "public"
            and owner_matches(repo, current["owner"]), "Development destination changed")
    sha = req["source_sha"]
    runs = read(f"repos/{repo}/actions/workflows/module-ci.yml/runs?branch=main&head_sha={sha}&per_page=100")
    require(len(runs["workflow_runs"]) == runs["total_count"], "Incomplete CI inventory")
    eligible = [r for r in runs["workflow_runs"] if r["event"] in ("push", "workflow_dispatch")]
    require(eligible, "No exact main CI")
    latest = max(eligible, key=lambda r: (r["created_at"], r["id"]))
    require(str(latest["id"]) == req["ci_run_id"] and latest["run_attempt"] == attempt
            and latest["status"] == "completed" and latest["conclusion"] == "success",
            "Owner request must name latest successful run and attempt")

def check_rights(e, jar=None):
    # The release writer also reviews source and artwork deltas before dispatch.
    repo = e["GITHUB_REPOSITORY"]
    def notices(ref):
        tree = api(f"repos/{repo}/git/trees/{ref}")
        require(not tree["truncated"], "Incomplete rights inventory")
        return {f["path"]: f["sha"] for f in tree["tree"]
                if f["path"] in ("LICENSE", "THIRD_PARTY_NOTICES.md", "third_party_licenses")}
    baseline = notices(e["DEV_RIGHTS_BASE"])
    require({"LICENSE", "THIRD_PARTY_NOTICES.md"} <= baseline.keys()
            and notices(e["SOURCE_SHA"]) == baseline, "License or notices changed; review rights first")
    if jar is not None:
        with zipfile.ZipFile(jar) as archive:
            for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
                original = api(f"repos/{repo}/contents/{name}?ref={e['SOURCE_SHA']}")
                require(original["sha"] == baseline[name] and original["encoding"] == "base64"
                        and archive.namelist().count(name) == 1
                        and archive.read(name) == base64.b64decode(original["content"]),
                        "Packaged notice differs from reviewed source")

def stage_request(e):
    repo, mod = identity(e)
    require(e["MODE"] in STAGING, "Stage mode required")
    require(e.get("GITHUB_RUN_ATTEMPT") == "1", "Fresh stage dispatch required")
    require(e["GITHUB_EVENT_NAME"] == "workflow_dispatch" and e["GITHUB_REF"] == "refs/heads/main", "Owner dispatch on main required")
    if e["MODE"] == "publish-dev":
        require(e.get("BRIDGE_REQUEST"), "Publication requires the owner console")
    if e.get("BRIDGE_REQUEST"):
        from module_dispatch import verify_bridge_request
        verify_bridge_request(e, api, dt.datetime.now(dt.timezone.utc))
    else:
        require(authorized_dispatch_actor(e), "Only authorized human may stage or retry")
    require(e.get("RELEASE_ENABLED") == "true", "Distribution not enabled after rights review")
    require(SHA.fullmatch(e.get("SOURCE_SHA", "")) and e["SOURCE_SHA"] == e["GITHUB_SHA"], "Exact dispatched main source SHA required")
    valid_version(e["VERSION"])
    require(re.fullmatch(r"[1-9][0-9]*", e["CI_RUN_ID"]), "Exact main CI run ID required")
    require(SHA.fullmatch(e["CI_PIN"]), "Immutable CI pin required")
    return repo, mod

def select_stage(e, read=api, list_pages=pages):
    """Resolve once at an owner click; never follow a moving branch or reuse a version."""
    repo, mod = identity(e)
    require(e["MODE"] in STAGING, "Stage mode required")
    require(e["GITHUB_EVENT_NAME"] == "workflow_dispatch" and e["GITHUB_REF"] == "refs/heads/main", "Owner dispatch on main required")
    require(e.get("GITHUB_RUN_ATTEMPT") == "1", "Fresh dispatch required; do not rerun a staging request")
    require(e.get("RELEASE_ENABLED") == "true", "Distribution not enabled after rights review")
    keys = ("VERSION", "SOURCE_SHA", "CI_RUN_ID")
    supplied = [bool(e.get(key)) for key in keys]
    selected = dict(e)
    if any(supplied) or e.get("BRIDGE_REQUEST"):
        require(all(supplied), "Provide all three exact fields or leave all blank")
    else:
        require(authorized_dispatch_actor(e), "Owner click required for automatic selection")
        sha = e["GITHUB_SHA"]
        require(SHA.fullmatch(sha) and SHA.fullmatch(e["CI_PIN"]), "Exact source and CI pin required")
        require(read(f"repos/{repo}/git/ref/heads/main")["object"]["sha"] == sha, "Main moved; click again for the new source")
        raw = read(f"repos/{repo}/contents/gradle.properties?ref={sha}")
        require(raw.get("encoding") == "base64" and raw.get("type") == "file", "Expected committed gradle.properties")
        props = base64.b64decode(raw["content"]).decode("utf-8")
        def prop(name):
            matches = re.findall(r"(?m)^\s*" + re.escape(name) + r"\s*=\s*([^\r\n]+)$", props)
            require(len(matches) == 1, "Expected one literal " + name)
            return matches[0].strip()
        require(prop("mod_id") == mod, "Committed mod ID mismatch")
        version = valid_version(prop("mod_version"))
        listing = list_pages(f"repos/{repo}/actions/workflows/module-ci.yml/runs?branch=main&head_sha={sha}&per_page=100")
        all_rows = [r for page in listing for r in page["workflow_runs"]]
        rows = [r for r in all_rows if r["event"] in ("push", "workflow_dispatch")]
        require(listing and all(page["total_count"] == len(all_rows) for page in listing) and len({r["id"] for r in all_rows}) == len(all_rows), "Incomplete main CI inventory")
        require(rows and all(r["head_sha"] == sha and r["head_branch"] == "main" and r["event"] in ("push", "workflow_dispatch") and r["path"] == ".github/workflows/module-ci.yml" for r in rows), "No exact main module CI")
        # Do not select an older green run if the newest exact-source run failed or is pending.
        latest = max(rows, key=lambda r: (r["created_at"], r["id"]))
        selected.update(VERSION=version, SOURCE_SHA=sha, CI_RUN_ID=str(latest["id"]))
    stage_request(selected)
    if e["MODE"] == "publish-dev":
        check_rights(selected)
    verify_main_ci(selected, read)
    require_new_version(repo, "v"+selected["VERSION"])
    return {key: selected[key] for key in keys}

def main_current(repo, sha):
    require(api(f"repos/{repo}/git/ref/heads/main")["object"]["sha"] == sha, "Main moved; request fresh release approval")

def verify_ci(e):
    stage_request(e)
    return verify_main_ci(e, api)

def verify_main_ci(e, read):
    repo = e["GITHUB_REPOSITORY"]
    sha, run = e["SOURCE_SHA"], e["CI_RUN_ID"]
    require(read(f"repos/{repo}/git/ref/heads/main")["object"]["sha"] == sha, "Main moved; request fresh approval")
    r = read(f"repos/{repo}/actions/runs/{run}")
    require(r["head_sha"] == sha and r["head_branch"] == "main" and r["event"] in ("push","workflow_dispatch") and r["path"] == ".github/workflows/module-ci.yml" and r["status"] == "completed" and r["conclusion"] == "success", "CI run must be successful main module CI for exact source")
    if r["event"]=="workflow_dispatch":
        actor=r.get("actor",{})
        require((actor.get("login"),actor.get("id")) in (("heatwaveqc",22598785),("github-actions[bot]",41898282))
                and r.get("triggering_actor",{}).get("id")==actor["id"],
                "Untrusted exact-main CI dispatch actor")
    pin = e["CI_PIN"]
    require(SHA.fullmatch(pin), "Immutable CI pin required")
    # The trusted reusable wrapper fixes this environment value; it is not a
    # workflow input or part of the owner command. Preserve the legacy default
    # for existing callers while permitting an explicit, exact migration host.
    host = e.get("CI_WORKFLOW_HOST", "heatwaveqc/Tyr-Development-Standards")
    require(host in ("heatwaveqc/Tyr-Development-Standards",
                     "Tyr-Development/Tyr-Standards-Transition",
                     "Tyr-Development/Tyr-Development-Standards"),
            "Unrecognized trusted CI workflow host")
    ref = f"{host}/.github/workflows/standalone-module-ci.yml@{pin}"
    require(any(w["path"] == ref and w["sha"] == pin for w in r.get("referenced_workflows", [])), "CI workflow pin mismatch")
    attempt = r["run_attempt"]
    j = read(f"repos/{repo}/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100")
    jobs = j["jobs"]
    require(j["total_count"] == len(jobs) and any(x["name"] == "module / verify" for x in jobs), "Incomplete module CI job coverage")
    require(all(x["conclusion"] == "success" and x["steps"] for x in jobs), "CI contains failed or missing jobs")
    for job in jobs:
        steps = job["steps"]
        if job["name"] == "module / verify" and any(s.get("name") == "Classify exact candidate and verify full baseline" for s in steps):
            # The scope-aware job has one deliberately skipped step on a full
            # main build. No partial or lightweight lane is release evidence.
            expected = ("Checkout exact candidate", "Verify checkout and toolchain selection",
                        "Classify exact candidate and verify full baseline",
                        "Retain Markdown-only validation evidence",
                        "Run actions/setup-java@v4", "Run gradle/actions/setup-gradle@v4",
                        "Compile, run module checks, build local JAR",
                        "Retain separate bounded-CI diagnostic evidence",
                        "Verify tests, JAR metadata and record artifact provenance",
                        "Retain verification evidence")
            names = [s.get("name") for s in steps]
            resource = ("Verify resource validation evidence","Retain resource validation evidence")
            if any(n in names for n in resource):
                expected += resource
            require(len(names) == len(set(names)) and all(n in names for n in expected)
                    and [names.index(n) for n in expected] == sorted(names.index(n) for n in expected),
                    "Incomplete scope-aware full CI steps")
            require(all(s["conclusion"] == ("skipped" if s.get("name") in (expected[3], *resource) else "success")
                        for s in steps), "CI did not complete full validation lane")
        else:
            require(all(s["conclusion"] == "success" for s in steps), "CI contains failed, missing or skipped checks")
    a = read(f"repos/{repo}/actions/runs/{run}/artifacts?per_page=100")
    require(a["total_count"] == len(a["artifacts"]), "Incomplete CI artifact inventory")
    evidence = [x for x in a["artifacts"] if x["name"] == f"module-ci-evidence-{run}-{attempt}" and not x["expired"] and x["size_in_bytes"] > 0]
    require(len(evidence) == 1, "Exact CI evidence unavailable")
    return dict(run=int(run), attempt=attempt, artifact_id=evidence[0]["id"], workflow_pin=pin)

def metadata(jar, mod, version):
    with zipfile.ZipFile(jar) as z:
        require(z.testzip() is None, "Corrupt JAR")
        m = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode())
        require(len(m["mods"]) == 1 and m["mods"][0]["modId"] == mod and m["mods"][0]["version"] == version, "Native JAR identity/version mismatch")
        require(bool(m.get("license")), "Missing native license metadata")
        require(not any(n.lower().endswith(".jar") for n in z.namelist()), "Unexpected bundled JAR; distribution review required")
        return m

def sums_text(root, jar_name):
    return "".join(f"{sha256(root / name)}  {name}\n" for name in (jar_name, MANIFEST))

def prepare(e, dest):
    repo, mod = identity(e)
    require(e["MODE"] in ("rehearse", *STAGING), "Invalid preparation mode")
    require(git("rev-parse", "HEAD") == e["GITHUB_SHA"], "Checkout mismatch")
    reports = list(Path("build/test-results/test").glob("TEST-*.xml"))
    counts = dict(tests=0, failures=0, errors=0, skipped=0)
    for f in reports:
        for k in counts:
            counts[k] += int(ET.parse(f).getroot().attrib.get(k, "0"))
    require(reports and counts["tests"] > counts["skipped"] and not counts["failures"] and not counts["errors"], "Missing passing JUnit evidence")
    jars = list(Path("build/libs").glob("*.jar"))
    require(len(jars) == 1, "Expected one module JAR")
    jar = jars[0]
    with zipfile.ZipFile(jar) as z:
        native = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode())
    version = valid_version(native["mods"][0]["version"])
    require(not e.get("VERSION") or e["VERSION"] == version, "Requested version differs from built version")
    require(jar.name == f"{mod}-{version}.jar", "Unexpected JAR filename")
    m = metadata(jar, mod, version)
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        if Path(name).exists():
            with zipfile.ZipFile(jar) as z:
                require(name in z.namelist(), "Missing bundled notice: " + name)
    ci = verify_ci(e) if e["MODE"] in STAGING else None
    if e["MODE"] == "publish-dev":
        check_rights(e, jar)
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(jar, dest / jar.name)
    manifest = dict(schema=1, repository=repo, mod_id=mod, version=version, tag="v"+version,
                    source_sha=git("rev-parse", "HEAD"), source_tree=git("rev-parse", "HEAD^{tree}"),
                    source_parents=git("show", "-s", "--format=%P", "HEAD").split(),
                    build=dict(java=21, gradle=e["GRADLE_VERSION"], command="gradle --no-daemon --rerun-tasks check jar",
                               inputs={n: sha256(Path(n)) for n in ("build.gradle", "settings.gradle", "gradle.properties") if Path(n).is_file()}),
                    native_dependencies=m.get("dependencies", {}).get(mod, []), license=m["license"], junit=counts,
                    main_ci=ci, bridge_request=e.get("BRIDGE_REQUEST", ""), release_run=int(e["GITHUB_RUN_ID"]), release_attempt=int(e["GITHUB_RUN_ATTEMPT"]),
                    jar=dict(name=jar.name, sha256=sha256(jar), bytes=jar.stat().st_size))
    (dest / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    (dest / SUMS).write_text(sums_text(dest, jar.name), encoding="utf-8")
    validate_payload(dest, repo, mod, version, manifest["source_sha"], staged=e["MODE"] in STAGING)
    print(json.dumps(manifest, indent=2))
    return manifest

def validate_payload(root, repo, mod, version, source=None, staged=True):
    valid_version(version)
    require(MOD.fullmatch(mod), "Invalid mod ID")
    jar_name = f"{mod}-{version}.jar"
    expected = {jar_name, MANIFEST, SUMS}
    require({p.name for p in root.iterdir()} == expected and all(p.is_file() and not p.is_symlink() for p in root.iterdir()), "Unexpected release payload files")
    m = json.loads((root / MANIFEST).read_text())
    require(m["schema"] == 1 and m["repository"] == repo and m["mod_id"] == mod and m["version"] == version and m["tag"] == "v"+version, "Release manifest identity mismatch")
    require(SHA.fullmatch(m["source_sha"]) and SHA.fullmatch(m["source_tree"]) and (source is None or m["source_sha"] == source), "Source provenance mismatch")
    require(m["jar"]["name"] == jar_name and m["jar"]["bytes"] == (root / jar_name).stat().st_size and m["jar"]["sha256"] == sha256(root / jar_name), "JAR digest/size mismatch")
    require((root / SUMS).read_text() == sums_text(root, jar_name), "Checksum manifest mismatch")
    require(not staged or m["main_ci"] is not None, "Missing authorized main CI provenance")
    counts = m["junit"]
    require(counts["tests"] > counts["skipped"] and not counts["errors"] and not counts["failures"], "Invalid test receipt")
    native = metadata(root / jar_name, mod, version)
    require(m["native_dependencies"] == native.get("dependencies", {}).get(mod, []) and m["license"] == native["license"], "Native dependency/license manifest mismatch")
    return m

def existing_release(repo, tag):
    return [r for page in pages(f"repos/{repo}/releases?per_page=100") for r in page if r["tag_name"] == tag]

def require_new_version(repo, tag):
    require(not existing_release(repo, tag), "Release or draft already exists; never overwrite")
    refs = api(f"repos/{repo}/git/matching-refs/tags/{tag}")
    require(not any(r["ref"] == "refs/tags/"+tag for r in refs), "Version tag already exists; never reuse")

def check_assets(release, root):
    files = {p.name: p for p in root.iterdir()}
    assets = release["assets"]
    require(len(assets) == len(files) and {a["name"] for a in assets} == set(files), "Release assets differ from payload")
    for a in assets:
        f = files[a["name"]]
        require(a["size"] == f.stat().st_size and a.get("digest") == "sha256:"+sha256(f), "Server asset size/digest mismatch: "+f.name)

def verify_created_draft(repo, tag, sha, notes, root, attempts=6, sleep=time.sleep, *, prerelease=None):
    """Retry only readback, never release creation/upload. Fail on conflicting identity."""
    files = {p.name: p for p in root.iterdir()}
    expected_prerelease = ("-" in tag) if prerelease is None else prerelease
    for attempt in range(attempts):
        rows = existing_release(repo, tag)
        require(len(rows) <= 1, "Ambiguous draft version; do not retry creation")
        if rows:
            row = rows[0]
            require(row["draft"] and row["tag_name"] == tag
                    and row["target_commitish"] == sha and row["body"] == notes
                    and row["prerelease"] == expected_prerelease,
                    "Draft identity conflicts with authorized request")
            assets = row["assets"]
            names = [a["name"] for a in assets]
            require(len(names) == len(set(names)) and set(names) <= set(files),
                    "Unexpected or duplicate draft assets")
            for a in assets:
                if a.get("state") == "uploaded" and a.get("digest"):
                    p = files[a["name"]]
                    require(a["size"] == p.stat().st_size and
                            a["digest"] == "sha256:"+sha256(p),
                            "Draft asset conflicts with authorized payload: "+p.name)
            if set(names) == set(files) and all(a.get("state") == "uploaded" and a.get("digest") for a in assets):
                check_assets(row, root)
                return row
        if attempt + 1 < attempts:
            sleep(min(2**(attempt+1), 16))
    raise ValueError("Draft readback did not converge; reconcile existing draft read-only, never replay creation")

def stage(e, root):
    repo, mod = identity(e)
    ci = verify_ci(e)
    version, sha = e["VERSION"], e["SOURCE_SHA"]
    m = validate_payload(root, repo, mod, version, sha)
    require(m.get("bridge_request", "") == e.get("BRIDGE_REQUEST", "") and m["main_ci"] == ci and m["release_run"] == int(e["GITHUB_RUN_ID"]) and m["release_attempt"] == int(e["GITHUB_RUN_ATTEMPT"]), "Staging receipt does not match current approved run")
    require(api(f"repos/{repo}/git/commits/{sha}")["tree"]["sha"] == m["source_tree"], "Source tree mismatch")
    tag = m["tag"]
    require_new_version(repo, tag)
    main_current(repo, sha)
    notes = f"Source: {sha}\nCI: https://github.com/{repo}/actions/runs/{ci['run']}\nStaging: https://github.com/{repo}/actions/runs/{m['release_run']}\nJAR SHA-256: {m['jar']['sha256']}"
    if e["MODE"] == "publish-dev":
        dev_release_version(e, version)
        check_rights(e, root / m["jar"]["name"])
        notes += "\n\nDevelopment prerelease. Module checks passed. Gameplay acceptance remains pending."
    else:
        notes += "\n\nReview release notes and runtime acceptance before owner publication."
    cmd = ["gh", "release", "create", tag, "--repo", repo, "--draft", "--target", sha,
           "--title", tag, "--notes", notes]
    prerelease = e["MODE"] == "publish-dev" or "-" in version
    if prerelease:
        cmd.append("--prerelease")
    subprocess.run(cmd+[str(root / n) for n in (m["jar"]["name"], MANIFEST, SUMS)], check=True)
    row = verify_created_draft(repo, tag, sha, notes, root, prerelease=prerelease)
    if e["MODE"] == "stage":
        print("Verified draft only:", row["html_url"])
        return
    publish_dev(e, root, m, row, notes)

def publish_dev(e, root, m, draft, notes):
    """One publish write under the existing draft lock. Uncertain results get reads only."""
    repo, tag, sha = e["GITHUB_REPOSITORY"], m["tag"], m["source_sha"]
    require(e["MODE"] == "publish-dev" and tag == "v" + e["VERSION"], "Development publication only")
    dev_release_version(e, e["VERSION"])
    rid = draft["id"]
    require(type(rid) is int and rid > 0, "Missing draft identity")
    endpoint = f"repos/{repo}/releases/{rid}"
    require(verify_ci(e) == m["main_ci"], "Staged CI evidence changed")
    refs = api(f"repos/{repo}/git/matching-refs/tags/{tag}")
    require(not any(r["ref"] == "refs/tags/"+tag for r in refs), "Version tag appeared")
    current = verify_created_draft(repo, tag, sha, notes, root, attempts=1, prerelease=True)
    require(current["id"] == rid and current["name"] == tag and current["author"]["id"] == BOT_ID
            and {a["id"] for a in current["assets"]} == {a["id"] for a in draft["assets"]}, "Verified draft changed")
    stage_request(e)  # Recheck live owner grant, revocation, receipt and expiry at the write boundary.
    main_current(repo, sha)
    try:
        subprocess.run(["gh", "api", "--method", "PATCH", endpoint, "--silent", "--input", "-"],
                       input=json.dumps(dict(draft=False, prerelease=True, make_latest="false")),
                       text=True, check=True, timeout=60)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        print("Uncertain publication. Reconciling by release ID without retrying the write.")
    for delay in (0, 2, 4, 8, 16, 32):
        time.sleep(delay)
        try:
            public = api(endpoint)
        except subprocess.CalledProcessError:
            continue
        require(public["id"] == rid and public["tag_name"] == tag and public["prerelease"] is True
                and public["name"] == tag and public["body"] == notes, "Release identity changed")
        if not public["draft"] and public.get("immutable") is True:
            check_assets(public, root)
            with open(e["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write(f"release_id={rid}\nmanifest_sha256={sha256(root / MANIFEST)}\n")
            print("Immutable prerelease published. Public byte verification pending.", rid)
            return
    raise ValueError(f"Unconfirmed publication {rid}. Reconcile read-only. Never rerun the write.")

def fetch_public(repo, tag, name, target):
    url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
    subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--proto", "=https", "--proto-redir", "=https", "--max-time", "120", "--output", str(target), url], check=True)

def historical_manifest_repository(e, repo, recorded, read):
    """Read-only verification of pre-transfer provenance, never staging."""
    if recorded == repo:
        return repo
    require(repo.startswith(ORG_LOGIN + "/") and
            recorded == HUMAN_LOGIN + "/" + repo.split("/", 1)[1],
            "Release manifest repository mismatch")
    current = read(f"repos/{repo}")
    previous = read(f"repos/{recorded}")
    uid = current.get("id")
    require(type(uid) is int and uid > 0 and str(uid) == e.get("GITHUB_REPOSITORY_ID") and
            current.get("full_name") == previous.get("full_name") == repo and
            previous.get("id") == uid and owner_matches(repo, current.get("owner", {})) and
            owner_matches(repo, previous.get("owner", {})),
            "Historical repository redirect does not prove same repository identity")
    return recorded

def verify(e, root):
    repo, mod = identity(e)
    tag = e["TAG"]
    require(tag.startswith("v"), "Expected v-prefixed SemVer tag")
    version = valid_version(tag[1:])
    release = api(f"repos/{repo}/releases/tags/{tag}")
    require(not release["draft"] and release["tag_name"] == tag and release.get("immutable") is True, "Published immutable release required")
    require(not e.get("RELEASE_ID") or str(release["id"]) == e["RELEASE_ID"], "Release event mismatch")
    root.mkdir(parents=True, exist_ok=False)
    for name in (f"{mod}-{version}.jar", MANIFEST, SUMS):
        fetch_public(repo, tag, name, root / name)
    if e["MODE"] == "publish-dev":
        dev_release_version(e, version)
        require(e.get("RELEASE_ID") and e.get("EXPECTED_MANIFEST"), "Missing same-run publication receipt")
    if e.get("EXPECTED_MANIFEST"):
        require(release.get("prerelease") is True and sha256(root / MANIFEST) == e["EXPECTED_MANIFEST"],
                "Public manifest differs from verified draft")
    recorded = json.loads((root / MANIFEST).read_text())["repository"]
    manifest_repo = historical_manifest_repository(e, repo, recorded, api)
    m = validate_payload(root, manifest_repo, mod, version)
    check_assets(release, root)
    obj = api(f"repos/{repo}/git/ref/tags/{tag}")["object"]
    for _ in range(5):
        if obj["type"] != "tag":
            break
        obj = api(f"repos/{repo}/git/tags/{obj['sha']}")["object"]
    require(obj["type"] == "commit" and obj["sha"] == m["source_sha"], "Published tag/source mismatch")
    require(api(f"repos/{repo}/git/commits/{obj['sha']}")["tree"]["sha"] == m["source_tree"], "Published source tree mismatch")
    print("Verified immutable published release:", release["html_url"], m["jar"]["sha256"])
    if e.get("EXPECTED_MANIFEST") and e.get("GITHUB_STEP_SUMMARY"):
        with open(e["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(f"Verified {repo} {tag} (release {release['id']}) at {m['source_sha']}\n\n"
                          f"Run {m['release_run']} attempt {m['release_attempt']}, CI {m['main_ci']['run']} "
                          f"attempt {m['main_ci']['attempt']}\n\nJAR SHA-256 `{m['jar']['sha256']}`\n")

def main():
    e = os.environ
    command = sys.argv[1]
    if command == "select":
        require(e["MODE"] in ("rehearse", *STAGING), "Invalid selection mode")
        selected = select_stage(e) if e["MODE"] in STAGING else {key: "" for key in ("VERSION", "SOURCE_SHA", "CI_RUN_ID")}
        with open(e["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            for key, value in selected.items():
                output.write(f"{key.lower()}={value}\n")
        print("Selected exact request:", json.dumps(selected))
    elif command == "preflight":
        identity(e)
        require(e["MODE"] in ("rehearse", *STAGING), "Invalid mode")
        require(e["GRADLE_VERSION"] in ("8.14.3", "9.2.1"), "Unsupported Gradle pin")
        if e["MODE"] in STAGING:
            verify_ci(e)
            require_new_version(e["GITHUB_REPOSITORY"], "v"+e["VERSION"])
    elif command == "prepare":
        prepare(e, Path(sys.argv[2]))
    elif command == "stage":
        stage(e, Path(sys.argv[2]))
    elif command == "verify":
        verify(e, Path(sys.argv[2]))
    elif command == "verify-dev":
        require(e["MODE"] == "publish-dev", "Development readback required")
        for delay in (0, 5, 15, 30):
            time.sleep(delay)
            try:
                verify(e, Path(sys.argv[2]) / str(delay))
                break
            except subprocess.CalledProcessError:
                if delay == 30:
                    raise
    else:
        raise ValueError("Unknown release command")

if __name__ == "__main__":
    main()
