import copy
import hashlib
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import repository_settings_mirror as m

REPO="heatwaveqc/Tyr-Development-Standards"
KEY="repository.allow_merge_commit"
ENTRY={"kind":"nonsecret","value":True,"verified_at":"2026-12-03T19:38:30Z",
       "verified_by":"heatwaveqc","workstream":"Standards integration",
       "authorization":"https://github.com/"+REPO+"/issues/51",
       "evidence":"https://github.com/"+REPO+"/issues/48#issuecomment-7390008108"}
def text(entries=None):
    return "# Local settings\n\nPreserve this prose.\n\n"+m.render(
        {"schema":1,"repository":REPO,"settings":entries if entries is not None else {KEY:ENTRY}},REPO)+"\n\nFooter.\n"
def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

class MirrorTests(unittest.TestCase):
    def test_live_and_mirror_lookup(self):
        self.assertEqual(m.lookup(text(),REPO,KEY)["source"],"mirror")
        self.assertEqual(m.lookup(text(),REPO,KEY,observed=True)["source"],"live+mirror")
        for value in (False,None,1,"true"):
            with self.subTest(value=value),self.assertRaises(ValueError):
                m.lookup(text(),REPO,KEY,observed=value)

    def test_unset_distinct_from_missing(self):
        key="actions.variable.TYR_RELEASE_ENABLED"
        doc=text({key:dict(ENTRY,value=None)})
        self.assertIsNone(m.lookup(doc,REPO,key,observed=None)["value"])
        with self.assertRaises(ValueError):
            m.lookup(doc,REPO,KEY)

    def test_scope_and_duplicates(self):
        doc=text()
        for broken in (doc+doc,doc.replace('"schema": 1','"schema": 1, "schema": 1'),
                       doc.replace(m.END,""),doc.replace('"repository": "'+REPO+'"','"repository": "heatwaveqc/Other"')):
            with self.assertRaises(ValueError):
                m.parse(broken,REPO)
        with self.assertRaises(ValueError):
            m.parse(doc,"heatwaveqc/Other")

    def test_environment_scoped_values(self):
        a="environment.tyr-release.variable.TYR_RELEASE_ENABLED"
        b="actions.variable.TYR_RELEASE_ENABLED"
        doc=text({a:dict(ENTRY,value="false"),b:dict(ENTRY,value="true")})
        self.assertEqual(m.lookup(doc,REPO,a)["value"],"false")
        self.assertEqual(m.lookup(doc,REPO,b)["value"],"true")

    def test_secret_presence_only(self):
        key="actions.secret.CURSEFORGE_API_KEY"
        doc=text({key:dict(ENTRY,kind="secret-presence",value=True)})
        self.assertTrue(m.lookup(doc,REPO,key)["value"])
        for k,e in ((key,dict(ENTRY,value="secret")), (key,dict(ENTRY,kind="secret-presence",value="secret")),
                    ("actions.variable.API_TOKEN",dict(ENTRY,value="secret"))):
            with self.assertRaises(ValueError):
                m.validate_entry(k,e,REPO)

    def test_update_preserves_prose_and_other_receipts(self):
        extra="actions.variable.TYR_RELEASE_ENABLED"
        doc=text({KEY:ENTRY,extra:dict(ENTRY,value="false")})
        newer=dict(ENTRY,value=False,verified_at="2026-12-03T19:39:30Z")
        out=m.update(doc,REPO,KEY,newer,expected_digest=digest(doc))
        self.assertTrue(out.startswith("# Local settings\n\nPreserve this prose."))
        self.assertTrue(out.endswith("\n\nFooter.\n"))
        self.assertEqual(m.parse(out,REPO)["settings"],{KEY:newer,extra:dict(ENTRY,value="false")})
        self.assertEqual(m.update(out,REPO,KEY,newer,expected_digest=digest(out)),out)

    def test_stale_or_conflicting_update_holds(self):
        doc=text()
        for receipt,d in [(dict(ENTRY,value=False),digest(doc)),
                          (dict(ENTRY,verified_at="2026-12-03T19:37:30Z"),digest(doc)),
                          (ENTRY,"0"*64)]:
            with self.assertRaises(ValueError):
                m.update(doc,REPO,KEY,receipt,expected_digest=d)

    def test_evidence_and_type_validation(self):
        for e in (dict(ENTRY,evidence="https://example.org/secret"),
                  dict(ENTRY,authorization="https://github.com/heatwaveqc/Other/issues/1"),
                  dict(ENTRY,verified_at="not a time"),dict(ENTRY,value={"token":"secret"}),
                  dict(ENTRY,verified_by=""),dict(ENTRY,value="bad\nvalue")):
            with self.assertRaises(ValueError):
                m.validate_entry(KEY,e,REPO)

    def test_org_mirror_requires_current_scope_and_evidence(self):
        repo="Tyr-Development/Tyr-Prefab"
        entry=dict(ENTRY,evidence=f"https://github.com/{repo}/issues/9")
        data=dict(schema=1,repository=repo,settings={KEY:entry})
        self.assertEqual(m.parse(m.render(data,repo),repo),data)
        for invalid in ("heatwaveqc/Tyr-Prefab","Tyr-Development/Other","Other/Tyr-Prefab"):
            with self.assertRaises(ValueError):
                m.parse(m.render(data,repo),invalid)
        m.validate_entry(KEY,dict(entry,evidence="https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51"),repo)
        for evidence in ("https://github.com/Tyr-Development/Tyr-Standards-Transition/issues/51",
                         "https://github.com/heatwaveqc/Tyr-Prefab/issues/9",
                         "https://github.com/Tyr-Development/Other/issues/9"):
            with self.assertRaises(ValueError):
                m.validate_entry(KEY,dict(entry,evidence=evidence),repo)

    def test_installed_standards_mirror(self):
        path=Path(__file__).resolve().parents[1]/"docs/repository-settings.md"
        entry=m.lookup(path.read_text(),"Tyr-Development/Tyr-Development-Standards",KEY)
        self.assertIs(entry["value"],True)
        self.assertEqual(entry["evidence"],"https://github.com/Tyr-Development/Tyr-Development-Standards/issues/51#issuecomment-7753236357")
        self.assertIs(m.lookup(path.read_text(),"Tyr-Development/Tyr-Development-Standards","repository.allow_auto_merge")["value"],True)
