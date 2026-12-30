"""Build evidence contract tests. No registry, production data or Docker daemon required."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_evidence as evidence


class EvidenceTest(unittest.TestCase):
    def test_coverage(self):
        images = evidence.plan()
        self.assertEqual({name for name, spec in images.items() if spec is None}, {"app", "agent", "holmes"})
        self.assertEqual(sum(isinstance(spec, str) for spec in images.values()), 6)
        for spec in images.values():
            if isinstance(spec, tuple):
                path, _, target = spec
                if target:
                    self.assertIn(" AS " + target + "\n", path.read_text())
        self.assertEqual(sum(len(chain) - 1 for chain in evidence.CHAINS), 17)
        self.assertEqual(len(evidence.COPIES), 6)

    def test_acceptance_and_production_use_the_scanned_database(self):
        ref = evidence.plan()["base-postgres"]
        services = {name: "ref" for name in evidence.SERVICES}
        databases = {"postgres": {"image": ref}, "restore-postgres": {"image": ref}}
        receipt = {**services, "postgres": ref, "restore-postgres": ref}
        self.assertEqual(evidence.acceptance_images(receipt, databases), services)
        for name in databases:
            with self.assertRaisesRegex(ValueError, "PostgreSQL"):
                evidence.acceptance_images({**receipt, name: "wrong"}, databases)
            with self.assertRaisesRegex(ValueError, "PostgreSQL"):
                evidence.acceptance_images(receipt, {**databases, name: {"image": "wrong"}})

    def test_promotion_uses_only_acceptance_recipes_and_all_their_inputs(self):
        images = evidence.plan(helpers=True)
        expected = {"base-maven", "base-jre", "example-build-base", "example-build", "example-runtime-base",
                    "example", "base-restic", "base-postgres", "backup-tools", "backup"}
        self.assertEqual(set(images), expected)
        self.assertTrue(all(images.values()))
        chains, copies = evidence.relationships(True)
        self.assertEqual({(a, b) for a, _, b, _ in copies},
                         {("example-build", "example"), ("base-restic", "backup")})
        layers = {name: {"identity": {"diffIds": ["base"]}} for name in images}
        evidence.verify_layers(layers, chains)
        for name in ("backup-tools", "example-build", "example-runtime-base"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                evidence.verify_layers({**layers, name: {"identity": {"diffIds": ["other"]}}}, chains)

    def test_reject_sibling_stage(self):
        images = {key: {"identity": {"diffIds": ["a"]}} for key in evidence.plan()}
        images["agent-python"]["identity"]["diffIds"].append("b")
        with self.assertRaisesRegex(ValueError, "agent-python"):
            evidence.verify_layers(images)

    def test_inventory_preserves_counts_and_rejects_other_layers(self):
        identity = {"configDigest": "id", "diffIds": ["one"], "architecture": "amd64", "os": "linux"}
        report = {"Trivy": {"Version": evidence.SCANNER_VERSION}, "ArtifactType": "container_image",
                  "Metadata": {"ImageID": "id", "DiffIDs": ["one"]},
                  "Results": [{"Class": "os-pkgs", "Type": "alpine", "Packages": [{"Name": "zlib", "Version": "1"}],
                               "Vulnerabilities": [{}, {}]}, {"Secrets": [{}]}]}
        with self.assertRaises(ValueError):
            evidence.inventory("app", report, identity)
        self.assertEqual(evidence.inventory("base-jre", report, identity),
                         {"Packages": 1, "Vulnerabilities": 2, "Licenses": 0, "Secrets": 1})
        report["Metadata"]["DiffIDs"] = ["different"]
        with self.assertRaises(ValueError):
            evidence.inventory("base-jre", report, identity)

    def test_record_both_plugin_and_project_inputs(self):
        jar = "org/plugin/a.jar"
        pom = "org/lib/b.pom"
        with patch.object(evidence, "docker", return_value=f"{'a'*64}  ./{jar}\n{'b'*64}  ./{pom}"):
            self.assertEqual(evidence.maven_inputs("stage"), {jar: "a"*64, pom: "b"*64})
        with patch.object(evidence, "docker", return_value=f"{'a'*64}  ./{jar}"):
            with self.assertRaisesRegex(ValueError, "Missing Maven"):
                evidence.maven_inputs("stage")

    def test_copy_content(self):
        def digest(name, data):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w") as tar:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            stream.seek(0)
            return evidence.tree_digest(stream)
        self.assertEqual(digest("source.jar", b"jar"), digest("renamed.jar", b"jar"))
        self.assertNotEqual(digest("a/file", b"one"), digest("a/file", b"two"))
        self.assertNotEqual(digest("a/file", b"one"), digest("a/other", b"one"))

    @patch.dict(os.environ, {"GITHUB_RUN_ID": "33", "GITHUB_RUN_ATTEMPT": "1"})
    def test_seal_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "build-reports"
            reports.mkdir()
            key, cert = root / "key", root / "cert"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-keyout", key, "-out", cert, "-subj", "/CN=test"], stderr=subprocess.PIPE, check=True)
            os.environ["EVIDENCE_CERTIFICATE"] = base64.b64encode(cert.read_bytes()).decode()
            for name in evidence.COMPONENTS:
                (root / (name + "-scan.json")).write_text("{}")
                (root / (name + "-scan.exit")).write_text("0")
            metadata = {n: {"reportSha256": evidence.digest(root / (n + "-scan.json"))} for n in evidence.COMPONENTS}
            (root / "candidate-metadata.json").write_text(json.dumps({"reports": metadata}))
            (reports / "progress.json").write_text("{}")
            for name in (*evidence.plan(), *evidence.SERVICES):
                for suffix in (".json", ".cdx.json"):
                    (reports / (name + suffix)).write_text("{}")
            (reports / "unexpected").write_text("private")
            evidence.seal(root, "commit")
            with self.assertRaises(ValueError):
                evidence.verify(root, "commit", "33")
            (reports / "run.json").write_text("{}")
            evidence.seal(root, "commit", helpers=True)
            with patch.dict(os.environ, {"CANDIDATE_ATTEMPT": "3"}):
                evidence.verify(root, "commit", "33", helpers=True)
            helper_files = json.loads((root / "build-index.json").read_bytes())["sha256"]
            self.assertEqual(set(helper_files), {"run.json", "progress.json"} |
                             {name + suffix for name in (*evidence.plan(True), *evidence.SERVICES)
                              for suffix in (".json", ".cdx.json")})
            with self.assertRaises(ValueError):
                evidence.verify(root, "commit", "33")
            (reports / "backup.cdx.json").rename(reports / "absent")
            evidence.seal(root, "commit", helpers=True)
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                evidence.verify(root, "commit", "33", helpers=True)
            (reports / "absent").rename(reports / "backup.cdx.json")
            evidence.seal(root, "commit")
            evidence.verify(root, "commit", "33")
            with patch.dict(os.environ, {"GITHUB_RUN_ID": "41", "GITHUB_RUN_ATTEMPT": "2",
                                         "CANDIDATE_ATTEMPT": "1"}):
                evidence.verify(root, "commit", "33")
                os.environ["CANDIDATE_ATTEMPT"] = "2"
                with self.assertRaises(ValueError):
                    evidence.verify(root, "commit", "33")
            path = root / "build-index.json"
            original = json.loads(path.read_bytes())
            for field in ("recipes", "pipWheel", "recipient"):
                path.write_text(json.dumps({**original, field: "wrong"}))
                with self.assertRaises(ValueError):
                    evidence.verify(root, "commit", "33")
            path.write_text(json.dumps(original))
            (root / "candidate-metadata.json").write_text(json.dumps({
                "reports": {**metadata, "app": {"reportSha256": "0" * 64}}}))
            with self.assertRaisesRegex(ValueError, "Release scan"):
                evidence.verify(root, "commit", "33")
            (root / "candidate-metadata.json").write_text(json.dumps({"reports": metadata}))
            sealed = root / "build-reports.cms"
            raw = subprocess.check_output(["openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
                                           "-in", sealed, "-inkey", key, "-recip", cert])
            with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
                index = json.loads((root / "build-index.json").read_bytes())
                self.assertEqual(set(tar.getnames()), set(index["sha256"]))
                self.assertNotIn("unexpected", tar.getnames())
                self.assertNotIn("key", tar.getnames())
            for rev, run in (("other", "33"), ("commit", "32")):
                with self.assertRaises(ValueError):
                    evidence.verify(root, rev, run)
            sealed.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                evidence.verify(root, "commit", "33")


if __name__ == "__main__":
    unittest.main()
