#!/usr/bin/env python3
"""Generate reviewable, immutable Tyr module workflow callers, never dispatch a build."""
import argparse
from pathlib import Path
import re

TEMPLATES = Path(__file__).resolve().parent.parent / "templates/module-workflows"
PINS = dict(CI_PIN="36e5713e7b2de10575a1bc8d4064c3e01ddba1be",
            RELEASE_PIN="2ce66915368eacdab8ebecce854a71e1188350fd",
            DISPATCH_PIN="2ce66915368eacdab8ebecce854a71e1188350fd")
NAMES = ("module-ci.yml", "release.yml", "module-dispatch.yml")

def render(mod_id, gradle_version, console_issue, keep_existing_ci=False,
           dependency_id="", dependency_range="", pins=None, existing_ci_pin=""):
    if not re.fullmatch(r"[a-z][a-z0-9_]+", mod_id):
        raise ValueError("Invalid native mod ID")
    if gradle_version not in ("8.14.3", "9.2.1"):
        raise ValueError("Unsupported Gradle version")
    if not re.fullmatch(r"[1-9][0-9]*", str(console_issue)):
        raise ValueError("Invalid console issue")
    pins = PINS if pins is None else pins
    if set(pins) != set(PINS) or not all(re.fullmatch(r"[0-9a-f]{40}", x) for x in pins.values()):
        raise ValueError("Full immutable workflow pins required")
    if any(pins[key] != PINS[key] for key in ("RELEASE_PIN", "DISPATCH_PIN")):
        raise ValueError("One-click caller requires the reviewed compatible release and dispatch workflow pins")
    if keep_existing_ci:
        if not re.fullmatch(r"[0-9a-f]{40}", existing_ci_pin):
            raise ValueError("Preserving existing CI requires its verified exact immutable workflow pin")
        pins = dict(pins, CI_PIN=existing_ci_pin)
    elif existing_ci_pin:
        raise ValueError("Existing CI pin is only valid when preserving CI")
    if bool(dependency_id) != bool(dependency_range):
        raise ValueError("Both dependency ID and range are required")
    if dependency_id and (not re.fullmatch(r"[a-z][a-z0-9_]+", dependency_id)
                          or not re.fullmatch(r"[\[\](),.0-9A-Za-z_-]+", dependency_range)):
        raise ValueError("Invalid dependency metadata contract")
    if keep_existing_ci and dependency_id:
        raise ValueError("Existing CI must preserve its own dependency checks")
    dep = (f"      required_dependency_id: {dependency_id}\n"
           f"      required_dependency_range: '{dependency_range}'\n") if dependency_id else ""
    values = dict(pins, MOD_ID=mod_id, GRADLE_VERSION=gradle_version,
                  CONSOLE_ISSUE=str(console_issue), DEPENDENCY_CONTRACT=dep)
    result = {}
    for name in NAMES:
        if keep_existing_ci and name == "module-ci.yml":
            continue
        text = (TEMPLATES/(name+".in")).read_text(encoding="utf-8")
        for k, v in values.items():
            text = text.replace("@@"+k+"@@", v)
        if "@@" in text:
            raise ValueError("Unexpanded template parameter")
        result[".github/workflows/"+name] = text
    return result

def write_bundle(output, files):
    output = Path(output)
    if output.exists():
        raise ValueError("Output directory must not already exist; never overwrite")
    output.mkdir(parents=True)
    for name, text in files.items():
        p = output/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mod-id", required=True)
    p.add_argument("--gradle-version", required=True)
    p.add_argument("--console-issue", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--keep-existing-ci", action="store_true", help="Preserve a verified exact CI caller already using the canonical organization Standards host")
    p.add_argument("--existing-ci-pin", default="")
    p.add_argument("--dependency-id", default="")
    p.add_argument("--dependency-range", default="")
    args = p.parse_args()
    files = render(args.mod_id,args.gradle_version,args.console_issue,args.keep_existing_ci,
                   args.dependency_id,args.dependency_range,existing_ci_pin=args.existing_ci_pin)
    write_bundle(args.output,files)
    print("Generated reviewable caller bundle:",", ".join(sorted(files)))
    print("No repository settings changed, builds dispatched or releases enabled.")

if __name__ == "__main__":
    main()
