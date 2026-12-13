import datetime as dt
import unittest
from unittest.mock import Mock, patch
import module_dispatch as d

REPO = "heatwaveqc/Garden-of-Friendship"
SHA = "a"*40
ISSUE = "9"
CID = 42
NOW = dt.datetime(2026,12,1,22,0,tzinfo=dt.timezone.utc)
OWNER = dict(login="heatwaveqc", id=22598785, type="User")
BODY = f"/tyr stage {SHA} 0.1.0-dev 123"
COMMENT = dict(id=CID, body=BODY, issue_url=f"https://api.github.com/repos/{REPO}/issues/9",
               author_association="OWNER", user=OWNER, created_at="2026-12-01T21:59:00Z",updated_at="2026-12-01T21:59:00Z")
EVENT = dict(action="created", repository=dict(full_name=REPO,owner=OWNER),
             issue=dict(number=9,state="open"),comment=COMMENT,sender=OWNER)
ENV = dict(GITHUB_REPOSITORY=REPO,GITHUB_REPOSITORY_OWNER_ID="22598785",CONSOLE_ISSUE=ISSUE,GITHUB_EVENT_NAME="issue_comment",
           GITHUB_REF="refs/heads/main",GITHUB_RUN_ATTEMPT="1",RELEASE_ENABLED="true",
           GITHUB_SHA=SHA,CI_PIN="b"*40)

class DispatchTests(unittest.TestCase):
    def test_parse_and_event(self):
        self.assertEqual(d.validate_event(EVENT,REPO,ISSUE)["source_sha"],SHA)
        for event in [dict(EVENT,sender=dict(OWNER,id=1)),dict(EVENT,action="edited"),
                      dict(EVENT,issue=dict(number=8,state="open")),
                      dict(EVENT,issue=dict(number=9,state="open",pull_request={} or {"url":"x"}))]:
            with self.assertRaises(ValueError):
                d.validate_event(event,REPO,ISSUE)
        for body in [BODY+"; ls",BODY+"\n"+BODY,BODY.replace("stage","publish"),BODY.replace("0.1.0-dev","latest")]:
            with self.assertRaises(ValueError):
                d.parse(body)

    def test_live_comment(self):
        self.assertEqual(d.live_comment(Mock(side_effect=[COMMENT,dict(state="open")]),REPO,ISSUE,CID,NOW)["mode"],"stage")
        for comment in [dict(COMMENT,updated_at="2026-12-01T21:59:01Z"),
                        dict(COMMENT,created_at="2026-12-01T21:00:00Z",updated_at="2026-12-01T21:00:00Z"),
                        dict(COMMENT,issue_url="wrong"),dict(COMMENT,user=dict(OWNER,id=1))]:
            with self.assertRaises(ValueError):
                d.live_comment(Mock(return_value=comment),REPO,ISSUE,CID,NOW)

    def test_org_identity_is_not_human_authority(self):
        repo = "Tyr-Development/Garden-of-Friendship"
        org = dict(login="Tyr-Development", id=365746652, type="Organization")
        comment = dict(COMMENT, issue_url=f"https://api.github.com/repos/{repo}/issues/9", author_association="MEMBER")
        event = dict(EVENT, repository=dict(full_name=repo, owner=org), comment=comment)
        env = dict(ENV, GITHUB_REPOSITORY=repo, GITHUB_REPOSITORY_OWNER_ID="365746652")
        self.assertEqual(d.validate_event(event,repo,ISSUE)["mode"],"stage")
        self.assertEqual(d.live_comment(Mock(side_effect=[comment,dict(state="open")]),repo,ISSUE,CID,NOW)["mode"],"stage")
        for bad in (dict(event, repository=dict(full_name=repo,owner=OWNER)),
                    dict(event, repository=dict(full_name=repo,owner=dict(org,id=1))),
                    dict(event, sender=dict(OWNER,id=1)),
                    dict(event, comment=dict(comment,user=dict(OWNER,id=1))),
                    dict(event, comment=dict(comment,author_association="COLLABORATOR")),
                    dict(event, comment=dict(comment,user=org))):
            with self.subTest(event=bad),self.assertRaises(ValueError):
                d.validate_event(bad,repo,ISSUE)
        with self.assertRaises(ValueError):
            d.validate_event(dict(EVENT,comment=dict(COMMENT,author_association="MEMBER")),REPO,ISSUE)
        for bad in (dict(comment,user=dict(OWNER,id=1)),dict(comment,author_association="NONE"),
                    dict(comment,author_association="CONTRIBUTOR"),dict(comment,author_association="COLLABORATOR",user=dict(OWNER,id=1))):
            with self.assertRaises(ValueError):
                d.live_comment(Mock(return_value=bad),repo,ISSUE,CID,NOW)
        with self.assertRaises(ValueError):
            d.execute(event,dict(env,GITHUB_REPOSITORY_OWNER_ID="22598785"),Mock(),Mock(),NOW)
        with patch.object(d,"live_comment",return_value=d.parse(BODY)),patch("module_release.verify_main_ci",return_value={"run":123}),patch("module_release.require_new_version"),patch("module_release.main_current"),patch.object(d,"no_active"):
            write=Mock()
            self.assertTrue(d.execute(event,env,Mock(),write,NOW)["dispatched"])
            self.assertEqual(write.call_count,2)
        bridge=dict(env,GITHUB_EVENT_NAME="workflow_dispatch",GITHUB_ACTOR="github-actions[bot]",
                    GITHUB_TRIGGERING_ACTOR="github-actions[bot]",GITHUB_ACTOR_ID="41898282",
                    BRIDGE_REQUEST="42",SOURCE_SHA=SHA,VERSION="0.1.0-dev",CI_RUN_ID="123",GITHUB_RUN_ID="999")
        run=dict(display_title=f"Tyr release stage {SHA} 42",id=999,run_attempt=1)
        def read():
            return Mock(side_effect=[comment,dict(state="open"),dict(object=dict(type="commit",sha=SHA)),
                                     dict(total_count=1,workflow_runs=[run])])
        d.verify_bridge_request(bridge,read(),NOW)
        for bad in (dict(bridge,GITHUB_ACTOR_ID="1"),dict(bridge,GITHUB_REPOSITORY_OWNER_ID="22598785")):
            with self.assertRaises(ValueError):
                d.verify_bridge_request(bad,read(),NOW)

    def test_org_rest_viewer_association_is_not_event_authority(self):
        repo = "Tyr-Development/Tyr-Prefab"
        org = dict(login="Tyr-Development", id=365746652, type="Organization")
        body = BODY.replace("stage", "check")
        event_comment = dict(COMMENT, body=body, author_association="MEMBER",
                             issue_url=f"https://api.github.com/repos/{repo}/issues/9")
        event = dict(EVENT, repository=dict(full_name=repo, owner=org), comment=event_comment)
        env = dict(ENV, GITHUB_REPOSITORY=repo, GITHUB_REPOSITORY_OWNER_ID="365746652")
        rest = dict(event_comment, author_association="COLLABORATOR")
        with patch("module_release.verify_main_ci", return_value={"run":123}), patch("module_release.require_new_version"), patch("module_release.main_current"), patch.object(d, "no_active"):
            write = Mock()
            result = d.execute(event, env, Mock(side_effect=[rest, dict(state="open")]), write, NOW)
            self.assertEqual(result["status"], "CHECK-PASS")
            write.assert_not_called()
            for bad in (
                dict(rest, id=CID+1),
                dict(rest, issue_url=COMMENT["issue_url"]),
                dict(rest, user=dict(OWNER, id=1)),
                dict(rest, user=dict(OWNER, login="other")),
                dict(rest, user=dict(OWNER, type="Bot")),
                dict(rest, author_association="NONE"),
                dict(rest, author_association="CONTRIBUTOR"),
                dict(rest, body=BODY),
                dict(rest, updated_at="2026-12-01T21:59:01Z"),
                dict(rest, created_at="2026-12-01T21:58:00Z", updated_at="2026-12-01T21:58:00Z"),
            ):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    d.execute(event, env, Mock(side_effect=[bad, dict(state="open")]), write, NOW)
                write.assert_not_called()
            with self.assertRaises(ValueError):
                d.execute(dict(event, comment=rest), env, Mock(), write, NOW)
            write.assert_not_called()
        # A personal repository still requires OWNER on both surfaces.
        with self.assertRaisesRegex(ValueError, "REST association mismatch"):
            d.live_comment(Mock(return_value=dict(COMMENT, author_association="COLLABORATOR")), REPO, ISSUE, CID, NOW)
        # Downstream staging accepts REST corroboration only with its existing
        # actor, exact command, atomic receipt and unique run checks.
        stage = dict(rest, body=BODY)
        bridge = dict(env, GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_ACTOR="github-actions[bot]",
                      GITHUB_TRIGGERING_ACTOR="github-actions[bot]", GITHUB_ACTOR_ID="41898282",
                      BRIDGE_REQUEST="42", SOURCE_SHA=SHA, VERSION="0.1.0-dev", CI_RUN_ID="123", GITHUB_RUN_ID="999")
        run = dict(display_title=f"Tyr release stage {SHA} 42", id=999, run_attempt=1)
        def read(comment=stage, receipt=None, runs=None):
            return Mock(side_effect=[comment, dict(state="open"),
                                     dict(object=receipt or dict(type="commit", sha=SHA)),
                                     runs or dict(total_count=1, workflow_runs=[run])])
        d.verify_bridge_request(bridge, read(), NOW)
        for api in (read(dict(stage, user=dict(OWNER,id=1))), read(dict(stage, body=body)),
                    read(receipt=dict(type="commit",sha="c"*40)),
                    read(runs=dict(total_count=2,workflow_runs=[run,dict(run,id=1000)]))):
            with self.assertRaises(ValueError):
                d.verify_bridge_request(bridge, api, NOW)
        with self.assertRaises(ValueError):
            d.verify_bridge_request(dict(bridge,GITHUB_ACTOR_ID="1"), read(), NOW)

    def test_dispatch_and_read_only(self):
        for mode in ("check","stage"):
            body=BODY.replace("stage",mode)
            event=dict(EVENT,comment=dict(COMMENT,body=body))
            write=Mock()
            with patch.object(d,"live_comment",return_value=d.parse(body)), patch("module_release.verify_main_ci",return_value={"run":123}),patch("module_release.require_new_version"),patch("module_release.main_current"),patch.object(d,"no_active"):
                r=d.execute(event,ENV,Mock(),write,NOW)
            self.assertEqual(r["dispatched"],mode=="stage")
            self.assertEqual(write.call_count,2 if mode=="stage" else 0)
            if mode=="stage":
                self.assertEqual(write.call_args_list[0].args[1],dict(ref="refs/tags/tyr-release-request/42",sha=SHA))
                self.assertEqual(write.call_args_list[1].args[1]["inputs"]["bridge_request"],"42")
        with patch.object(d,"live_comment",return_value=d.parse(BODY)),patch("module_release.verify_main_ci"),patch("module_release.require_new_version"),patch("module_release.main_current"),patch.object(d,"no_active"):
            write=Mock(side_effect=ValueError("already reserved"))
            with self.assertRaises(ValueError):
                d.execute(EVENT,ENV,Mock(),write,NOW)
            self.assertEqual(write.call_count,1)
        for e in [dict(ENV,RELEASE_ENABLED=""),dict(ENV,GITHUB_RUN_ATTEMPT="2"),dict(ENV,GITHUB_SHA="c"*40)]:
            with patch.object(d,"live_comment",return_value=d.parse(BODY)):
                with self.assertRaises(ValueError):
                    d.execute(EVENT,e,Mock(),Mock(),NOW)

    def test_downstream_receipt(self):
        e=dict(ENV,GITHUB_EVENT_NAME="workflow_dispatch",GITHUB_ACTOR="github-actions[bot]",
               GITHUB_TRIGGERING_ACTOR="github-actions[bot]",GITHUB_ACTOR_ID="41898282",BRIDGE_REQUEST="42",SOURCE_SHA=SHA,
               VERSION="0.1.0-dev",CI_RUN_ID="123",GITHUB_RUN_ID="999")
        run=dict(display_title=f"Tyr release stage {SHA} 42",id=999,run_attempt=1)
        def read(ref=None,runs=None):
            return Mock(side_effect=[COMMENT,dict(state="open"),dict(object=ref or dict(type="commit",sha=SHA)),runs or dict(total_count=1,workflow_runs=[run])])
        d.verify_bridge_request(e,read(),NOW)
        for r in [read(dict(type="commit",sha="c"*40)),read(runs=dict(total_count=2,workflow_runs=[run,dict(run,id=1000)]))]:
            with self.assertRaises(ValueError):
                d.verify_bridge_request(e,r,NOW)
        for bad in [dict(e,GITHUB_RUN_ATTEMPT="2"),dict(e,GITHUB_ACTOR="other"),dict(e,VERSION="0.2.0")]:
            with self.assertRaises(ValueError):
                d.verify_bridge_request(bad,read(),NOW)

if __name__=="__main__":
    unittest.main()
