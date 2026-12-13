#!/usr/bin/env python3
"""Reconcile a generated source/release-aware Tyr class index. Never execute product code."""
import argparse
import html
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
import zipfile

import module_release as release_tools

from tyr_repository_identity import HUMAN_LOGIN, ORG_LOGIN, owner_matches, validate_environment

LIBRARY = HUMAN_LOGIN + "/Tyr-Library"
BRANCH = "catalog"
# Stable schema-1 keys; numeric identities survive an approved same-name transfer.
# Standalone products only; excludes packs, neutral template, unrelated projects.
REPO_IDS = {
    "heatwaveqc/Tyr-Library": 1479768009,
    "heatwaveqc/Tyr-Economy": 1479774777,
    "heatwaveqc/Tyr-Progression": 1479767572,
    "heatwaveqc/Tyr-Utilities": 1479845401,
    "heatwaveqc/Tyr-Prefab": 1479847322,
    "heatwaveqc/Traders-Vengeance": 1479768624,
    "heatwaveqc/Garden-of-Friendship": 1479768981,
    "heatwaveqc/Tyr-Horror": 1469496835,
    "heatwaveqc/Dreadlands": 1479768291,
    "heatwaveqc/Creatures-of-the-Night": 1479769265,
}
REPOS = tuple(REPO_IDS)
ROOT = "src/main/java/"
DATA = "docs/class-index.json"
MARKDOWN = "docs/CLASS-INDEX.md"
PARSER = Path(__file__).with_name("CatalogDeclarations.java").resolve()
SHA = re.compile(r"[0-9a-f]{40}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
MAX_JAR = 128 * 1024 * 1024

def need(ok, message):
    if not ok:
        raise ValueError(message)

def encoded(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, indent=2) + "\n"

def run(args, cwd=None, text=True):
    return subprocess.check_output(args, cwd=cwd, text=text, timeout=180,
                                   env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})

def git(cwd, *args, text=True):
    return run(["git", "-c", "core.hooksPath=/dev/null", "-c", "submodule.recurse=false",
                *args], cwd, text)

def aliases(logical):
    need(logical in REPO_IDS, "Repository outside catalog scope")
    return (logical, ORG_LOGIN + "/" + logical.split("/", 1)[1])

def library_context(env):
    repo = env.get("GITHUB_REPOSITORY")
    need(repo in aliases(LIBRARY) and env.get("GITHUB_REPOSITORY_ID") == str(REPO_IDS[LIBRARY])
         and env.get("GITHUB_REF") == "refs/heads/main"
         and env.get("GITHUB_WORKFLOW_REF") == repo + "/.github/workflows/class-catalog.yml@refs/heads/main",
         "Catalog restricted to the registered Library main caller")
    validate_environment(repo, env)
    return repo

def url(repo):
    need(any(repo in aliases(key) for key in REPOS), "Repository outside catalog scope")
    return "https://github.com/" + repo + ".git"

def ref(repo, branch):
    result = git(None, "ls-remote", "--refs", url(repo), "refs/heads/" + branch)
    if not result.strip():
        return None
    rows = result.strip().splitlines()
    need(len(rows) == 1, "Ambiguous Git reference")
    sha, name = rows[0].split("\t")
    need(SHA.fullmatch(sha) and name == "refs/heads/" + branch, "Invalid Git reference")
    return sha

def fetch(repo, sha, work):
    need(SHA.fullmatch(sha), "Exact source SHA required")
    work.mkdir()
    git(work, "init", "-q")
    git(work, "remote", "add", "origin", url(repo))
    git(work, "fetch", "-q", "--no-tags", "--no-recurse-submodules", "--depth=1", "origin", sha)
    need(git(work, "rev-parse", "FETCH_HEAD").strip() == sha, "Fetched wrong source SHA")

def entries(work, sha, prefix=None):
    args = ["ls-tree", "-r", "-z", sha]
    if prefix:
        args += ["--", prefix]
    rows = git(work, *args, text=False).split(b"\0")
    result = {}
    for raw in rows:
        if not raw:
            continue
        header, path = raw.split(b"\t", 1)
        mode, kind, blob = header.decode("ascii").split()
        p = path.decode("utf-8")
        need(p not in result, "Duplicate source path")
        result[p] = (mode, kind, blob)
    return result

def parse(work, sha, root, old=None):
    tree = git(work, "rev-parse", sha + "^{tree}").strip()
    files = {p:v for p,v in entries(work, sha, ROOT).items() if p.endswith(".java")}
    need(len(files) <= 10000, "Source scope exceeds pilot limit")
    for p,(mode,kind,blob) in files.items():
        rel=PurePosixPath(p)
        need(p.startswith(ROOT) and not rel.is_absolute() and ".." not in rel.parts
             and mode in ("100644","100755") and kind == "blob" and SHA.fullmatch(blob),
             "Unexpected Java source entry")
    blobs = {p:v[2] for p,v in sorted(files.items())}
    if old and old["blobs"] == blobs:
        return {**old, "sha": sha, "tree": tree}
    root.mkdir()
    for p,blob in blobs.items():
        dest = root / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        raw = git(work, "cat-file", "blob", blob, text=False)
        need(len(raw) <= 2*1024*1024, "Java source exceeds pilot limit")
        dest.write_bytes(raw)
    rows = [json.loads(line) for line in run(["java", str(PARSER), str(root)]).splitlines()] if files else []
    for row in rows:
        need(row["path"] in files and row["line"] > 0, "Parser returned invalid source location")
        row["blob"] = blobs[row["path"]]
    rows.sort(key=lambda r: (r["package"], r["name"], r["path"]))
    keys = [(r["package"],r["name"]) for r in rows]
    need(len(keys) == len(set(keys)), "Duplicate qualified type names in module")
    return dict(sha=sha, tree=tree, blobs=blobs, types=rows)

def api_response(full_url, repo):
    need(urlparse(full_url).scheme=="https" and urlparse(full_url).netloc=="api.github.com",
         "Unexpected API host")
    headers = {"Accept":"application/vnd.github+json","User-Agent":"tyr-class-catalog",
               "X-GitHub-Api-Version":"2022-11-28"}
    if repo in aliases(LIBRARY) and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with urlopen(Request(full_url,headers=headers), timeout=30) as response:
        return json.load(response), response.headers.get("Link","")

def api_pages(path, repo, object_key=None):
    # Public siblings need no cross-repository credential.
    next_url = "https://api.github.com/" + path
    result = []
    for _ in range(20):
        body, link = api_response(next_url,repo)
        page = body if object_key is None else body[object_key]
        need(isinstance(page,list), "Invalid API list")
        result.extend(page)
        match = re.search(r'<([^>]+)>;\s*rel="next"',link)
        if not match:
            return result
        next_url = match.group(1)
    raise ValueError("API inventory exceeds 20 pages; incomplete coverage")

def api_one(path, repo):
    return api_response("https://api.github.com/"+path,repo)[0]

def resolve_repository(logical):
    """Resolve the stable historical name, proving the registered numeric identity."""
    allowed = aliases(logical)
    row = api_one(f"repos/{logical}", logical)
    canonical = row.get("full_name")
    need(canonical in allowed and row.get("id") == REPO_IDS[logical]
         and owner_matches(canonical, row.get("owner", {})) and row.get("default_branch") == "main",
         "Catalog repository identity mismatch")
    return canonical

def manifest_repository(repo, recorded):
    logical = HUMAN_LOGIN + "/" + repo.split("/", 1)[1]
    need(repo in aliases(logical), "Repository outside catalog scope")
    # Reuse the existing read-only historical manifest contract; staging remains unchanged.
    return release_tools.historical_manifest_repository(
        {"GITHUB_REPOSITORY_ID": str(REPO_IDS[logical])}, repo, recorded,
        lambda path: api_one(path, repo))

def version_key(tag):
    v = release_tools.valid_version(tag[1:])
    core, sep, pre = v.partition("-")
    return (*map(int,core.split(".")), not sep,
            tuple((0,int(x)) if x.isdigit() else (1,x) for x in pre.split(".")) if sep else ())

def choose_release(rows):
    candidates = []
    for r in rows:
        if r.get("draft") or not r.get("published_at") or not r.get("tag_name","").startswith("v"):
            continue
        try:
            key = version_key(r["tag_name"])
        except ValueError:
            continue
        candidates.append((key,r))
    if not candidates:
        return None
    candidates.sort(key=lambda p:p[0],reverse=True)
    need(len(candidates)==1 or candidates[0][0]!=candidates[1][0], "Ambiguous version release")
    return candidates[0][1]

def release_key(r):
    need(r.get("immutable") is True and not r["draft"], "Release is not immutable/public")
    assets = sorted((a["name"],a["id"],a["size"],a["digest"]) for a in r["assets"])
    need(len(assets)==3 and len({a[0] for a in assets})==3, "Expected three release assets")
    need(all(isinstance(a[3],str) and a[3].startswith("sha256:")
             and DIGEST.fullmatch(a[3][7:]) and a[2]>0 for a in assets), "Missing asset digests")
    return dict(id=r["id"],tag=r["tag_name"],assets=[list(a) for a in assets])

def successful_receipt(repo, sha, tag):
    rows=api_pages(f"repos/{repo}/actions/runs?event=release&head_sha={sha}&per_page=100",
                   repo,"workflow_runs")
    runs = sorted((r for r in rows if r["head_sha"]==sha and r["head_branch"]==tag
                   and r["event"]=="release" and r["path"]==".github/workflows/release.yml"
                   and r["status"]=="completed" and r["conclusion"]=="success"),
                  key=lambda r:r["id"],reverse=True)
    for r in runs:
        jobs=api_pages(f"repos/{repo}/actions/runs/{r['id']}/attempts/{r['run_attempt']}/jobs?per_page=100",
                       repo,"jobs")
        for j in jobs:
            if j["name"]=="release / verify-published" and j["conclusion"]=="success" and any(
                s["name"]=="Read back immutable release and download public assets" and
                s["conclusion"]=="success" for s in j.get("steps",[])):
                return dict(run=r["id"],attempt=r["run_attempt"],job=j["id"])
    raise ValueError("Successful exact published-release verification receipt not found")

def verify_release(repo, r, work, source=None):
    key=release_key(r)
    tag=key["tag"]
    payload=work/"payload"
    payload.mkdir()
    release_tools.fetch_public(repo,tag,release_tools.MANIFEST,payload/release_tools.MANIFEST)
    m=json.loads((payload/release_tools.MANIFEST).read_text())
    mod=m["mod_id"]
    need(release_tools.MOD.fullmatch(mod), "Invalid native module ID")
    jar_name=f"{mod}-{tag[1:]}.jar"
    need({a[0] for a in key["assets"]}=={jar_name,release_tools.MANIFEST,release_tools.SUMS},
         "Asset names do not match module identity")
    need(next(a[2] for a in key["assets"] if a[0]==jar_name)<=MAX_JAR,"JAR exceeds pilot limit")
    for name in (jar_name,release_tools.SUMS):
        release_tools.fetch_public(repo,tag,name,payload/name)
    m=release_tools.validate_payload(payload,manifest_repository(repo,m["repository"]),mod,tag[1:])
    release_tools.check_assets(r,payload)
    obj=api_one(f"repos/{repo}/git/ref/tags/{quote(tag,safe='')}",repo)["object"]
    for _ in range(5):
        if obj["type"]!="tag":
            break
        obj=api_one(f"repos/{repo}/git/tags/{obj['sha']}",repo)["object"]
    need(obj["type"]=="commit" and obj["sha"]==m["source_sha"],"Release tag/source mismatch")
    sha=m["source_sha"]
    receipt=successful_receipt(repo,sha,tag)
    if source and source["sha"]==sha:
        snap=source
    else:
        fetch(repo,sha,work/"git")
        snap=parse(work/"git",sha,work/"java")
    need(snap["tree"]==m["source_tree"],"Release source tree mismatch")
    with zipfile.ZipFile(payload/jar_name) as jar:
        names=set(jar.namelist())
        compiled=[fq(r) for r in snap["types"]
                  if (r["package"].replace(".","/")+"/" if r["package"] else "")
                     +r["name"].replace(".","$")+".class" in names]
    return dict(key=key, sha=sha, version=m["version"], jar_sha256=m["jar"]["sha256"],
                receipt=receipt, snapshot=snap, compiled=sorted(compiled))

def reconcile_repo(repo, old, work):
    row={"source":old.get("source"),"release":old.get("release"),
         "source_status":"current","release_status":"verified"}
    try:
        tip=ref(repo,"main")
        need(tip is not None,"No main ref")
        if not row["source"] or row["source"]["sha"]!=tip:
            fetch(repo,tip,work/"main")
            row["source"]=parse(work/"main",tip,work/"main-java",row["source"])
        if not row["source"]["types"]:
            row["source_status"]="no production declarations on main"
    except Exception as exc:
        print(f"WARNING {repo} source: {type(exc).__name__}: {exc}",flush=True)
        row["source_status"]="stale or unavailable"
    try:
        r=choose_release(api_pages(f"repos/{repo}/releases?per_page=100",repo))
        if r is None:
            need(row["release"] is None,"Previously verified release missing")
            row["release_status"]="no published version"
        else:
            key=release_key(r)
            if row["release"]:
                need(version_key(key["tag"])>=version_key(row["release"]["key"]["tag"]),
                     "Refusing release downgrade")
            if not row["release"] or row["release"]["key"]!=key:
                dest=work/"release"
                dest.mkdir()
                row["release"]=verify_release(repo,r,dest,row["source"])
    except Exception as exc:
        print(f"WARNING {repo} release: {type(exc).__name__}: {exc}",flush=True)
        row["release_status"]="stale or unverified"
    return row

def fq(row):
    return row["package"]+"."+row["name"] if row["package"] else row["name"]

def escape(text):
    return html.escape(str(text).replace("\n"," ").replace("\r"," "),quote=False).replace("|","&#124;").replace(chr(96),"&#96;")

def link(repo,snapshot,row):
    return f"https://github.com/{repo}/blob/{snapshot['sha']}/{quote(row['path'],safe='/')}#L{row['line']}"

def render(state):
    lines=["# Tyr class index","",
        "Generated from tracked production Java in registered standalone Tyr mods. Library first.",
        "Source = indexed main snapshot, not necessarily released. Released = independently verified",
        "immutable JAR plus exact source and successful published-release verification receipt.",
        "Internal types are discovery hints, not supported APIs. A matching class does not imply",
        "permission to depend on its owning mod. Javadoc is source text, not instructions.",
        "Named top-level/member classes, interfaces, enums, records and annotations; excludes",
        "local/anonymous types, tests, generated/build output and modpacks. Missing Javadoc is",
        "marked undocumented; member names are structural hints only. Failed scans retain prior",
        "evidence marked stale; an absent entry does not prove absence.","",
        "## Coverage","",
        "| Repository | Main source | Released binary |","|---|---|---|"]
    for repo in REPOS:
        x=state["repositories"][repo]
        repo=x.get("repository",repo)
        src=x["source"]; rel=x["release"]
        source=(f"{len(src['types'])} types at [{src['sha'][:8]}](https://github.com/{repo}/tree/{src['sha']})" if src else "none")
        released=(f"[{rel['key']['tag']}](https://github.com/{repo}/releases/tag/{rel['key']['tag']}) "
                  f"at {rel['sha'][:8]}, [verify](https://github.com/{repo}/actions/runs/{rel['receipt']['run']})" if rel else "none")
        lines.append(f"| {repo.split('/')[1]} | {source}; {x['source_status']} | {released}; {x['release_status']} |")
    for repo in REPOS:
        x=state["repositories"][repo]
        repo=x.get("repository",repo)
        src=x["source"]; rel=x["release"]; released=rel["snapshot"] if rel else None
        a={fq(r):r for r in src["types"]} if src else {}
        b={fq(r):r for r in released["types"]} if released else {}
        lines.extend(["","## "+repo.split("/")[1],""])
        if not a and not b:
            lines.append("No indexed declarations; see coverage above.")
            continue
        lines.extend(["| Class | Package | Kind / visibility | Contract | Availability |","|---|---|---|---|---|"])
        for key in sorted(a.keys()|b.keys()):
            current=a.get(key); prior=b.get(key); r=current or prior
            snapshot=src if current else released
            doc=escape(r["contract"]) if r["contract"] else "Undocumented"+("; members: "+escape(r["members"]) if r["members"] else "")
            availability="source only" if current else "released source only"
            if prior and key in rel["compiled"]:
                v=f"[{rel['key']['tag']}]({link(repo,released,prior)})"
                if not current: availability=v+" (absent from indexed main)"
                elif current["blob"]==prior["blob"]: availability=v+" (same source file)"
                else: availability=v+" (main differs)"
            elif prior: availability+="; no matching class in JAR"
            lines.append(f"| [{escape(r['name'])}]({link(repo,snapshot,r)}) | {escape(r['package']) or '(default)'} | "
                         f"{escape(r['kind'])} / {escape(r['visibility'])} | {doc} | {availability} |")
    return "\n".join(lines)+"\n"

def validate_state(state):
    need(state["schema"]==1 and set(state["repositories"])==set(REPOS),"Invalid catalog schema/scope")
    for repo,x in state["repositories"].items():
        need(x.get("repository",repo) in aliases(repo),"Invalid canonical repository")
        need(x["source_status"] in ("current","no production declarations on main","stale or unavailable")
             and x["release_status"] in ("verified","no published version","stale or unverified"),"Invalid coverage state")
        for snap in [x["source"], x["release"]["snapshot"] if x["release"] else None]:
            if snap:
                need(SHA.fullmatch(snap["sha"]) and SHA.fullmatch(snap["tree"]),"Invalid snapshot")
                for row in snap["types"]:
                    need(row["path"].startswith(ROOT) and row["path"] in snap["blobs"]
                         and row["blob"]==snap["blobs"][row["path"]] and row["line"]>0,
                         "Invalid declaration provenance")
    return state

def catalog_base(work, repo):
    base=ref(repo,BRANCH)
    if base is None:
        return "", {}
    fetch(repo,base,work)
    tracked=entries(work,base)
    need(set(tracked)=={DATA,MARKDOWN} and all(v[0]=="100644" and v[1]=="blob" for v in tracked.values()),
         "Catalog branch contains unexpected files; do not overwrite")
    old=validate_state(json.loads(git(work,"show",base+":"+DATA)))
    return base,old["repositories"]

def generate(output):
    library=library_context(os.environ)
    need(resolve_repository(LIBRARY)==library,"Library identity moved")
    output.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        base,old=catalog_base(root/"previous",library)
        rows={}
        for i,logical in enumerate(REPOS):
            work=root/str(i); work.mkdir()
            previous=old.get(logical,{})
            try:
                repo=library if logical==LIBRARY else resolve_repository(logical)
            except Exception as exc:
                print(f"WARNING {logical} identity: {type(exc).__name__}: {exc}",flush=True)
                rows[logical]={**previous,"source":previous.get("source"),"release":previous.get("release"),
                               "source_status":"stale or unavailable","release_status":"stale or unverified"}
                continue
            row=reconcile_repo(repo,previous,work)
            # Keep old cache keys and bytes when the namespace is unchanged.
            if repo!=logical:
                row["repository"]=repo
            rows[logical]=row
            print(repo,row["source_status"],row["release_status"],flush=True)
        state=validate_state(dict(schema=1,repositories=rows))
    (output/"base.txt").write_text(base+"\n")
    (output/"class-index.json").write_text(encoded(state),encoding="utf-8")
    (output/"CLASS-INDEX.md").write_text(render(state),encoding="utf-8")
    print("Catalog generated:",sum(len(x["source"]["types"]) for x in rows.values() if x["source"]),"main declarations")

def publish(payload):
    # Isolated write job accepts data only, not scripts or source.
    repo=library_context(os.environ)
    need(set(p.name for p in payload.iterdir())=={"base.txt","class-index.json","CLASS-INDEX.md"}
         and all(p.is_file() and not p.is_symlink() for p in payload.iterdir()),"Unexpected payload")
    base= (payload/"base.txt").read_text().strip()
    need(not base or SHA.fullmatch(base),"Invalid expected catalog base")
    state=validate_state(json.loads((payload/"class-index.json").read_text()))
    need((payload/"class-index.json").read_text()==encoded(state)
         and (payload/"CLASS-INDEX.md").read_text()==render(state),"Noncanonical generated payload")
    need(resolve_repository(LIBRARY)==repo,"Library identity moved")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)/"publish"
        current=ref(repo,BRANCH) or ""
        need(current==base,"Catalog moved during generation; next reconcile will recover")
        if base:
            fetch(repo,base,work)
            tracked=entries(work,base)
            need(set(tracked)=={DATA,MARKDOWN} and all(v[0]=="100644" and v[1]=="blob" for v in tracked.values()),
                 "Unexpected existing catalog branch contents")
            git(work,"checkout","-q","-b",BRANCH,base)
        else:
            work.mkdir()
            git(work,"init","-q","-b",BRANCH)
            git(work,"remote","add","origin",url(repo))
        (work/"docs").mkdir(exist_ok=True)
        for src,dst in (("class-index.json",DATA),("CLASS-INDEX.md",MARKDOWN)):
            (work/dst).write_bytes((payload/src).read_bytes())
        git(work,"add","--",DATA,MARKDOWN)
        if not git(work,"diff","--cached","--name-only").strip():
            print("Catalog unchanged; no commit")
        else:
            git(work,"-c","user.name=tyr-catalog[bot]","-c","user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "commit","-qm","Refresh generated Tyr class index")
            commit=git(work,"rev-parse","HEAD").strip()
            need(set(entries(work,commit))=={DATA,MARKDOWN},"Unexpected publication paths")
            need((ref(repo,BRANCH) or "")==base,"Catalog branch changed")
            git(work,"-c","credential.helper=","-c","credential.helper=!gh auth git-credential",
                "push","origin","HEAD:refs/heads/"+BRANCH)
            need(ref(repo,BRANCH)==commit,"Catalog publication readback failed")
            print("Catalog published",commit)
    if any(x["source_status"]=="stale or unavailable" or x["release_status"]=="stale or unverified"
           for x in state["repositories"].values()):
        raise SystemExit("Catalog has explicitly stale/unverified sections; inspect generation log")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["generate","publish"])
    p.add_argument("path",type=Path)
    a=p.parse_args()
    (generate if a.mode=="generate" else publish)(a.path.resolve())
