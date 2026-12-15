import importlib.util
import copy
import json
import re
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import subprocess
from urllib.error import HTTPError
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import integration_native_clean as clean
import integration_ordinary_receipt as ordinary

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location("shadow_report",ROOT/"scripts/integration_shadow_report.py")
shadow=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shadow)

class ShadowInstallationTests(unittest.TestCase):
    def test_pins_and_separate_read_only_and_native_permissions(self):
        cfg=json.loads((ROOT/".github/native-clean.json").read_text())
        policy=json.loads((ROOT/".github/integration-policy.json").read_text())
        caller=(ROOT/".github/workflows/native-clean.yml").read_text()
        self.assertEqual(cfg["mode"],"native")
        self.assertIs(cfg["allow_clean_advance"],False)
        self.assertEqual(cfg["mode"],"native")
        self.assertNotIn("allow_merge_commit",cfg["baseline"])
        self.assertNotIn("merge_setting_receipt",cfg["baseline"])
        # The retired personal controller is only a historical regression fixture.
        mirror=(ROOT/"docs/history/pre-transfer-repository-settings.md").read_text(encoding="utf-8")
        projected=clean.config_from_mirror(cfg,policy,mirror)
        self.assertIs(projected["baseline"]["merge_setting_receipt"]["value"],True)
        self.assertIn('mirror_path,Path(__file__).resolve()',Path(shadow.__file__).read_text())
        self.assertIn('clean.config_from_mirror(cfg,policy,mirror_path.read_text(encoding="utf-8"))',
                      Path(shadow.__file__).read_text())
        if cfg["schema"]==2:
            self.assertNotIn("allowed_paths",cfg)
            self.assertEqual(cfg["production_policy"],{"schema":1,"kind":"standards","excluded_paths":[]})
            self.assertEqual(policy["ordinary_policy"]["main"]["scope"],"production-v1")
        else:
            self.assertEqual(cfg["allowed_paths"],["docs/integration-shadow-pilot.md"])
            self.assertEqual(cfg["allowed_paths"],policy["ordinary_policy"]["main"]["paths"])
        self.assertEqual(cfg["ledger"]["issue_number"],policy["ledger_issue"])
        self.assertIn("ref: '"+cfg["tooling_sha"]+"'",caller)
        self.assertEqual(cfg["candidate_workflow_blob"],
                         policy["ordinary_policy"]["main"]["workflows"]["standards-gate.yml"]["blob"])
        self.assertIn("issue_comment:",caller)
        self.assertIn("types: [created]",caller)
        self.assertIn("github.event.issue.number == 48",caller)
        self.assertIn("github.event.issue.id == 6771650296",caller)
        self.assertIn("!github.event.issue.pull_request",caller)
        self.assertIn("startsWith(github.event.comment.body, 'tyr-integration-refresh:v1 ')",caller)
        self.assertIn("workflows: [Standards required validation]",caller)
        self.assertIn("workflow_dispatch:",caller)
        self.assertIn("cron: '"+("17 7 * * *" if cfg["schema"]==2 else "17,47 * * * *")+"'",caller)
        revocation=(ROOT/".github/workflows/grant-revocation.yml").read_text()
        self.assertIn("cron: '5,35 * * * *'",revocation)
        self.assertNotIn("tyr-integration-refresh:v1 ",revocation)
        header, jobs=caller.split("jobs:\n",1)
        observe, native_job=jobs.split("  native:\n",1)
        self.assertIn("permissions: {}",header)
        self.assertNotIn(": write",header)
        self.assertNotIn(": write",observe)
        self.assertNotIn("TYR_NATIVE_INTEGRATION_ENABLED",observe)
        self.assertIn("github.event_name == 'issue_comment'",observe)
        self.assertIn("integration_shadow_report.py",observe)
        self.assertNotIn("tyr-integration-execute:v1 ",observe)
        self.assertNotIn("tyr-integration-refresh:v1 ",native_job)
        self.assertIn("tyr-integration-execute:v1 ",native_job)
        self.assertIn("TYR_NATIVE_INTEGRATION_ENABLED: 'true'",native_job)
        self.assertEqual(set(re.findall(r"(?m)^      ([a-z-]+): write$",native_job)),
                         ({"contents","pull-requests","issues"} if cfg["schema"]==2 else {"contents","pull-requests","issues","actions"}))
        self.assertIn("checks: read",native_job)
        self.assertIn("tooling/scripts/integration_native_clean.py",native_job)
        self.assertIn("--settings-mirror local/docs/repository-settings.md",native_job)
        self.assertEqual(cfg["ledger"],{"issue_number":48,"issue_id":6771650296,
                                        "writer_id":41898282,"app_ids":[15368]})
        self.assertEqual(cfg["integrator_ids"],[22598785])
        self.assertEqual(cfg["authorization"]["allowed_app_ids"],[None,1144995])
        self.assertTrue(clean.native_opt_in(projected,{"TYR_NATIVE_INTEGRATION_ENABLED":"true"}))
        self.assertNotIn("write-all",caller)
        self.assertNotIn("secrets.",caller)
        self.assertNotIn("pull_request_target:",caller)
        for job in (observe,native_job):
            self.assertEqual(job.count("persist-credentials: false"),2)
            self.assertIn("ref: '"+cfg["tooling_sha"]+"'",job)
            self.assertIn("ref: ${{ github.sha }}",job)
            self.assertIn("group: tyr-native-integration-main",job)
            self.assertIn("cancel-in-progress: false",job)
            self.assertNotIn("github.event.pull_request.head",job)
            self.assertNotIn("github.event.workflow_run.head_sha",job)
        self.assertEqual(json.loads((ROOT/".github/integration-qa.json").read_text()),{} if cfg["schema"]==2 else {"#48":[]})
    def test_diagnostic_failure_is_sanitized(self):
        rows=[]
        self.assertIsNone(shadow.summary_probe(rows,"Access",Mock(side_effect=ValueError("secret"))))
        self.assertEqual(rows,[("Access","HOLD: observation-failed")])
        self.assertNotIn("secret",shadow.report(rows,None))
    def test_summary_does_not_echo_untrusted_fields(self):
        value={"state":"shadow","results":[{"pr":1,"state":"blocked","head":"a"*40,
               "reason":"<script>bad</script>","authorization":{"review":"private prose"}},
               {"pr":2,"state":"shadow-pass","head":"b"*40,"reason":"verified"},
               {"pr":"bad","state":"shadow-pass","head":"x"}]}
        out=shadow.report([("Access","PASS")],value)
        self.assertIn("shadow-pass",out)
        self.assertIn("See controller evidence",out)
        self.assertNotIn("<script>",out)
        self.assertNotIn("private prose",out)
    def test_empty_and_unexpected_states(self):
        self.assertIn("No exact ready candidate",shadow.report([],{"state":"shadow","results":[]}))
        self.assertIn("unexpected",shadow.report([],{"state":"native-secret"}))

    def test_exact_snapshot_display_and_conflicting_identity(self):
        snap={"repository":clean.REPO,"target":"main","pr":7,
              "head":"a"*40,"base":"b"*40,"candidate":"c"*40,"tree":"d"*40,
              "scope":"1"*64,"paths":"2"*64,"policy":"3"*64}
        def render(row):
            return shadow.report([],{"state":"shadow","results":[row]})
        self.assertIn("a"*40,render({"pr":7,"state":"shadow-pass","snapshot":snap}))
        self.assertIn("invalid snapshot",render({"pr":7,"state":"blocked","snapshot":snap,"head":"f"*40}))
        self.assertIn("invalid snapshot",render({"pr":8,"state":"blocked","snapshot":snap}))
        self.assertIn("unverified",render({"pr":7,"state":"blocked","head":"a"*40}))
        self.assertNotIn("a"*40,render({"pr":7,"state":"blocked","head":"a"*40}))

    def test_ansi_log_transport_preserves_bytes_for_exact_parser(self):
        snap=shadow.HISTORICAL
        # Actual checkout/log marker format, with an ANSI-bearing unrelated line.
        raw=(f"\x1b[32msetup\x1b[0m\nHEAD is now at {snap['candidate'][:7]} Merge "
             f"{snap['head']} into {snap['base']}\n[command]/usr/bin/git log -1 --format=%H\n"
             f"{snap['candidate']}\ncandidate={snap['candidate']} base={snap['base']} "
             f"head={snap['head']} tree={snap['tree']}\n").encode()
        with patch.object(shadow.subprocess,"check_output",return_value=raw) as call:
            captured=shadow.read_native_log(clean.REPO,"test-token",123,ordinary.MAX_LOG)
            self.assertEqual(captured,raw)
            ordinary.log_proof(captured,snap)
            args,kwargs=call.call_args
            self.assertEqual(args[0],["gh","api","--allow-escape-sequences",
                                      f"repos/{clean.REPO}/actions/jobs/123/logs"])
            self.assertEqual(kwargs["stderr"],subprocess.DEVNULL)
            self.assertEqual(kwargs["timeout"],60)
            with self.assertRaises(ordinary.ReceiptStop):
                ordinary.log_proof(captured,dict(snap,tree="0"*40))

    def test_log_transport_failure_and_size_are_bounded(self):
        for error,code in [(subprocess.CalledProcessError(1,["gh"],output=b"secret"),"job-log-transport-failed"),
                           (subprocess.TimeoutExpired(["gh"],60),"job-log-timeout")]:
            rows=[]
            with patch.object(shadow.subprocess,"check_output",side_effect=error):
                self.assertIsNone(shadow.summary_probe(rows,"Log",lambda:shadow.read_native_log(clean.REPO,"secret",1,100)))
            self.assertEqual(rows,[("Log","HOLD: "+code)])
            self.assertNotIn("secret",shadow.report(rows,None))
        with patch.object(shadow.subprocess,"check_output",return_value=b"x"*101):
            with self.assertRaisesRegex(shadow.ProbeHold,"job-log-size-limit"):
                shadow.read_native_log(clean.REPO,"secret",1,100)

    def test_protection_trace_calls_actual_validator_and_holds_on_drift(self):
        cfg=json.loads((ROOT/".github/native-clean.json").read_text())
        b=cfg["baseline"]
        repo={"full_name":clean.REPO,"default_branch":"main","allow_merge_commit":True}
        branch={"name":"main","protected":True,"protection":{"enabled":False}}
        rules=[dict(x,ruleset_id=b["ruleset_id"],ruleset_source_type="Repository",
                    ruleset_source=clean.REPO) for x in b["rules"]]
        detail={"id":b["ruleset_id"],"enforcement":"active",
                "conditions":{"ref_name":{"include":["refs/heads/main"],"exclude":[]}},
                "rules":b["rules"]}
        api=Mock(root="https://api.github.com/repos/"+clean.REPO)
        api.get.side_effect=lambda path:{"":repo,"/branches/main":branch,
                                          "/rulesets/"+str(b["ruleset_id"]):detail}[path]
        api.pages.side_effect=lambda path:iter(rules)
        lines=[]
        self.assertEqual(shadow.protection_diagnostic(api,cfg,clean.baseline,lines.append),
                         clean.existing.digest(b))
        self.assertIn("bypass-visible=no",lines[-1])
        # Unknown source is not echoed, only mismatch flags.
        rules[0]["ruleset_source"]="secret arbitrary value"
        with self.assertRaisesRegex(shadow.ProbeHold,"effective-rules-validation-hold"):
            shadow.protection_diagnostic(api,cfg,clean.baseline,lines.append)
        self.assertIn("ruleset_source-match=no",lines[-1])
        self.assertNotIn("secret arbitrary value","\n".join(lines))
        rules[0]["ruleset_source"]=clean.REPO
        api.pages.side_effect=HTTPError("private",403,"secret",None,None)
        with self.assertRaisesRegex(shadow.ProbeHold,"effective-rules-http-403"):
            shadow.protection_diagnostic(api,cfg,clean.baseline,lines.append)
        self.assertIn("http=403",lines[-1])
        self.assertNotIn("secret","\n".join(lines))

    def test_merge_setting_trace_classifies_without_echoing_value(self):
        self.assertEqual(shadow.merge_setting({}),"absent")
        self.assertEqual(shadow.merge_setting({"allow_merge_commit":True}),"true")
        self.assertEqual(shadow.merge_setting({"allow_merge_commit":False}),"false")
        for value in (None,1,"private arbitrary value",[],{}):
            self.assertEqual(shadow.merge_setting({"allow_merge_commit":value}),"other")

    def test_named_trust_failure_and_candidate_log_projection(self):
        rows=[]
        self.assertIsNone(shadow.summary_probe(rows,"Trust",Mock(side_effect=shadow.ProbeHold("trust-schedule-run"))))
        self.assertEqual(rows,[("Trust","HOLD: trust-schedule-run")])
        snap={"repository":clean.REPO,"target":"main","pr":75,"head":"a"*40,"base":"b"*40,
              "candidate":"c"*40,"tree":"d"*40,"scope":"1"*64,"paths":"2"*64,"policy":"3"*64}
        result={"state":"shadow","results":[{"pr":75,"state":"blocked","snapshot":snap,
                "reason":"no current grant","authorization":{"review":"private prose"}},
                {"pr":76,"state":"blocked","snapshot":snap,"reason":"<secret>"}]}
        lines=shadow.decision_lines(result)
        self.assertEqual(len(lines),2)
        first=json.loads(lines[0].split(": ",1)[1])
        self.assertEqual(first["snapshot"],snap)
        self.assertEqual(first["decision"],"blocked")
        self.assertIn(lines[0],shadow.report([],result))
        self.assertNotIn("private prose","".join(lines))
        second=json.loads(lines[1].split(": ",1)[1])
        self.assertIsNone(second["snapshot"])
        self.assertEqual(second["head"],"invalid snapshot")
        self.assertNotIn("<secret>",lines[1])

    def test_missing_candidate_decision_is_visible_but_not_a_binding(self):
        row={"pr":75,"state":"blocked","reason":"base snapshot stale; no verified current prospective merge"}
        result={"state":"shadow","results":[row]}
        projected=shadow.decisions(result)
        self.assertEqual(projected,[{"pr":75,"head":"unverified","decision":"blocked",
                                    "reason":row["reason"],"snapshot":None}])
        self.assertIn("base snapshot stale",shadow.report([],result))
        self.assertNotIn("No exact ready candidate",shadow.report([],result))
        self.assertIn('"snapshot":null',shadow.decision_lines(result)[0])

    def advance_fixture(self):
        from test_integration_native_clean import SNAP,AUTH,RECEIPT
        handoff={"schema":1,"head":SNAP["head"],"target":"main","writer":"private prose",
                 "depends_on":[],"acceptance":"#48","scope":"private prose"}
        original=dict(SNAP,scope=clean.existing.digest(handoff))
        binding=dict(original,advance={"mode":"one-clean-target-advance","branch":"feature/private-path",
                                      "delta":"6"*64,"max_advances":1})
        auth=dict(copy.deepcopy(AUTH),binding=binding)
        proof={"schema":1,"binding":copy.deepcopy(binding),"base":"7"*40,"head":original["head"],
               "tree":"8"*40,"parents":[original["head"],"7"*40],
               "target_paths":["docs/private-target.md"],"feature_delta":"6"*64,"fresh_ci_required":True}
        return {"state":"shadow-advance","plan":{"authorization":auth,"handoff":handoff,
                "proof":proof,"receipt":copy.deepcopy(RECEIPT),"qa":["private QA prose"],
                "queue_evidence":{"paths_digest":clean.existing.digest(["docs/private-queued.md"]),
                                  "path_count":1}}}

    def test_valid_shadow_advance_is_successful_observation_not_merge_acceptance(self):
        result=self.advance_fixture()
        out=shadow.advance_projection(result)
        self.assertEqual(out["decision"],"shadow-advance")
        self.assertEqual(out["original"],{k:v for k,v in result["plan"]["authorization"]["binding"].items()
                                         if k!="advance"})
        self.assertEqual(out["proof"]["parents"],result["plan"]["proof"]["parents"])
        self.assertEqual(out["proof"]["tree"],"8"*40)
        self.assertEqual(out["proof"]["base"],"7"*40)
        self.assertEqual(out["proof"]["feature_delta"],"6"*64)
        self.assertEqual(out["proof"]["queued_paths_digest"],result["plan"]["queue_evidence"]["paths_digest"])
        self.assertTrue(out["proof"]["fresh_ci_required"])
        self.assertEqual(out["advance"]["binding_digest"],clean.existing.digest(
                         result["plan"]["authorization"]["binding"]))
        self.assertEqual(out["grant_id"],123)
        self.assertEqual(out["original_ci"]["job_id"],40)
        lines=shadow.advance_lines(result)
        self.assertEqual(len(lines),1)
        self.assertIn(lines[0],shadow.report([("Trust","PASS")],result))
        self.assertNotIn("private","".join(lines))
        self.assertEqual(shadow.decision_lines(result),[])
        self.assertTrue(shadow.observation_ok([("Trust","PASS")],result))
        self.assertFalse(shadow.observation_ok([("Trust","HOLD")],result))

    def test_invalid_or_missing_advance_proof_holds(self):
        for section,key,value in (("proof","tree","private text"),
                                  ("proof","parents",["f"*40,"7"*40]),
                                  ("proof","base","a"*40),
                                  ("proof","feature_delta","f"*64),
                                  ("proof","fresh_ci_required",False),
                                  ("proof","target_paths",["z","a"]),
                                  ("proof","schema",True),
                                  ("authorization","review_id",True),
                                  ("handoff","scope","different"),
                                  ("receipt","job_id",999),
                                  ("receipt","tree","f"*40),
                                  ("queue_evidence","paths_digest","private text"),
                                  ("queue_evidence","path_count",True)):
            with self.subTest(section=section,key=key):
                result=self.advance_fixture()
                result["plan"][section][key]=value
                self.assertIsNone(shadow.advance_projection(result))
                self.assertFalse(shadow.observation_ok([("Trust","PASS")],result))
                self.assertEqual(shadow.advance_lines(result),
                                 ["Tyr Shadow advance: HOLD invalid-or-unavailable-plan"])
        result=self.advance_fixture()
        del result["plan"]["queue_evidence"]
        self.assertFalse(shadow.observation_ok([("Trust","PASS")],result))
        self.assertFalse(shadow.observation_ok([],{"state":"shadow-advance"}))

    def test_ordinary_shadow_status_and_decisions_unchanged(self):
        result={"state":"shadow","results":[{"pr":75,"state":"blocked","reason":"no current grant"}]}
        self.assertTrue(shadow.observation_ok([("Trust","PASS")],result))
        self.assertEqual(shadow.advance_lines(result),[])
        self.assertEqual(shadow.decisions(result)[0]["decision"],"blocked")
        for state in ("hold","shadow-derived","shadow-derived-pass","awaiting-fresh-ci","integrated"):
            self.assertFalse(shadow.observation_ok([("Trust","PASS")],{"state":state}))
