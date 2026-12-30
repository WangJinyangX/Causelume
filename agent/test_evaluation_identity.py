from pathlib import Path
import hashlib
from tempfile import TemporaryDirectory
import unittest

from evaluation_identity import EVALUATION_INPUTS, source_fingerprints


class EvaluationIdentityTests(unittest.TestCase):
    def test_repository_inputs_include_demo_policy_and_model_tool_sources(self):
        root = Path(__file__).resolve().parents[1]
        actual = source_fingerprints(root)
        expected = {
            "agent/checkout_evidence.py",
            "agent/common.py",
            "agent/diagnosis-cases.json",
            "agent/Dockerfile",
            "agent/evaluate.py",
            "agent/evaluation_identity.py",
            "agent/holmes-models.yaml",
            "agent/holmes-observations.yaml",
            "agent/investigator.py",
            "agent/observability.py",
            "agent/skywalking.py",
            "agent/requirements.txt",
            "deploy/holmes/Dockerfile",
            "deploy/holmes/read_frozen.py",
            "deploy/holmes/requirements.lock",
        }
        self.assertEqual(set(expected), set(actual))
        for name in expected:
            self.assertEqual(actual[name], hashlib.sha256((root / name).read_bytes()).hexdigest())

    def test_changed_extracted_evidence_and_tool_inputs_change_manifest(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name in EVALUATION_INPUTS:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            original = source_fingerprints(root)
            for name in ("agent/checkout_evidence.py", "deploy/holmes/read_frozen.py", "agent/requirements.txt"):
                with self.subTest(name=name):
                    path = root / name
                    path.write_bytes(b"changed fixture")
                    revised = source_fingerprints(root)
                    self.assertEqual({name}, {key for key in original if original[key] != revised[key]})
                    path.write_bytes(b"fixture")

    def test_missing_declared_input_does_not_create_partial_manifest(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name in EVALUATION_INPUTS:
                if name == "agent/checkout_evidence.py":
                    continue
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            with self.assertRaises(FileNotFoundError):
                source_fingerprints(root)
