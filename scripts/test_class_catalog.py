import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import class_catalog as c

class CatalogTests(unittest.TestCase):
    def test_java_parser_no_dependencies_or_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/"src/main/java/p/Example.java"
            p.parent.mkdir(parents=True)
            p.write_text("""package p;
import missing.Unavailable;
/** Atomically replace a snapshot. Further detail. */
public class Example {
  static { throw new RuntimeException("must not run"); }
  public record Pair(int x, int y) {}
  private enum State { A }
  void method(){ class Local {} }
}
interface Secondary { class Member {} }
@interface Marker {}
""")
            result=subprocess.check_output(["java",str(c.PARSER),str(root)],text=True)
            rows={r["name"]:r for r in map(json.loads,result.splitlines())}
            self.assertEqual(set(rows),{"Example","Example.Pair","Example.State","Secondary","Secondary.Member","Marker"})
            self.assertEqual(rows["Example"]["contract"],"Atomically replace a snapshot.")
            self.assertEqual(rows["Secondary"]["visibility"],"package")
            self.assertEqual(rows["Secondary.Member"]["visibility"],"public")
            self.assertEqual(rows["Example.Pair"]["kind"],"record")
            self.assertEqual(rows["Example.State"]["visibility"],"private")
            self.assertEqual(rows["Marker"]["path"],"src/main/java/p/Example.java")
            self.assertEqual(rows["Marker"]["contract"],"")
            self.assertGreater(rows["Marker"]["line"],1)

    def test_syntax_error_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"Bad.java").write_text("class Bad { void f( }")
            p=subprocess.run(["java",str(c.PARSER),str(root)],capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0)

    def test_version_order_including_prereleases(self):
        def release(tag): return dict(tag_name=tag,published_at="now",draft=False)
        self.assertEqual(c.choose_release([release("v0.1.0"),release("v0.2.0-dev"),
                                           release("v0.2.0-rc.1"),release("v0.1.9")])["tag_name"],"v0.2.0-rc.1")
        self.assertEqual(c.choose_release([release("v0.2.0-rc.2"),release("v0.2.0-rc.10")])["tag_name"],"v0.2.0-rc.10")
        self.assertEqual(c.choose_release([release("v0.2.0-rc.10"),release("v0.2.0")])["tag_name"],"v0.2.0")
        self.assertIsNone(c.choose_release([dict(release("v1.0.0"),draft=True)]))

    def test_unchanged_receipts_no_parse_or_download(self):
        source={"sha":"a"*40,"types":[{}]}
        r={"draft":False,"immutable":True,"tag_name":"v1.0.0","published_at":"now","id":1,
           "assets":[dict(name=n,id=i,size=1,digest="sha256:"+"b"*64) for i,n in enumerate(["a","b","c"],1)]}
        old={"source":source,"release":{"key":c.release_key(r)}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,"ref",return_value=source["sha"]), \
             patch.object(c,"api_pages",return_value=[r]), patch.object(c,"fetch") as fetch, \
             patch.object(c,"verify_release") as verify:
            row=c.reconcile_repo(c.LIBRARY,old,Path(tmp))
            self.assertEqual(row["source"],source)
            self.assertEqual(row["release"],old["release"])
            fetch.assert_not_called(); verify.assert_not_called()

    def test_failure_preserves_last_known_good(self):
        old={"source":{"sha":"a"*40,"types":[{}]},"release":{"key":{"tag":"v1.0.0"}}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,"ref",side_effect=ValueError("unavailable")), \
             patch.object(c,"api_pages",return_value=[]):
            row=c.reconcile_repo(c.LIBRARY,old,Path(tmp))
            self.assertEqual(row["source"],old["source"])
            self.assertEqual(row["release"],old["release"])
            self.assertEqual(row["source_status"],"stale or unavailable")
            self.assertEqual(row["release_status"],"stale or unverified")

    def test_empty_repo_explicit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,"ref",return_value="a"*40), \
             patch.object(c,"api_pages",return_value=[]):
            row=c.reconcile_repo(c.LIBRARY,{"source":{"sha":"a"*40,"types":[]}},Path(tmp))
            self.assertEqual(row["source_status"],"no production declarations on main")
            self.assertEqual(row["release_status"],"no published version")

    def test_render_source_release_distinction_and_escaping(self):
        r=dict(package="p",name="A",kind="class",visibility="package",contract="one | two < three",
               members="",path="src/main/java/p/A.java",line=1,blob="b"*40)
        old=dict(sha="a"*40,tree="c"*40,blobs={r["path"]:r["blob"]},types=[r])
        newrow={**r,"blob":"d"*40}
        new=dict(sha="e"*40,tree="f"*40,blobs={r["path"]:newrow["blob"]},types=[newrow])
        empty=dict(source=None,release=None,source_status="stale or unavailable",release_status="no published version")
        state=dict(schema=1,repositories={repo:dict(empty) for repo in c.REPOS})
        state["repositories"][c.LIBRARY]=dict(source=new,source_status="current",release_status="verified",
            release=dict(snapshot=old,sha=old["sha"],key={"tag":"v1.0.0"},compiled=["p.A"],receipt={"run":12}))
        out=c.render(c.validate_state(state))
        self.assertIn("main differs",out)
        self.assertIn("one &#124; two &lt; three",out)
        self.assertIn(new["sha"],out)
        self.assertIn(old["sha"],out)
        self.assertEqual(out,c.render(state))
        self.assertIn("stale or unavailable",out)

    def test_no_mutable_release(self):
        with self.assertRaises(ValueError):
            c.release_key({"immutable":False,"draft":False})

    def test_scope_and_provenance_fail_closed(self):
        with self.assertRaises(ValueError):
            c.url("someone/other")
        with self.assertRaises(ValueError):
            c.validate_state({"schema":1,"repositories":{}})

    def library_env(self, repo):
        return {"GITHUB_REPOSITORY":repo,"GITHUB_REPOSITORY_ID":str(c.REPO_IDS[c.LIBRARY]),
                "GITHUB_REPOSITORY_OWNER_ID":"22598785" if repo==c.LIBRARY else "365746652",
                "GITHUB_REF":"refs/heads/main",
                "GITHUB_WORKFLOW_REF":repo+"/.github/workflows/class-catalog.yml@refs/heads/main"}

    def repo_row(self, logical, canonical):
        from tyr_repository_identity import expected_owner
        login, uid, kind=expected_owner(canonical)
        return dict(id=c.REPO_IDS[logical],full_name=canonical,default_branch="main",
                    owner=dict(login=login,id=uid,type=kind))

    def test_library_caller_identity(self):
        for repo in c.aliases(c.LIBRARY):
            env=self.library_env(repo)
            self.assertEqual(c.library_context(env),repo)
            for key,value in (("GITHUB_REPOSITORY_ID","1"),("GITHUB_REPOSITORY_OWNER_ID","1"),
                              ("GITHUB_REPOSITORY","Tyr-Development/Other"),
                              ("GITHUB_REF","refs/heads/catalog"),("GITHUB_WORKFLOW_REF","other")):
                with self.subTest(repo=repo,key=key),self.assertRaises(ValueError):
                    c.library_context({**env,key:value})

    def test_numeric_resolution_mixed_owners_and_wrong_redirect(self):
        for i,logical in enumerate(c.REPOS):
            canonical=c.aliases(logical)[i%2]
            row=self.repo_row(logical,canonical)
            with patch.object(c,"api_one",return_value=row) as read:
                self.assertEqual(c.resolve_repository(logical),canonical)
                read.assert_called_once_with(f"repos/{logical}",logical)
            for wrong in ({**row,"id":1},{**row,"full_name":"Tyr-Development/Other"},
                          {**row,"owner":{**row["owner"],"id":1}},{**row,"default_branch":"other"}):
                with patch.object(c,"api_one",return_value=wrong),self.assertRaises(ValueError):
                    c.resolve_repository(logical)

    def test_historical_manifest_same_id_only(self):
        logical=c.LIBRARY
        current=c.aliases(logical)[1]
        row=self.repo_row(logical,current)
        with patch.object(c,"api_one",return_value=row):
            self.assertEqual(c.manifest_repository(current,logical),logical)
            self.assertEqual(c.manifest_repository(current,current),current)
            with self.assertRaises(ValueError):
                c.manifest_repository(current,"heatwaveqc/Other")
            with self.assertRaises(ValueError):
                c.manifest_repository(logical,current)
        for wrong in ({**row,"id":1},{**row,"full_name":logical},
                      {**row,"owner":{**row["owner"],"id":1}}):
            with patch.object(c,"api_one",side_effect=[row,wrong]),self.assertRaises(ValueError):
                c.manifest_repository(current,logical)

    def test_schema_one_cache_and_mixed_names(self):
        empty=dict(source=None,release=None,source_status="stale or unavailable",release_status="no published version")
        state=dict(schema=1,repositories={repo:dict(empty) for repo in c.REPOS})
        self.assertEqual(c.validate_state(state),state)
        logical=c.LIBRARY
        row=state["repositories"][logical]
        row["source"]=dict(sha="a"*40,tree="b"*40,blobs={},types=[])
        row["repository"]=c.aliases(logical)[1]
        self.assertIn("https://github.com/Tyr-Development/Tyr-Library/tree/",c.render(c.validate_state(state)))
        self.assertEqual(set(state["repositories"]),set(c.REPOS))
        row["repository"]="Tyr-Development/Other"
        with self.assertRaises(ValueError):
            c.validate_state(state)

    def test_publish_rejects_invalid_payload_before_any_git(self):
        for repo in c.aliases(c.LIBRARY):
            with tempfile.TemporaryDirectory() as tmp, patch.dict(c.os.environ,self.library_env(repo),clear=True), \
                 patch.object(c,"git") as git, patch.object(c,"resolve_repository") as resolve:
                with self.assertRaises(ValueError):
                    c.publish(Path(tmp))
                git.assert_not_called()
                resolve.assert_not_called()

    def test_generation_keeps_cached_identity_and_receipts(self):
        empty=dict(source=None,release=None,source_status="no production declarations on main",
                   release_status="no published version")
        previous={repo:dict(empty) for repo in c.REPOS}
        logical=c.LIBRARY
        moved=c.aliases(logical)[1]
        unavailable=c.REPOS[1]
        previous[unavailable]["source"]=dict(sha="a"*40,tree="b"*40,blobs={},types=[])
        previous[unavailable]["release"]=dict(snapshot=previous[unavailable]["source"],sha="a"*40,
            key={"tag":"v1.0.0"},receipt={"run":12},compiled=[])
        def resolve(key):
            if key==unavailable:
                raise ValueError("wrong numeric ID")
            return moved if key==logical else key
        def reconcile(repo, old, work):
            return dict(old)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(c.os.environ,self.library_env(moved),clear=True), \
             patch.object(c,"resolve_repository",side_effect=resolve), \
             patch.object(c,"catalog_base",return_value=("a"*40,previous)), \
             patch.object(c,"reconcile_repo",side_effect=reconcile) as rec:
            output=Path(tmp)/"out"
            c.generate(output)
            state=json.loads((output/"class-index.json").read_text())
            self.assertEqual(set(state["repositories"]),set(c.REPOS))
            self.assertEqual(state["repositories"][logical]["repository"],moved)
            stale=state["repositories"][unavailable]
            self.assertEqual(stale["release"],previous[unavailable]["release"])
            self.assertEqual(stale["source"],previous[unavailable]["source"])
            self.assertEqual(stale["release_status"],"stale or unverified")
            self.assertEqual(stale["source_status"],"stale or unavailable")
            self.assertEqual(rec.call_count,len(c.REPOS)-1)

    def test_publisher_targets_only_two_paths_and_never_force_pushes(self):
        empty=dict(source=None,release=None,source_status="no production declarations on main",
                   release_status="no published version")
        state=dict(schema=1,repositories={repo:dict(empty) for repo in c.REPOS})
        tracked={name:("100644","blob","b"*40) for name in (c.DATA,c.MARKDOWN)}
        base="a"*40
        commit="c"*40
        for repo in c.aliases(c.LIBRARY):
            for mode in ("changed","unchanged","moved","unexpected-path"):
                with self.subTest(repo=repo,mode=mode), tempfile.TemporaryDirectory() as tmp:
                    payload=Path(tmp)
                    (payload/"base.txt").write_text(base+"\n")
                    (payload/"class-index.json").write_text(c.encoded(state))
                    (payload/"CLASS-INDEX.md").write_text(c.render(state))
                    def fetch(name, sha, work):
                        self.assertEqual((name,sha),(repo,base))
                        work.mkdir()
                    def git(work,*args):
                        if args[0]=="diff":
                            return "" if mode=="unchanged" else c.DATA
                        if args==("rev-parse","HEAD"):
                            return commit
                        return ""
                    refs=[base,base,commit] if mode=="changed" else [commit] if mode=="moved" else [base]
                    with patch.dict(c.os.environ,self.library_env(repo),clear=True), \
                         patch.object(c,"resolve_repository",return_value=repo), \
                         patch.object(c,"ref",side_effect=refs) as ref, \
                         patch.object(c,"fetch",side_effect=fetch), \
                         patch.object(c,"entries",return_value={**tracked,"extra":("100644","blob","b"*40)}
                                      if mode=="unexpected-path" else tracked), \
                         patch.object(c,"git",side_effect=git) as command:
                        if mode in ("moved","unexpected-path"):
                            with self.assertRaises(ValueError):
                                c.publish(payload)
                        else:
                            c.publish(payload)
                        calls=[call.args[1:] for call in command.call_args_list]
                        pushes=[args for args in calls if "push" in args]
                        if mode=="changed":
                            self.assertEqual(len(pushes),1)
                            self.assertEqual(pushes[0][-3:],("push","origin","HEAD:refs/heads/catalog"))
                            self.assertFalse(any("force" in arg for arg in pushes[0]))
                            self.assertIn(("add","--",c.DATA,c.MARKDOWN),calls)
                        else:
                            self.assertFalse(pushes)
                        self.assertTrue(all(call.args==(repo,c.BRANCH) for call in ref.call_args_list))

if __name__=="__main__":
    unittest.main()
