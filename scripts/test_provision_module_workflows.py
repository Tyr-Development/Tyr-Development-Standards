import tempfile
import unittest
from pathlib import Path
from provision_module_workflows import render,write_bundle,PINS

class ProvisionTests(unittest.TestCase):
    def test_fresh(self):
        files=render("tyr_example","9.2.1","17")
        self.assertEqual(len(files),3)
        for name,text in files.items():
            self.assertNotIn("@@",text)
            self.assertIn("uses: Tyr-Development/Tyr-Development-Standards/.github/workflows/",text)
            self.assertNotIn("uses: heatwaveqc/Tyr-Development-Standards/",text)
            self.assertNotIn("tmm_friendship_garden",text)
        ci=files[".github/workflows/module-ci.yml"]
        release=files[".github/workflows/release.yml"]
        bridge=files[".github/workflows/module-dispatch.yml"]
        self.assertIn("mod_id: tyr_example",ci)
        self.assertEqual(PINS["CI_PIN"], "36e5713e7b2de10575a1bc8d4064c3e01ddba1be")
        self.assertEqual(PINS["RELEASE_PIN"], "2ce66915368eacdab8ebecce854a71e1188350fd")
        self.assertEqual(PINS["DISPATCH_PIN"], PINS["RELEASE_PIN"])
        self.assertIn("actions: read", ci)
        self.assertNotIn("compile_output_cache: true", ci)
        self.assertIn(PINS["CI_PIN"],ci)
        self.assertIn("ci_pin: " + PINS["CI_PIN"], release)
        self.assertIn("ci_pin: " + PINS["CI_PIN"], bridge)
        self.assertIn(PINS["RELEASE_PIN"],release)
        self.assertIn(PINS["DISPATCH_PIN"],bridge)
        self.assertIn("console_issue: '17'",release)
        self.assertIn("console_issue: '17'",bridge)
        self.assertIn("default: stage",release)
        self.assertIn("options: [stage, rehearse, verify]",release)
        self.assertIn("blank = automatic",release)
        self.assertIn("|| 'rehearse'",release)
        self.assertIn("types: [created]",bridge)

    def test_preserve_existing_ci(self):
        existing = "a7d47e9fabad6511c7e1958d24a6c1c1f7a18d22"
        files=render("tyr_library","8.14.3","10",True,existing_ci_pin=existing)
        self.assertIn("ci_pin: " + existing, files[".github/workflows/release.yml"])
        self.assertIn("ci_pin: " + existing, files[".github/workflows/module-dispatch.yml"])
        with self.assertRaises(ValueError):
            render("tyr_library","8.14.3","10",True)
        with self.assertRaises(ValueError):
            render("tyr_library","8.14.3","10",True,existing_ci_pin="main")
        with self.assertRaises(ValueError):
            render("tyr_library","8.14.3","10",False,existing_ci_pin=existing)
        self.assertNotIn(".github/workflows/module-ci.yml",files)
        self.assertIn("gradle_version: '8.14.3'",files[".github/workflows/release.yml"])

    def test_exact_dependency(self):
        files=render("tyr_prefab","9.2.1",8,False,"prefab","[1.0.9]")
        self.assertIn("required_dependency_range: '[1.0.9]'",files[".github/workflows/module-ci.yml"])

    def test_reject_bad_inputs(self):
        for args in [("x\njobs:","9.2.1","8"),("tyr_x","main","8"),("tyr_x","9.2.1","0")]:
            with self.assertRaises(ValueError):
                render(*args)
        with self.assertRaises(ValueError):
            render("tyr_x","9.2.1","8",pins=dict(PINS,CI_PIN="main"))
        with self.assertRaises(ValueError):
            render("tyr_x","9.2.1","8",pins=dict(PINS,RELEASE_PIN="0b5f0c30f6b09bb52c3bb7646b3d55e09d67b182"))
        with self.assertRaises(ValueError):
            render("tyr_x","9.2.1","8",pins=dict(PINS,DISPATCH_PIN="0b5f0c30f6b09bb52c3bb7646b3d55e09d67b182"))
        with self.assertRaises(ValueError):
            render("tyr_x","9.2.1","8",False,"prefab","'bad")
        with self.assertRaises(ValueError):
            render("tyr_x","9.2.1","8",True,"prefab","[1.0.9]")

    def test_create_only_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"bundle"
            files=render("tyr_x","9.2.1","8")
            write_bundle(target,files)
            self.assertEqual((target/".github/workflows/release.yml").read_text(),files[".github/workflows/release.yml"])
            with self.assertRaises(ValueError):
                write_bundle(target,files)
