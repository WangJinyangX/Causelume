"""Fingerprint the checked-out inputs used by the diagnosis evaluation."""
from hashlib import sha256
from pathlib import Path


# Explicit repository paths distinguish source code, fixtures, model configuration,
# and the declared Holmes runtime/tool inputs. They do not prove a live instance's image.
EVALUATION_INPUTS = (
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
)


def source_fingerprints(root: Path) -> dict[str, str]:
    """Hash every declared source input; missing inputs must stop the evaluation."""
    return {name: sha256((root / name).read_bytes()).hexdigest() for name in EVALUATION_INPUTS}
