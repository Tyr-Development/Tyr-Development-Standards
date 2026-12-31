"""Offline fixtures for the existing module console and the single-grant path."""
import base64
import datetime as dt
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

import module_dispatch as d
import module_release as m
import test_module_release as fixtures
from test_module_dispatch import COMMENT, EVENT, ISSUE, NOW, OWNER, REPO, SHA


class Publication(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.root = self.base / "payload"
        self.root.mkdir()
        self.env = dict(fixtures.request(), MODE="publish-dev", CONSOLE_ISSUE=ISSUE,
                        BRIDGE_REQUEST="42", GITHUB_REPOSITORY_ID="789", DEV_REPOSITORY_ID="789",
                        DEV_RIGHTS_BASE="c"*40, GITHUB_OUTPUT=str(self.base/"outputs"))
        self.body = f"/tyr publish-dev {SHA} 0.1.0-dev 123 1 rights-unchanged"
        self.comment = dict(COMMENT, body=self.body)
        self.repo = dict(id=789, full_name=REPO, default_branch="main", visibility="public", owner=OWNER)
        self.ci = dict(id=123, run_attempt=1, status="completed", conclusion="success",
                       event="push", created_at="2026-12-01")
        self.run = dict(id=456, display_title=f"Tyr release publish-dev {SHA} 42", run_attempt=1)
        self.evidence = dict(run=123, attempt=1, artifact_id=7, workflow_pin=fixtures.PIN)
        self.jar, self.manifest = fixtures.ReleaseTests().fixture(self.root)
        self.notices = {"LICENSE": "d"*40, "THIRD_PARTY_NOTICES.md": "e"*40}
        with zipfile.ZipFile(self.jar, "a") as archive:
            for name in self.notices:
                archive.writestr(name, name)
        self.manifest["jar"].update(sha256=m.sha256(self.jar), bytes=self.jar.stat().st_size)
        self.manifest.update(bridge_request="42", release_run=456, release_attempt=1, main_ci=self.evidence)
        (self.root/m.MANIFEST).write_text(json.dumps(self.manifest))
        (self.root/m.SUMS).write_text(m.sums_text(self.root, self.jar.name))
        self.assets = [dict(id=i, name=p.name, size=p.stat().st_size, state="uploaded",
                            digest="sha256:"+m.sha256(p)) for i,p in enumerate(self.root.iterdir(), 1)]
        self.draft = None
        self.public = None
        self.writes = []
        self.notices_changed = False

    def read(self, path):
        prefix = "repos/"+self.env["GITHUB_REPOSITORY"]
        self.assertTrue(path.startswith(prefix))
        key = path[len(prefix):]
        if not key:
            return self.repo
        if key == "/issues/comments/42":
            return self.comment
        if key == "/issues/9":
            return dict(state="open")
        if key.startswith("/git/ref/"):
            return dict(object=dict(type="commit", sha=SHA))
        if key.startswith("/actions/workflows/release.yml/runs?"):
            return dict(total_count=1, workflow_runs=[self.run])
        if key.startswith("/actions/workflows/module-ci.yml/runs?"):
            return dict(total_count=1, workflow_runs=[self.ci])
        if key.startswith("/git/trees/"):
            tree = dict(self.notices)
            if self.notices_changed and key.endswith(SHA):
                tree["LICENSE"] = "0"*40
            return dict(truncated=False, tree=[dict(path=k, sha=v) for k,v in tree.items()])
        if key.startswith("/contents/"):
            name = key.split("/")[2].split("?")[0]
            return dict(sha=self.notices[name], encoding="base64", content=base64.b64encode(name.encode()))
        if key.startswith("/git/commits/"):
            return dict(tree=dict(sha=fixtures.TREE))
        if key.startswith("/git/matching-refs/"):
            return []
        if key.startswith("/releases/"):
            return self.public or self.draft
        self.fail(path)

    def write(self, cmd, **kwargs):
        self.writes.append(cmd)
        if cmd[:3] == ["gh","release","create"]:
            self.assertIn("--draft", cmd)
            if self.env["MODE"] == "publish-dev":
                self.assertIn("--prerelease", cmd)
            self.draft = dict(id=58, name=cmd[3], tag_name=cmd[3], body=cmd[cmd.index("--notes")+1],
                              author=dict(id=41898282), target_commitish=SHA, prerelease=True,
                              assets=self.assets, draft=True, html_url="draft")
        else:
            self.assertEqual(cmd[0:5], ["gh","api","--method","PATCH",f"repos/{self.env['GITHUB_REPOSITORY']}/releases/58"])
            self.assertEqual(json.loads(kwargs["input"]), dict(draft=False, prerelease=True, make_latest="false"))
            self.public = dict(self.draft, immutable=True, draft=False, html_url="public")

    def test_explicit_grant_only(self):
        self.assertEqual(d.parse(self.body)["ci_attempt"], 1)
        for old,new in [("-dev",""),("-dev","-rc"),("rights-unchanged",""),(" 1 "," 0 "),
                        ("publish-dev","stage"),("publish-dev","publish")]:
            with self.subTest(change=old), self.assertRaises(ValueError):
                d.parse(self.body.replace(old,new))
        for changes in [dict(MODE="stage"),dict(VERSION="0.1.1-dev"),dict(GITHUB_RUN_ATTEMPT="2"),
                        dict(DEV_REPOSITORY_ID=""),dict(GITHUB_REPOSITORY_ID="10"),
                        dict(GITHUB_ACTOR_ID="12"),dict(GITHUB_RUN_ID="1000")]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                d.verify_bridge_request(dict(self.env, **changes), self.read, NOW)
        with self.assertRaises(ValueError):
            m.stage_request(dict(self.env, BRIDGE_REQUEST=""))
        with self.assertRaises(ValueError):
            d.verify_bridge_request(self.env, self.read, NOW + dt.timedelta(hours=1))
        d.verify_bridge_request(self.env, self.read, NOW)

    def test_dispatch_exact_mode(self):
        env = dict(self.env, GITHUB_EVENT_NAME="issue_comment")
        write = Mock()
        with patch.object(m, "verify_main_ci", return_value=self.evidence), patch.object(m,"require_new_version"), \
                patch.object(m,"main_current"), patch.object(d,"no_active"):
            d.execute(dict(EVENT, comment=self.comment), env, self.read, write, NOW)
        self.assertEqual(write.call_count, 2)
        self.assertEqual(write.call_args.args[1]["inputs"]["mode"], "publish-dev")

    def test_changed_ci_or_destination(self):
        for change in [dict(id=124),dict(run_attempt=2),dict(conclusion="skipped"),dict(status="queued")]:
            with patch.dict(self.ci, change), self.assertRaises(ValueError):
                d.verify_bridge_request(self.env, self.read, NOW)
        with patch.dict(self.repo, visibility="private"), self.assertRaises(ValueError):
            d.verify_bridge_request(self.env, self.read, NOW)

    def stage(self, write=None):
        with patch.object(m, "api", side_effect=self.read), patch.object(m, "verify_main_ci", return_value=self.evidence), \
                patch.object(m, "existing_release", side_effect=lambda *_: [self.draft] if self.draft else []), \
                patch.object(m.subprocess, "run", side_effect=write or self.write), patch.object(m.time,"sleep"), \
                patch.object(m.dt,"datetime", wraps=dt.datetime) as clock:
            clock.now.return_value = NOW
            m.stage(self.env, self.root)

    def test_release_and_fresh_verification(self):
        self.stage()
        self.assertEqual(len(self.writes), 2)
        outputs = dict(line.split("=") for line in Path(self.env["GITHUB_OUTPUT"]).read_text().splitlines())
        env = dict(self.env, RELEASE_ID=outputs["release_id"], EXPECTED_MANIFEST=outputs["manifest_sha256"],
                   TAG=self.public["tag_name"])
        def download(repo, tag, name, target):
            shutil.copyfile(self.root/name, target)
        with patch.object(m, "api", side_effect=self.read), patch.object(m,"fetch_public",side_effect=download):
            m.verify(env, self.base/"download")
            with self.assertRaises(ValueError):
                m.verify(dict(env,EXPECTED_MANIFEST="f"*64), self.base/"bad-manifest")
            self.jar.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                m.verify(env, self.base/"bad-jar")

    def test_rights_delta_stops_before_draft(self):
        self.notices_changed = True
        with self.assertRaisesRegex(ValueError,"review rights"):
            self.stage()
        self.assertFalse(self.writes)

    def test_revocation_stops_after_draft(self):
        def revoke(*args, **kwargs):
            self.write(*args, **kwargs)
            self.comment.update(updated_at="2026-12-01T22:00:01Z")
        with self.assertRaisesRegex(ValueError, "edited"):
            self.stage(revoke)
        self.assertEqual(len(self.writes), 1)

    def test_draft_corruption_stops_publication(self):
        self.assets[0]["digest"] = "sha256:"+"0"*64
        with self.assertRaisesRegex(ValueError,"conflicts"):
            self.stage()
        self.assertEqual(len(self.writes), 1)

    def test_uncertain_patch_only_reconciles(self):
        def lost_response(*args, **kwargs):
            self.write(*args, **kwargs)
            if self.public:
                raise subprocess.TimeoutExpired("gh", 60)
        self.stage(lost_response)
        self.assertEqual(len(self.writes), 2)
        self.assertTrue(Path(self.env["GITHUB_OUTPUT"]).exists())

    def test_unconfirmed_publish_does_not_repeat(self):
        def failed(cmd, **kwargs):
            if self.draft:
                self.writes.append(cmd)
                raise subprocess.CalledProcessError(1,cmd)
            self.write(cmd, **kwargs)
        with self.assertRaisesRegex(ValueError,"Unconfirmed"):
            self.stage(failed)
        self.assertEqual(len(self.writes), 2)
        self.assertFalse(Path(self.env["GITHUB_OUTPUT"]).exists())

    def test_manual_stage_stays_draft(self):
        self.env.update(MODE="stage", BRIDGE_REQUEST="")
        self.manifest["bridge_request"] = ""
        (self.root/m.MANIFEST).write_text(json.dumps(self.manifest))
        (self.root/m.SUMS).write_text(m.sums_text(self.root,self.jar.name))
        for asset in self.assets:
            file = self.root / asset["name"]
            asset.update(size=file.stat().st_size, digest="sha256:"+m.sha256(file))
        self.stage()
        self.assertEqual(len(self.writes),1)
        self.assertIsNone(self.public)

    def library_context(self):
        repo, version, mod = m.LIBRARY_REPOSITORY, "0.4.1", "tyr_library"
        org = dict(login="Tyr-Development", id=365746652, type="Organization")
        self.env.update(GITHUB_REPOSITORY=repo, GITHUB_REPOSITORY_OWNER_ID="365746652",
                        GITHUB_REPOSITORY_ID=m.LIBRARY_REPOSITORY_ID,
                        DEV_REPOSITORY_ID=m.LIBRARY_REPOSITORY_ID,
                        DEV_VERSION_SCHEME=m.LIBRARY_DEV_VERSION_SCHEME, MOD_ID=mod, VERSION=version)
        self.repo.update(id=int(m.LIBRARY_REPOSITORY_ID), full_name=repo, owner=org)
        self.body = f"/tyr publish-dev {SHA} {version} 123 1 rights-unchanged"
        self.comment.update(body=self.body, author_association="MEMBER",
                            issue_url=f"https://api.github.com/repos/{repo}/issues/{ISSUE}")
        self.jar.unlink()
        self.jar = self.root/f"{mod}-{version}.jar"
        with zipfile.ZipFile(self.jar, "w") as archive:
            archive.writestr("META-INF/neoforge.mods.toml",
                             fixtures.META.replace(fixtures.MOD, mod).replace(fixtures.VERSION, version))
            for name in self.notices:
                archive.writestr(name, name)
        native = m.metadata(self.jar, mod, version)
        self.manifest.update(repository=repo, mod_id=mod, version=version, tag="v"+version,
                             native_dependencies=native["dependencies"][mod])
        self.manifest["jar"].update(name=self.jar.name, bytes=self.jar.stat().st_size, sha256=m.sha256(self.jar))
        (self.root/m.MANIFEST).write_text(json.dumps(self.manifest))
        (self.root/m.SUMS).write_text(m.sums_text(self.root, self.jar.name))
        self.assets = [dict(id=i, name=p.name, size=p.stat().st_size, state="uploaded",
                            digest="sha256:"+m.sha256(p)) for i,p in enumerate(self.root.iterdir(), 1)]
        return dict(EVENT, repository=dict(full_name=repo, owner=org), comment=self.comment)

    def test_library_typed_dispatch_and_read_only(self):
        event = self.library_context()
        env = dict(self.env, GITHUB_EVENT_NAME="issue_comment")
        write = Mock()
        with patch.object(m, "verify_main_ci", return_value=self.evidence), patch.object(m, "require_new_version"), \
                patch.object(m, "main_current"), patch.object(d, "no_active"):
            result = d.execute(event, env, self.read, write, NOW)
            self.assertEqual(result["status"], "DISPATCH-ACCEPTED")
            self.assertEqual(write.call_count, 2)
            self.assertEqual(write.call_args.args[1]["inputs"]["version"], "0.4.1")
            write.reset_mock()
            self.comment["body"] = f"/tyr check {SHA} 0.4.1 123"
            result = d.execute(event, env, self.read, write, NOW)
            self.assertEqual(result["status"], "CHECK-PASS")
            self.assertEqual(result["dev_version_scheme"], m.LIBRARY_DEV_VERSION_SCHEME)
            self.assertFalse(result["dispatched"])
            write.assert_not_called()
            # A prospective check cannot be replayed as a publication grant.
            with self.assertRaises(ValueError):
                d.verify_bridge_request(self.env, self.read, NOW)

    def test_library_plain_version_has_no_other_repository_lane(self):
        event = self.library_context()
        self.assertEqual(d.parse(self.body, self.env)["version"], "0.4.1")
        for changes in [dict(DEV_VERSION_SCHEME="suffix-dev"),
                        dict(DEV_VERSION_SCHEME="unknown"),
                        dict(GITHUB_REPOSITORY="Tyr-Development/Other"),
                        dict(GITHUB_REPOSITORY="heatwaveqc/Tyr-Library"),
                        dict(GITHUB_REPOSITORY_OWNER_ID="22598785"),
                        dict(GITHUB_REPOSITORY_ID="123"),
                        dict(DEV_REPOSITORY_ID="123"),
                        dict(GITHUB_REPOSITORY_ID="123", DEV_REPOSITORY_ID="123")]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                d.parse(self.body, dict(self.env, **changes))
        for version in ("0.4.1-dev", "0.4.1-rc", "00.4.1", "0.4", "0.4.1+foo"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                d.parse(self.body.replace("0.4.1", version), self.env)
        for changes in (dict(id=999), dict(full_name="Tyr-Development/Other"),
                        dict(visibility="private"), dict(owner=OWNER)):
            with patch.dict(self.repo, changes), self.assertRaises(ValueError):
                d.verify_bridge_request(self.env, self.read, NOW)
        for change in ("publish", "stage"):
            with self.assertRaises(ValueError):
                d.parse(self.body.replace("publish-dev", change), self.env)
        with self.assertRaises(ValueError):
            m.stage_request(dict(self.env, BRIDGE_REQUEST=""))
        # Plain version still fails in the legacy parser with no explicit opt-in.
        with self.assertRaises(ValueError):
            d.parse(self.body)

    def test_library_mocked_publish_is_prerelease_never_stable(self):
        self.library_context()
        self.stage()
        self.assertEqual(len(self.writes), 2)
        self.assertTrue(self.public["prerelease"])
        self.assertEqual(self.public["tag_name"], "v0.4.1")
        self.assertIn("--prerelease", self.writes[0])
        outputs = dict(line.split("=") for line in Path(self.env["GITHUB_OUTPUT"]).read_text().splitlines())
        env = dict(self.env, RELEASE_ID=outputs["release_id"], EXPECTED_MANIFEST=outputs["manifest_sha256"],
                   TAG=self.public["tag_name"])
        def download(repo, tag, name, target):
            shutil.copyfile(self.root/name, target)
        with patch.object(m, "api", side_effect=self.read), patch.object(m, "fetch_public", side_effect=download):
            m.verify(env, self.base/"library-download")
            with patch.dict(self.public, prerelease=False), self.assertRaises(ValueError):
                m.verify(env, self.base/"stable-mismatch")

    def test_library_stable_draft_never_publishes(self):
        self.library_context()
        def corrupt(*args, **kwargs):
            self.write(*args, **kwargs)
            self.draft["prerelease"] = False
        with self.assertRaisesRegex(ValueError, "Draft identity conflicts"):
            self.stage(corrupt)
        self.assertEqual(len(self.writes), 1)
        self.assertIsNone(self.public)

    def test_library_manual_plain_stage_is_unchanged(self):
        self.library_context()
        self.env.update(MODE="stage", BRIDGE_REQUEST="")
        self.manifest["bridge_request"] = ""
        (self.root/m.MANIFEST).write_text(json.dumps(self.manifest))
        (self.root/m.SUMS).write_text(m.sums_text(self.root, self.jar.name))
        for asset in self.assets:
            file = self.root / asset["name"]
            asset.update(size=file.stat().st_size, digest="sha256:"+m.sha256(file))
        def plain_draft(*args, **kwargs):
            self.write(*args, **kwargs)
            self.draft["prerelease"] = False
        self.stage(plain_draft)
        self.assertNotIn("--prerelease", self.writes[0])
        self.assertEqual(len(self.writes), 1)
        self.assertIsNone(self.public)
