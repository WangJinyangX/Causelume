import copy
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from collect_image_sources import package_sources

from candidate_metadata import (COMPONENTS, FINDINGS, LABEL_PREFIX, PREFIX, SOURCE_URL, create_receipt,
                                create_verification_receipt, failure_diagnostics, release_labels, scan_summary, verify_receipt)


SOURCE = "1" * 40
VERSION = "2.3.4"
RUN = "123"
LAYERS = ["sha256:" + "2" * 64, "sha256:" + "3" * 64]


def archive(path, component, revision=SOURCE, *, source_ci=False):
    labels = {LABEL_PREFIX + "source": SOURCE_URL, LABEL_PREFIX + "version": VERSION,
              LABEL_PREFIX + "revision": revision, "private-extra": "synthetic-private-value"}
    config = json.dumps({"rootfs": {"type": "layers", "diff_ids": LAYERS}, "os": "linux",
                         "architecture": "amd64", "config": {"Labels": labels}}).encode()
    identity = {"configDigest": "sha256:" + hashlib.sha256(config).hexdigest(), "diffIds": LAYERS,
                "os": "linux", "architecture": "amd64"}
    tag = f"causelume-{component}:latest" if source_ci else PREFIX + component + ":" + SOURCE
    manifest = [{"Config": "config.json", "RepoTags": [tag], "Layers": []}]
    with tarfile.open(path, "w") as target:
        for name, value in (("config.json", config), ("manifest.json", json.dumps(manifest).encode())):
            member = tarfile.TarInfo(name)
            member.size = len(value)
            target.addfile(member, io.BytesIO(value))
    return identity


def report(component, identity):
    return {"SchemaVersion": 2, "Trivy": {"Version": "0.76.2"}, "ArtifactType": "container_image",
            "ArtifactName": f"/scan/{component}.tar", "Metadata": {"ImageID": identity["configDigest"],
            "DiffIDs": identity["diffIds"], "ImageConfig": {"Env": ["synthetic-private-value"]}},
            "Results": [{"Target": "synthetic-private-target", "Class": "os-pkgs", "Type": "alpine",
                         "Packages": [{"Name": "synthetic-private-package", "Version": "1"}]}]}


class CandidateMetadataTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.identities = {name: archive(self.root / (name + ".tar"), name) for name in COMPONENTS}
        self.labels = {LABEL_PREFIX + "source": SOURCE_URL, LABEL_PREFIX + "version": VERSION,
                       LABEL_PREFIX + "revision": SOURCE}
        self.manifest = {"version": VERSION, "imageContent": self.identities,
                         "imageLabels": {name: self.labels.copy() for name in COMPONENTS}}
        for component, identity in self.identities.items():
            (self.root / (component + "-scan.json")).write_text(json.dumps(report(component, identity)), encoding="utf-8")

    def test_exact_receipt_binds_all_archives_and_omits_raw_metadata(self):
        receipt = create_receipt(self.root, SOURCE, VERSION, RUN)
        verify_receipt(receipt, self.manifest, self.identities, SOURCE, VERSION, RUN)
        for component in COMPONENTS:
            raw = (self.root / (component + "-scan.json")).read_bytes()
            self.assertEqual(receipt["reports"][component]["reportSha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(receipt["reports"][component]["reportBytes"], len(raw))
        self.assertNotIn("synthetic-private", json.dumps(receipt))

    def test_source_ci_summary_is_only_two_verified_archives_not_promotable(self):
        for component in ("app", "agent"):
            identity = archive(self.root / (component + ".tar"), component, source_ci=True)
            (self.root / (component + ".json")).write_text(json.dumps(report(component, identity)), encoding="utf-8")
        receipt = create_verification_receipt(self.root, SOURCE, VERSION, RUN)
        self.assertTrue(receipt["verificationOnly"])
        self.assertEqual(set(receipt["reports"]), {"app", "agent"})
        self.assertNotIn("synthetic-private", json.dumps(receipt))
        with self.assertRaises(ValueError):
            verify_receipt(receipt, self.manifest, self.identities, SOURCE, VERSION, RUN)

    def test_saved_image_labels_must_match_requested_source(self):
        identity = archive(self.root / "app.tar", "app", revision="9" * 40)
        (self.root / "app-scan.json").write_text(json.dumps(report("app", identity)), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "expected OCI labels"):
            create_receipt(self.root, SOURCE, VERSION, RUN)

    def test_scan_rejects_changed_identity_missing_or_unknown_inventory(self):
        identity = self.identities["app"]
        base = report("app", identity)
        for changed in [{"ArtifactName": "/scan/other.tar"}, {"ArtifactType": "filesystem"},
                        {"Trivy": {"Version": "0.0.0"}}, {"Results": []}, {"Unexpected": "field"},
                        {"Metadata": {"ImageID": "sha256:" + "9" * 64, "DiffIDs": LAYERS}},
                        {"Metadata": {"ImageID": identity["configDigest"], "DiffIDs": list(reversed(LAYERS))}}]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                scan_summary(json.dumps({**base, **changed}).encode(), "app", identity)
        for changed in [{"Class": "unknown"}, {"Class": "lang-pkgs"}, {"Packages": []}, {"Packages": [None]},
                        {"MisconfSummary": {}}, {"UnknownPayload": []}]:
            result = {**base["Results"][0], **changed}
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                scan_summary(json.dumps({**base, "Results": [result]}).encode(), "app", identity)

    def test_every_finding_payload_fails_closed(self):
        identity = self.identities["app"]
        base = report("app", identity)
        for field in FINDINGS:
            for value in (None, [{"fixture": True}]):
                result = {**base["Results"][0], field: value}
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    scan_summary(json.dumps({**base, "Results": [result]}).encode(), "app", identity)

    def test_failed_scan_diagnostics_report_counts_without_raw_values(self):
        for component in COMPONENTS:
            (self.root / (component + "-scan.exit")).write_text("0", encoding="ascii")
        (self.root / "holmes-scan.exit").write_text("1", encoding="ascii")
        findings = report("holmes", self.identities["holmes"])
        findings["Results"][0].update(Vulnerabilities=[{"fixture": "synthetic-private-finding"}],
                                      Secrets=[{"fixture": "synthetic-private-secret"}])
        (self.root / "holmes-scan.json").write_text(json.dumps(findings), encoding="utf-8")
        diagnostic = failure_diagnostics(self.root, SOURCE, VERSION, RUN)
        self.assertTrue(diagnostic["diagnosticOnly"])
        self.assertFalse(diagnostic["promotable"])
        self.assertEqual(diagnostic["reports"]["app"], {"exit": "success", "reportStatus": "identity-and-inventory-verified",
                                                       "findings": {"Vulnerabilities": 0, "Secrets": 0}})
        self.assertEqual(diagnostic["reports"]["holmes"], {"exit": "failure", "reportStatus": "identity-and-inventory-verified",
                                                          "findings": {"Vulnerabilities": 1, "Secrets": 1}})
        self.assertNotIn("synthetic-private", json.dumps(diagnostic))
        with self.assertRaises(ValueError):
            verify_receipt(diagnostic, self.manifest, self.identities, SOURCE, VERSION, RUN)
        with self.assertRaises(ValueError):
            create_receipt(self.root, SOURCE, VERSION, RUN)

    def test_failed_scan_diagnostics_reject_unknown_payload_and_identity(self):
        (self.root / "app-scan.exit").write_text("1", encoding="ascii")
        (self.root / "agent-scan.exit").write_text("synthetic-private-status", encoding="ascii")
        for mutate in (lambda x: x["Metadata"].update(ImageID="wrong"),
                       lambda x: x["Results"][0].update(Class="unknown"),
                       lambda x: x["Results"][0].update(Vulnerabilities=[None]),
                       lambda x: x["Results"][0].update(Secrets=None),
                       lambda x: x["Results"][0].update(Licenses=[{}]),
                       lambda x: x["Results"][0].update(Unknown=[{}])):
            with self.subTest(mutate=mutate):
                changed = report("app", self.identities["app"])
                mutate(changed)
                (self.root / "app-scan.json").write_text(json.dumps(changed), encoding="utf-8")
                diagnostic = failure_diagnostics(self.root, SOURCE, VERSION, RUN)
                self.assertEqual(diagnostic["reports"]["app"], {"exit": "failure", "reportStatus": "unverified"})
                for component in ("agent", "holmes"):
                    self.assertEqual(diagnostic["reports"][component], {"exit": "unknown", "reportStatus": "unverified"})
                self.assertNotIn("synthetic-private", json.dumps(diagnostic))

    def test_promotion_rejects_source_run_manifest_and_summary_drift(self):
        receipt = create_receipt(self.root, SOURCE, VERSION, RUN)
        for mutator in (lambda x: x.update(source="9" * 40), lambda x: x.update(runId="456"),
                        lambda x: x.update(version="0.0.0"), lambda x: x.update(schema=True),
                        lambda x: x["reports"].pop("app"),
                        lambda x: x["reports"]["app"]["findings"].update(Secrets=1),
                        lambda x: x["reports"]["app"]["findings"].update(Secrets=False),
                        lambda x: x["reports"]["app"].update(extra="unknown"),
                        lambda x: x["reports"]["app"].update(reportSha256="missing")):
            bad = copy.deepcopy(receipt)
            mutator(bad)
            with self.assertRaises(ValueError):
                verify_receipt(bad, self.manifest, self.identities, SOURCE, VERSION, RUN)
        bad_manifest = copy.deepcopy(self.manifest)
        bad_manifest["imageContent"]["agent"]["configDigest"] = "sha256:" + "9" * 64
        with self.assertRaises(ValueError):
            verify_receipt(receipt, bad_manifest, self.identities, SOURCE, VERSION, RUN)

    def test_only_exact_required_release_labels_are_exported(self):
        labels = {**self.labels, "private-extra": "synthetic-private-value"}
        self.assertEqual(release_labels(labels, VERSION, PREFIX + "app:" + SOURCE), self.labels)
        for field in self.labels:
            with self.subTest(field=field), self.assertRaises(ValueError):
                release_labels({**self.labels, field: "other"}, VERSION, PREFIX + "app:" + SOURCE)


class SourceWorkspaceTest(unittest.TestCase):
    def test_interrupted_collection_does_not_seed_the_next_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            output = base / "sources"
            output.mkdir()
            original = output / "existing"
            original.write_bytes(b"keep")
            args = SimpleNamespace(output=output)

            def interrupted(args, root):
                (root / "candidate.jar").write_bytes(b"partial")
                raise KeyboardInterrupt

            def successful(args, root):
                self.assertEqual(list(root.iterdir()), [])
                (root / "candidate.jar").write_bytes(b"temporary")
                (root / "manifest.json").write_bytes(b"{}")
                bundle = root / "sources.zip"
                bundle.write_bytes(b"bundle")
                return bundle, {}

            with patch("collect_image_sources.collect", interrupted), self.assertRaises(KeyboardInterrupt):
                package_sources(args)
            self.assertEqual(list(output.iterdir()), [original])
            with patch("collect_image_sources.collect", successful):
                package_sources(args)
            self.assertEqual(set(output.iterdir()), {original, output / "manifest.json"})
            self.assertEqual(original.read_bytes(), b"keep")
            self.assertEqual((base / "sources.zip").read_bytes(), b"bundle")


if __name__ == "__main__":
    unittest.main()
