#!/usr/bin/env python3
"""Read/update the reviewed non-secret settings block in repository Markdown.

This helper never authenticates an administrator, changes GitHub settings,
or claims a readback happened. The authorized administrator supplies verified
receipts and submits the resulting local Markdown through normal review.
"""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
import re
import sys
from tyr_repository_identity import REPO, REPOSITORY_PATTERN

BEGIN = "<!-- tyr-settings:begin -->"
END = "<!-- tyr-settings:end -->"
BLOCK = re.compile(re.escape(BEGIN)+r"\r?\n"+r"\x60{3}json\r?\n(.*?)\r?\n\x60{3}\r?\n"+re.escape(END), re.S)
NAME = r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
KEY = re.compile(r"(?:repository\."+NAME+r"|actions\.(?:setting|variable|secret)\."+NAME+
                 r"|environment\."+NAME+r"\.(?:setting|variable|secret)\."+NAME+r")")
EVIDENCE = re.compile(r"https://github\.com/(" + REPOSITORY_PATTERN + r")/(?:issues|pull)/[1-9][0-9]*(?:#issuecomment-[1-9][0-9]*)?")
MAX_DOC = 1024*1024
UNAVAILABLE = object()

def require(ok, message):
    if not ok:
        raise ValueError(message)

def unique(pairs):
    result={}
    for k,v in pairs:
        require(k not in result,"duplicate JSON key")
        result[k]=v
    return result

def decode(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:require(False,"nonfinite JSON"))

def timestamp(value):
    require(isinstance(value,str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",value),
            "UTC verification time required")
    return datetime.fromisoformat(value.replace("Z","+00:00"))

def bounded_string(value):
    return isinstance(value,str) and 0<len(value)<=256 and all(32<=ord(c)<127 for c in value)

def equal(a,b):
    # A literal bool is not the integer 1; unset is not omission.
    return type(a) is type(b) and a==b

def validate_entry(key, entry, repo):
    require(isinstance(key,str) and KEY.fullmatch(key),"invalid scoped setting name")
    require(isinstance(entry,dict) and set(entry)=={"kind","value","verified_at","verified_by",
                "workstream","authorization","evidence"},"invalid setting receipt fields")
    kind,value=entry["kind"],entry["value"]
    secret=(".secret." in key)
    require(kind==("secret-presence" if secret else "nonsecret"),"wrong setting classification")
    if secret:
        require(type(value) is bool,"secret metadata must be presence boolean only")
    else:
        # Deliberately scalar and explicitly reviewed as nonsecret. Do not
        # automatically dump arbitrary environment, API bodies or credentials.
        require(value is None or type(value) is bool or type(value) is int and abs(value)<=2**53-1
                or bounded_string(value),"unsupported nonsecret scalar")
        require(not re.search(r"(?i)(?:token|password|passwd|credential|private[_-]?key|api[_-]?key|secret)",
                              key),"credential-like name must use secret-presence metadata")
    timestamp(entry["verified_at"])
    require(isinstance(entry["verified_by"],str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}",entry["verified_by"])
            and bounded_string(entry["workstream"]),"invalid administrator/workstream")
    for field in ("authorization","evidence"):
        link=entry[field]
        match=EVIDENCE.fullmatch(link) if isinstance(link,str) else None
        require(match is not None and (match.group(1) in (repo, "heatwaveqc/Tyr-Development-Standards",
                                               "Tyr-Development/Tyr-Development-Standards")),
                "invalid repository-scoped evidence link")

def validate(data,repo):
    require(isinstance(repo,str) and REPO.fullmatch(repo),"invalid repository")
    require(isinstance(data,dict) and set(data)=={"schema","repository","settings"}
            and type(data["schema"]) is int and data["schema"]==1 and data["repository"]==repo
            and isinstance(data["settings"],dict) and len(data["settings"])<=500,
            "invalid settings mirror or repository mismatch")
    for key,value in data["settings"].items():
        validate_entry(key,value,repo)
    return data

def parse(markdown,repo):
    require(isinstance(markdown,str) and len(markdown.encode("utf-8"))<=MAX_DOC,"invalid Markdown size")
    require(markdown.count(BEGIN)==markdown.count(END)==1,"exactly one settings block required")
    matches=list(BLOCK.finditer(markdown))
    require(len(matches)==1,"malformed settings block")
    return validate(decode(matches[0].group(1)),repo)

def render(data,repo):
    validate(data,repo)
    return BEGIN+"\n"+chr(96)*3+"json\n"+json.dumps(data,indent=2,sort_keys=True,ensure_ascii=True)+"\n"+chr(96)*3+"\n"+END

def lookup(markdown,repo,key,*,observed=UNAVAILABLE):
    entries=parse(markdown,repo)["settings"]
    require(key in entries,"setting not verified in mirror")
    entry=entries[key]
    if observed is not UNAVAILABLE:
        require(equal(entry["value"],observed),"live value contradicts verified mirror")
    return dict(entry,source="mirror" if observed is UNAVAILABLE else "live+mirror")

def update(markdown,repo,key,entry,*,expected_digest):
    require(hashlib.sha256(markdown.encode("utf-8")).hexdigest()==expected_digest,"Markdown changed; reread")
    data=parse(markdown,repo)
    validate_entry(key,entry,repo)
    old=data["settings"].get(key)
    if old is not None:
        require(timestamp(entry["verified_at"])>timestamp(old["verified_at"]) or entry==old,
                "older or conflicting same-time verification")
    data["settings"][key]=entry
    return BLOCK.sub(lambda _:render(data,repo),markdown,count=1)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True)
    p.add_argument("--file",required=True,type=Path)
    sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("validate")
    read=sub.add_parser("lookup")
    read.add_argument("key")
    read.add_argument("--observed-json",help="Exact live value, including explicit null; omit only when policy permits mirror fallback")
    write=sub.add_parser("update")
    write.add_argument("key")
    write.add_argument("--receipt",required=True,type=Path,help="Verified, nonsecret administrator receipt JSON")
    write.add_argument("--expected-digest",required=True)
    args=p.parse_args()
    raw=args.file.read_bytes().decode("utf-8")
    if args.action=="validate":
        parse(raw,args.repo)
        print("Verified mirror structure; SHA256",hashlib.sha256(raw.encode()).hexdigest())
    elif args.action=="lookup":
        observed=UNAVAILABLE if args.observed_json is None else decode(args.observed_json)
        print(json.dumps(lookup(raw,args.repo,args.key,observed=observed),sort_keys=True))
    else:
        receipt=decode(args.receipt.read_text(encoding="utf-8"))
        result=update(raw,args.repo,args.key,receipt,expected_digest=args.expected_digest)
        require(args.file.read_bytes()==raw.encode("utf-8"),"Markdown changed; reread")
        # Local worktree only; normal Git review/expected-head integration
        # remains responsible for concurrent repository changes.
        args.file.write_bytes(result.encode("utf-8"))
        print("Local Markdown updated; review/commit required. No GitHub settings changed.")

if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,OSError) as exc:
        # Do not print arbitrary receipt/API data on failure.
        print("STOP: mirror operation failed ("+type(exc).__name__+")",file=sys.stderr)
        sys.exit(1)
