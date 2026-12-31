import base64
import json
import os
import subprocess
import sys
import textwrap
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

import module_release as m

REPO = "heatwaveqc/Garden-of-Friendship"
MOD = "tmm_friendship_garden"
SHA = "a" * 40
TREE = "b" * 40
PIN = "c" * 40
VERSION = "0.1.0-dev"
META = f'''modLoader="javafml"
license="MIT"
[[mods]]
modId="{MOD}"
version="{VERSION}"
[[dependencies.{MOD}]]
modId="minecraft"
type="required"
versionRange="[1.21.1]"
'''

def request():
    return dict(GITHUB_REPOSITORY=REPO, MOD_ID=MOD, MODE="stage",
                GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
                GITHUB_ACTOR="heatwaveqc", GITHUB_TRIGGERING_ACTOR="heatwaveqc",
                GITHUB_ACTOR_ID="22598785", GITHUB_REPOSITORY_OWNER_ID="22598785",
                RELEASE_ENABLED="true", SOURCE_SHA=SHA, GITHUB_SHA=SHA, VERSION=VERSION,
                CI_RUN_ID="123", CI_PIN=PIN, GITHUB_RUN_ID="456", GITHUB_RUN_ATTEMPT="1")

class ReleaseTests(unittest.TestCase):
    def test_library_prerelease_wrappers_bind_same_immutable_scheme(self):
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        pins = set()
        for name in ("module-dispatch.yml", "module-release.yml"):
            source = (workflows / name).read_text()
            self.assertIn("dev_version_scheme:\n        type: string\n        default: suffix-dev", source)
            self.assertIn("DEV_VERSION_SCHEME: ${{ inputs.dev_version_scheme }}", source)
            refs = [line.split("ref: ", 1)[1].strip() for line in source.splitlines()
                    if line.strip().startswith("ref: ") and "${{" not in line]
            self.assertTrue(refs)
            self.assertTrue(all(len(ref) == 40 and all(c in "0123456789abcdef" for c in ref) for ref in refs))
            pins.update(refs)
        self.assertEqual(len(pins), 1)

    def test_shared_dependency_cache_scope_and_build_contract(self):
        workflows=Path(__file__).resolve().parents[1]/".github/workflows"
        for name,read_only in (
                ("standalone-module-ci.yml", "cache-read-only: ${{ github.ref != 'refs/heads/main' || (github.event_name != 'push' && github.event_name != 'workflow_dispatch') }}"),
                ("module-release.yml", "cache-read-only: true")):
            with self.subTest(workflow=name):
                source=(workflows/name).read_text(encoding="utf-8")
                setup=source.split("uses: gradle/actions/setup-gradle@v4",1)[1].split("\n      - name:",1)[0]
                self.assertIn("cache-disabled: false",setup)
                self.assertIn(read_only,setup)
                self.assertIn("gradle-home-cache-includes: |\n            caches/modules-2\n",setup+"\n")
                self.assertNotIn("cache-encryption-key",setup)
                self.assertNotIn("caches/build-cache",setup) if name == "module-release.yml" else self.assertIn("inputs.compile_output_cache",setup)
                if name == "standalone-module-ci.yml":
                    self.assertIn('args=(--no-daemon --no-build-cache --rerun-tasks check jar)', source)
                    self.assertIn('args=(--no-daemon --no-configuration-cache --console=plain --build-cache --init-script "$init" check jar)',source)
                    self.assertIn("t.outputs.doNotCacheIf",source)
                else:
                    self.assertIn("run: gradle --no-daemon --rerun-tasks check jar",source)

    def test_module_ci_bounded_diagnostics_preserve_command_and_status(self):
        source = (Path(__file__).resolve().parents[1] / ".github/workflows/standalone-module-ci.yml").read_text()
        step = source.split("- name: Compile, run module checks, build local JAR", 1)[1].split("\n      - name:", 1)[0]
        script = textwrap.dedent(step.split("run: |\n", 1)[1])
        self.assertIn("always() && !cancelled()", source)
        self.assertIn("module-ci-diagnostics-", source)
        self.assertIn("module-ci-evidence-", source)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stub = root / "gradle"
            stub.write_text("#!" + sys.executable + "\n"
                            "import os, sys\n"
                            "assert sys.argv[1:] == ['--no-daemon', '--no-build-cache', '--rerun-tasks', 'check', 'jar']\n"
                            "print('漢' * 400000, flush=True)\n"
                            "print('\\n' * 10000, flush=True)\n"
                            "print('::error::ACTIONABLE_ERROR', flush=True)\n"
                            "sys.exit(int(os.environ['TEST_STATUS']))\n")
            stub.chmod(0o755)
            for status in (0, 7):
                with self.subTest(status=status):
                    env = dict(os.environ, RUNNER_TEMP=tmp, PATH=tmp + os.pathsep + os.environ["PATH"], TEST_STATUS=str(status), TYR_COMPILE_CACHE="false")
                    result = subprocess.run(["bash", "-c", script], env=env, cwd=root,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
                    self.assertEqual(result.returncode, status)
                    self.assertLess(len(result.stdout), 8192 if status else 2048)
                    log = root / "tyr-module-diagnostics/gradle.log"
                    self.assertGreater(log.stat().st_size, 1000000)
                    if status:
                        self.assertIn(b"ACTIONABLE_ERROR", result.stdout)
                        self.assertNotIn(b"\n::error::", result.stdout)
                    else:
                        self.assertNotIn(b"ACTIONABLE_ERROR", result.stdout)

    def test_version(self):
        for v in ["0.1.0-dev", "1.2.3", "1.2.3-rc.1"]:
            self.assertEqual(m.valid_version(v), v)
        for v in ["v1.0.0", "../1.0.0", "01.2.3", "1.2.3-01", "1.2", "latest", "1.2.3+bad"]:
            with self.subTest(v=v), self.assertRaises(ValueError):
                m.valid_version(v)

    def test_stage_gate(self):
        self.assertEqual(m.stage_request(request()), (REPO, MOD))
        for key, value in [
            ("GITHUB_RUN_ATTEMPT","2"), ("MODE","rehearse"), ("GITHUB_EVENT_NAME","pull_request"),
            ("GITHUB_REF","refs/heads/feature"), ("GITHUB_ACTOR","other"),
            ("GITHUB_TRIGGERING_ACTOR","other"), ("RELEASE_ENABLED",""),
            ("SOURCE_SHA","d"*40), ("CI_RUN_ID",""), ("CI_PIN","main"),
            ("VERSION","latest"), ("GITHUB_REPOSITORY","other/product")
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.stage_request(dict(request(), **{key: value}))

    def test_organization_release_gate_preserves_human_authority(self):
        repo="Tyr-Development/Garden-of-Friendship"
        e=dict(request(),GITHUB_REPOSITORY=repo,GITHUB_REPOSITORY_OWNER_ID="365746652")
        self.assertEqual(m.stage_request(e),(repo,MOD))
        for bad in (dict(e,GITHUB_REPOSITORY_OWNER_ID="22598785"),
                    dict(e,GITHUB_ACTOR_ID="365746652"),
                    dict(e,GITHUB_ACTOR="other",GITHUB_ACTOR_ID="1",GITHUB_TRIGGERING_ACTOR="other"),
                    dict(e,GITHUB_ACTOR="github-actions[bot]",GITHUB_ACTOR_ID="41898282",GITHUB_TRIGGERING_ACTOR="github-actions[bot]"),
                    dict(e,GITHUB_REPOSITORY="Other/Garden-of-Friendship")):
            with self.assertRaises(ValueError):
                m.stage_request(bad)
        with patch.object(m,"verify_main_ci"),patch.object(m,"require_new_version"):
            self.assertEqual(m.select_stage(e),dict(VERSION=VERSION,SOURCE_SHA=SHA,CI_RUN_ID="123"))

    def test_historical_manifest_requires_same_numeric_repository(self):
        repo="Tyr-Development/Garden-of-Friendship"
        e=dict(request(),GITHUB_REPOSITORY=repo,GITHUB_REPOSITORY_OWNER_ID="365746652",GITHUB_REPOSITORY_ID="123")
        row=dict(id=123,full_name=repo,owner=dict(login="Tyr-Development",id=365746652,type="Organization"))
        read=unittest.mock.Mock(side_effect=[row,row])
        self.assertEqual(m.historical_manifest_repository(e,repo,REPO,read),REPO)
        self.assertEqual(m.historical_manifest_repository(e,repo,repo,unittest.mock.Mock()),repo)
        for bad in (dict(row,id=456),dict(row,full_name=REPO),dict(row,owner=dict(row["owner"],id=1))):
            with self.assertRaises(ValueError):
                m.historical_manifest_repository(e,repo,REPO,unittest.mock.Mock(side_effect=[row,bad]))
        with self.assertRaises(ValueError):
            m.historical_manifest_repository(e,repo,"heatwaveqc/Other",unittest.mock.Mock())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture(root)
            with self.assertRaises(ValueError):
                m.validate_payload(root,repo,MOD,VERSION,SHA)

    def test_one_click_selection(self):
        e = dict(request(), VERSION="", SOURCE_SHA="", CI_RUN_ID="", GITHUB_ACTOR_ID="22598785")
        props = dict(type="file", encoding="base64", content=base64.b64encode(f"mod_id={MOD}\nmod_version={VERSION}\n".encode()).decode())
        run = dict(id=123, created_at="2026-12-02T00:00:00Z", head_sha=SHA, head_branch="main", event="push", path=".github/workflows/module-ci.yml")
        listing = [dict(total_count=1, workflow_runs=[run])]
        with patch.object(m,"verify_main_ci") as verify, patch.object(m,"require_new_version") as unique:
            selected = m.select_stage(e, read=unittest.mock.Mock(side_effect=[dict(object=dict(sha=SHA)),props]), list_pages=unittest.mock.Mock(return_value=listing))
            self.assertEqual(selected, dict(VERSION=VERSION,SOURCE_SHA=SHA,CI_RUN_ID="123"))
            verify.assert_called_once()
            unique.assert_called_once_with(REPO,"v"+VERSION)
        for change in [dict(GITHUB_ACTOR="other"),dict(GITHUB_ACTOR_ID="1"),dict(GITHUB_TRIGGERING_ACTOR="other"),dict(RELEASE_ENABLED=""),dict(GITHUB_RUN_ATTEMPT="2"),dict(GITHUB_REF="refs/heads/feature"),dict(VERSION=VERSION),dict(BRIDGE_REQUEST="1")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                m.select_stage(dict(e,**change), read=unittest.mock.Mock(), list_pages=unittest.mock.Mock())
        with self.assertRaises(ValueError):
            m.select_stage(e, read=unittest.mock.Mock(return_value=dict(object=dict(sha="f"*40))), list_pages=unittest.mock.Mock())
        for rows in [[],[dict(run,head_sha="f"*40)]]:
            with self.assertRaises(ValueError):
                m.select_stage(e,read=unittest.mock.Mock(side_effect=[dict(object=dict(sha=SHA)),props]),list_pages=unittest.mock.Mock(return_value=[dict(total_count=len(rows),workflow_runs=rows)]))
        newest = dict(run,id=124,created_at="2026-12-02T00:01:00Z")
        with patch.object(m,"verify_main_ci",side_effect=ValueError("newest run failed")) as verify,self.assertRaises(ValueError):
            m.select_stage(e,read=unittest.mock.Mock(side_effect=[dict(object=dict(sha=SHA)),props]),list_pages=unittest.mock.Mock(return_value=[dict(total_count=2,workflow_runs=[run,newest])]))
        self.assertEqual(verify.call_args.args[0]["CI_RUN_ID"],"124")

    def test_explicit_dispatch_selection(self):
        with patch.object(m,"verify_main_ci") as verify,patch.object(m,"require_new_version"):
            selected=m.select_stage(request(),read=unittest.mock.Mock(),list_pages=unittest.mock.Mock())
            self.assertEqual(selected,dict(VERSION=VERSION,SOURCE_SHA=SHA,CI_RUN_ID="123"))
            verify.assert_called_once()

    def test_ci_gate(self):
        run = dict(head_sha=SHA, head_branch="main", event="push",
                   path=".github/workflows/module-ci.yml", status="completed",
                   conclusion="success", run_attempt=1, referenced_workflows=[
                       dict(path=f"heatwaveqc/Tyr-Development-Standards/.github/workflows/standalone-module-ci.yml@{PIN}", sha=PIN)])
        jobs = dict(total_count=1, jobs=[dict(name="module / verify", conclusion="success",
                                               steps=[dict(conclusion="success")])])
        artifacts = dict(total_count=1, artifacts=[dict(name="module-ci-evidence-123-1",
                                    expired=False, size_in_bytes=10, id=789)])
        with patch.object(m, "api", side_effect=[dict(object=dict(sha=SHA)),run,jobs,artifacts]):
            self.assertEqual(m.verify_ci(request())["artifact_id"],789)
        for bad in [dict(run, head_sha="e"*40), dict(run, conclusion="failure"), dict(run, event="pull_request"), dict(run, referenced_workflows=[])]:
            with patch.object(m, "api", side_effect=[dict(object=dict(sha=SHA)),bad]), self.assertRaises(ValueError):
                m.verify_ci(request())
        with patch.object(m, "api", side_effect=[dict(object=dict(sha="e"*40))]), self.assertRaises(ValueError):
            m.verify_ci(request())
        with patch.object(m, "api", side_effect=[dict(object=dict(sha=SHA)),run,
                   dict(total_count=1,jobs=[dict(name="module / verify",conclusion="success",steps=[dict(conclusion="skipped")])])]), self.assertRaises(ValueError):
            m.verify_ci(request())

    def test_ci_gate_binds_exact_trusted_workflow_host_and_pin(self):
        original = "heatwaveqc/Tyr-Development-Standards"
        transition = "Tyr-Development/Tyr-Standards-Transition"
        final = "Tyr-Development/Tyr-Development-Standards"
        jobs = dict(total_count=1, jobs=[dict(name="module / verify", conclusion="success",
                                               steps=[dict(conclusion="success")])])
        artifacts = dict(total_count=1, artifacts=[dict(name="module-ci-evidence-123-1",
                         expired=False, size_in_bytes=10, id=789)])
        def verify(expected, actual, *, actual_pin=PIN, actual_sha=PIN):
            e = dict(request(), CI_WORKFLOW_HOST=expected)
            run = dict(head_sha=SHA, head_branch="main", event="push",
                       path=".github/workflows/module-ci.yml", status="completed",
                       conclusion="success", run_attempt=1, referenced_workflows=[
                           dict(path=f"{actual}/.github/workflows/standalone-module-ci.yml@{actual_pin}",
                                sha=actual_sha)])
            read = unittest.mock.Mock(side_effect=[dict(object=dict(sha=SHA)), run, jobs, artifacts])
            return m.verify_main_ci(e, read)
        for host in (original, transition, final):
            with self.subTest(host=host):
                self.assertEqual(verify(host, host)["artifact_id"], 789)
            for other in (original, transition, final, "other/Tyr-Development-Standards"):
                if host != other:
                    with self.subTest(expected=host, actual=other), self.assertRaises(ValueError):
                        verify(host, other)
        with self.assertRaises(ValueError):
            verify("other/Tyr-Development-Standards", "other/Tyr-Development-Standards")
        with self.assertRaises(ValueError):
            verify(transition, transition, actual_pin="d"*40)
        with self.assertRaises(ValueError):
            verify(transition, transition, actual_sha="d"*40)

    def test_scope_aware_release_evidence_requires_complete_full_lane(self):
        from unittest.mock import Mock
        run = dict(head_sha=SHA,head_branch="main",event="push",path=".github/workflows/module-ci.yml",
                   status="completed",conclusion="success",run_attempt=1,referenced_workflows=[
                   dict(path=f"heatwaveqc/Tyr-Development-Standards/.github/workflows/standalone-module-ci.yml@{PIN}",sha=PIN)])
        names = ["Checkout exact candidate","Verify checkout and toolchain selection",
                 "Classify exact candidate and verify full baseline","Retain Markdown-only validation evidence",
                 "Run actions/setup-java@v4","Run gradle/actions/setup-gradle@v4",
                 "Compile, run module checks, build local JAR","Retain separate bounded-CI diagnostic evidence",
                 "Verify tests, JAR metadata and record artifact provenance","Retain verification evidence"]
        steps = [dict(name=n,conclusion="skipped" if i==3 else "success") for i,n in enumerate(names)]
        artifacts=dict(total_count=1,artifacts=[dict(name="module-ci-evidence-123-1",expired=False,size_in_bytes=10,id=789)])
        def verify(steps):
            jobs=dict(total_count=1,jobs=[dict(name="module / verify",conclusion="success",steps=steps)])
            return m.verify_main_ci(request(),Mock(side_effect=[dict(object=dict(sha=SHA)),run,jobs,artifacts]))
        self.assertEqual(verify(steps)["artifact_id"],789)
        resource_steps=[dict(name=n,conclusion="skipped") for n in ("Verify resource validation evidence","Retain resource validation evidence")]
        self.assertEqual(verify(steps+resource_steps)["artifact_id"],789)
        for invalid in (steps+resource_steps[:1],steps+[dict(resource_steps[0],conclusion="success"),resource_steps[1]],
                        [dict(s,conclusion="skipped") if s["name"] in names[-2:] else s for s in steps]+[dict(s,conclusion="success") for s in resource_steps]):
            with self.assertRaises(ValueError):
                verify(invalid)
        for i in range(len(steps)):
            bad=[dict(s) for s in steps]
            bad[i]["conclusion"]="success" if i==3 else "skipped"
            with self.subTest(i=i),self.assertRaises(ValueError):
                verify(bad)
        for bad in (steps[:2]+steps[3:],steps[:5]+steps[6:],steps+[steps[0]],list(reversed(steps))):
            with self.assertRaises(ValueError):
                verify(bad)

    def test_exact_main_dispatched_ci_requires_known_actor(self):
        e=request()
        run=dict(head_sha=SHA,head_branch="main",event="workflow_dispatch",path=".github/workflows/module-ci.yml",status="completed",conclusion="success",run_attempt=1,referenced_workflows=[dict(path=f"heatwaveqc/Tyr-Development-Standards/.github/workflows/standalone-module-ci.yml@{PIN}",sha=PIN)])
        jobs=dict(total_count=1,jobs=[dict(name="module / verify",conclusion="success",steps=[dict(conclusion="success")])])
        artifacts=dict(total_count=1,artifacts=[dict(name="module-ci-evidence-123-1",expired=False,size_in_bytes=10,id=789)])
        for login,uid in [("github-actions[bot]",41898282),("heatwaveqc",22598785)]:
            value=dict(run,actor=dict(login=login,id=uid),triggering_actor=dict(id=uid))
            read=unittest.mock.Mock(side_effect=[dict(object=dict(sha=SHA)),value,jobs,artifacts])
            self.assertEqual(m.verify_main_ci(e,read)["artifact_id"],789)
        for value in [run,dict(run,actor=dict(login="other",id=1),triggering_actor=dict(id=1)),dict(run,actor=dict(login="github-actions[bot]",id=41898282),triggering_actor=dict(id=1))]:
            with self.assertRaises(ValueError):m.verify_main_ci(e,unittest.mock.Mock(side_effect=[dict(object=dict(sha=SHA)),value]))

    def test_duplicate_version(self):
        with patch.object(m, "existing_release", return_value=[dict(draft=True)]), self.assertRaises(ValueError):
            m.require_new_version(REPO,"v"+VERSION)
        with patch.object(m, "existing_release", return_value=[]), patch.object(m, "api", return_value=[dict(ref="refs/tags/v"+VERSION)]), self.assertRaises(ValueError):
            m.require_new_version(REPO,"v"+VERSION)
        with patch.object(m, "existing_release", return_value=[]), patch.object(m, "api", return_value=[]):
            m.require_new_version(REPO,"v"+VERSION)

    def fixture(self, root):
        name=f"{MOD}-{VERSION}.jar"
        jar=root/name
        with zipfile.ZipFile(jar,"w") as z:
            z.writestr("META-INF/neoforge.mods.toml", META)
        native=m.metadata(jar,MOD,VERSION)
        manifest=dict(schema=1,repository=REPO,mod_id=MOD,version=VERSION,tag="v"+VERSION,
                      source_sha=SHA,source_tree=TREE,main_ci=dict(run=123),
                      native_dependencies=native["dependencies"][MOD],license="MIT",
                      junit=dict(tests=2,skipped=0,errors=0,failures=0),
                      jar=dict(name=name,bytes=jar.stat().st_size,sha256=m.sha256(jar)))
        (root/m.MANIFEST).write_text(json.dumps(manifest))
        (root/m.SUMS).write_text(m.sums_text(root,name))
        return jar,manifest

    def test_payload_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            jar,manifest=self.fixture(root)
            self.assertEqual(m.validate_payload(root,REPO,MOD,VERSION,SHA)["jar"]["name"],jar.name)
            with self.assertRaises(ValueError):
                m.validate_payload(root,REPO,MOD,VERSION,"f"*40)
            (root/"unexpected").write_text("bad")
            with self.assertRaises(ValueError):
                m.validate_payload(root,REPO,MOD,VERSION)
            (root/"unexpected").unlink()
            with jar.open("ab") as f:
                f.write(b"changed")
            with self.assertRaises(ValueError):
                m.validate_payload(root,REPO,MOD,VERSION)

    def test_metadata_and_manifest_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            jar,manifest=self.fixture(root)
            manifest["native_dependencies"]=[]
            (root/m.MANIFEST).write_text(json.dumps(manifest))
            (root/m.SUMS).write_text(m.sums_text(root,jar.name))
            with self.assertRaises(ValueError):
                m.validate_payload(root,REPO,MOD,VERSION)
            with self.assertRaises(ValueError):
                m.metadata(jar,MOD,"1.0.0")

    def test_draft_readback_delayed_visibility(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.fixture(root)
            assets=[dict(name=p.name,size=p.stat().st_size,digest="sha256:"+m.sha256(p),state="uploaded") for p in root.iterdir()]
            row=dict(draft=True,tag_name="v"+VERSION,target_commitish=SHA,body="exact notes",prerelease=True,assets=assets)
            sleep=unittest.mock.Mock()
            with patch.object(m,"existing_release",side_effect=[[],[dict(row,assets=assets[:1])],[row]]) as read:
                self.assertEqual(m.verify_created_draft(REPO,"v"+VERSION,SHA,"exact notes",root,sleep=sleep),row)
                self.assertEqual(read.call_count,3)
                self.assertEqual(sleep.call_count,2)
            for bad in [dict(row,target_commitish="f"*40),dict(row,draft=False),dict(row,body="other build"),dict(row,assets=[dict(assets[0],digest="sha256:"+"0"*64)]),dict(row,assets=[dict(assets[0],name="unexpected")])]:
                with patch.object(m,"existing_release",return_value=[bad]) as read,self.assertRaises(ValueError):
                    m.verify_created_draft(REPO,"v"+VERSION,SHA,"exact notes",root,sleep=sleep)
                    self.fail("Conflicting identity must not pass")
                self.assertEqual(read.call_count,1)
            with patch.object(m,"existing_release",return_value=[row,row]),self.assertRaises(ValueError):
                m.verify_created_draft(REPO,"v"+VERSION,SHA,"exact notes",root,sleep=sleep)
            with patch.object(m,"existing_release",return_value=[]) as read,self.assertRaises(ValueError):
                m.verify_created_draft(REPO,"v"+VERSION,SHA,"exact notes",root,attempts=3,sleep=sleep)
            self.assertEqual(read.call_count,3)

if __name__=="__main__":
    unittest.main()
