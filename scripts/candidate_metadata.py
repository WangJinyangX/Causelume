"""Bind a minimal disclosure receipt to successful candidate archive scans."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import tarfile

from image_identity import archive_identity
from project_version import project_version


COMPONENTS = ("app", "agent", "holmes")
PREFIX = "ghcr.io/wangjinyangx/causelume-"
SOURCE_URL = "https://github.com/WangJinyangX/Causelume"
LABEL_PREFIX = "org.opencontainers.image."
SCANNER_VERSION = "0.76.2"
FINDINGS = ("Vulnerabilities", "Secrets", "Misconfigurations", "Licenses", "CryptoFindings",
            "ExperimentalModifiedFindings", "CryptoAssets", "CustomResources")
RESULT_KEYS = {"Target", "Class", "Type", "Packages", *FINDINGS}
REPORT_KEYS = {"SchemaVersion", "Trivy", "ReportID", "CreatedAt", "ArtifactID", "ArtifactName",
               "ArtifactType", "Metadata", "Results"}
SCOPE = {"artifactType": "container_image", "scanners": ["vuln", "secret"],
         "severities": ["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]}


def expected_release_labels(version, image):
    revision = image.rpartition(":")[2]
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Candidate reference must use the full commit tag")
    return {LABEL_PREFIX + "source": SOURCE_URL, LABEL_PREFIX + "version": version,
            LABEL_PREFIX + "revision": revision}


def release_labels(labels, version, image):
    expected = expected_release_labels(version, image)
    if (not isinstance(labels, dict) or any(labels.get(key) != value for key, value in expected.items())):
        raise ValueError("Candidate OCI labels do not identify the requested source and version")
    return expected


def scan_inventory(raw, component, identity):
    if identity["os"] != "linux" or identity["architecture"] != "amd64" or not identity["diffIds"]:
        raise ValueError("Unexpected candidate platform or empty layer identity")
    report = json.loads(raw)
    if (not isinstance(report, dict) or set(report) - REPORT_KEYS or report.get("SchemaVersion") != 2
            or report.get("Trivy") != {"Version": SCANNER_VERSION}
            or report.get("ArtifactType") != "container_image"
            or report.get("ArtifactName") != f"/scan/{component}.tar"):
        raise ValueError("Unexpected candidate scan schema or target")
    metadata = report.get("Metadata")
    if (not isinstance(metadata, dict) or metadata.get("ImageID") != identity["configDigest"]
            or metadata.get("DiffIDs") != identity["diffIds"]):
        raise ValueError("Candidate scan does not identify the saved image content")
    results = report.get("Results")
    if not isinstance(results, list) or not results:
        raise ValueError("Candidate scan missing result inventory")
    counts = Counter()
    for result in results:
        if (not isinstance(result, dict) or set(result) - RESULT_KEYS
                or result.get("Class") not in ("os-pkgs", "lang-pkgs")
                or not isinstance(result.get("Type"), str) or not result["Type"]
                or not isinstance(result.get("Target"), str) or not result["Target"]
                or not isinstance(result.get("Packages"), list) or not result["Packages"]
                or any(not isinstance(package, dict) or not isinstance(package.get("Name"), str)
                       or not package["Name"] or not isinstance(package.get("Version"), str)
                       or not package["Version"] for package in result["Packages"])):
            raise ValueError("Unexpected candidate scan result inventory")
        counts[result["Class"]] += 1
    if not counts["os-pkgs"]:
        raise ValueError("Candidate scan missing OS package inventory")
    return results, counts


def scan_summary(raw, component, identity):
    results, counts = scan_inventory(raw, component, identity)
    for result in results:
        if any(key in result and result[key] != [] for key in FINDINGS):
            raise ValueError("Candidate scan contains findings or unexpected scanner payloads")
    return {"imageContent": identity, "reportSha256": hashlib.sha256(raw).hexdigest(), "reportBytes": len(raw),
            "resultCount": len(results), "classes": dict(counts), "findings": dict.fromkeys(FINDINGS, 0)}


def failure_diagnostics(directory, source, version, run_id):
    """Report aggregate counts only, never a promotion receipt or raw scan data."""
    summaries = {}
    for component in COMPONENTS:
        item = {"exit": "unknown", "reportStatus": "unverified"}
        summaries[component] = item
        try:
            status = (directory / (component + "-scan.exit")).read_text(encoding="ascii").strip()
            if not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})", status) or int(status) > 255:
                raise ValueError("Invalid scanner exit status")
            item["exit"] = "success" if status == "0" else "failure"
            image = PREFIX + component + ":" + source
            identity = archive_identity(directory / (component + ".tar"), image,
                                        expected_labels=expected_release_labels(version, image))
            results, _ = scan_inventory((directory / (component + "-scan.json")).read_bytes(), component, identity)
            counts = dict.fromkeys(("Vulnerabilities", "Secrets"), 0)
            for result in results:
                for key in FINDINGS:
                    if key not in result:
                        continue
                    values = result[key]
                    if (not isinstance(values, list) or any(not isinstance(value, dict) for value in values)
                            or (key not in counts and values)):
                        raise ValueError("Unexpected diagnostic scanner payload")
                    if key in counts:
                        counts[key] += len(values)
            item.update(reportStatus="identity-and-inventory-verified", findings=counts)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, tarfile.TarError):
            # Do not print parse exceptions, targets, package names or finding contents.
            # An unknown or malformed report has no trustworthy counts.
            continue
    return {**header(source, version, run_id), "diagnosticOnly": True, "promotable": False,
            "reports": summaries}


def header(source, version, run_id):
    if not re.fullmatch(r"[0-9a-f]{40}", source) or not re.fullmatch(r"[0-9]+", run_id):
        raise ValueError("Invalid candidate source or run identity")
    return {"schema": 1, "source": source, "version": version, "runId": run_id,
            "scannerVersion": SCANNER_VERSION, "scope": SCOPE}


def create_receipt(directory, source, version, run_id):
    summaries = {}
    for component in COMPONENTS:
        image = PREFIX + component + ":" + source
        identity = archive_identity(directory / (component + ".tar"), image,
                                    expected_labels=expected_release_labels(version, image))
        summaries[component] = scan_summary((directory / (component + "-scan.json")).read_bytes(), component, identity)
    return {**header(source, version, run_id), "reports": summaries}


def create_verification_receipt(directory, source, version, run_id):
    """Source CI only: two images, without claiming formal release labels or promotion."""
    summaries = {}
    for component in ("app", "agent"):
        identity = archive_identity(directory / (component + ".tar"), f"causelume-{component}:latest")
        summaries[component] = scan_summary((directory / (component + ".json")).read_bytes(), component, identity)
    return {**header(source, version, run_id), "verificationOnly": True, "reports": summaries}


def verify_receipt(receipt, manifest, identities, source, version, run_id):
    expected_header = header(source, version, run_id)
    if (not isinstance(receipt, dict) or set(receipt) != {*expected_header, "reports"}
            or type(receipt["schema"]) is not int
            or any(receipt.get(key) != value for key, value in expected_header.items())
            or not isinstance(receipt["reports"], dict) or set(receipt["reports"]) != set(COMPONENTS)
            or manifest.get("version") != version or manifest.get("imageContent") != identities
            or not isinstance(manifest.get("imageLabels"), dict) or set(manifest["imageLabels"]) != set(COMPONENTS)):
        raise ValueError("Candidate metadata identity or schema mismatch")
    for component in COMPONENTS:
        item = receipt["reports"][component]
        labels = manifest["imageLabels"][component]
        if labels != release_labels(labels, version, PREFIX + component + ":" + source):
            raise ValueError("Unexpected candidate source-manifest labels")
        if (not isinstance(item, dict) or set(item) != {"imageContent", "reportSha256", "reportBytes",
                                                         "resultCount", "classes", "findings"}
                or item["imageContent"] != identities[component]
                or not isinstance(item["reportSha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["reportSha256"])
                or type(item["reportBytes"]) is not int or item["reportBytes"] <= 0
                or type(item["resultCount"]) is not int or item["resultCount"] <= 0
                or not isinstance(item["classes"], dict) or not set(item["classes"]) <= {"os-pkgs", "lang-pkgs"}
                or "os-pkgs" not in item["classes"]
                or any(type(value) is not int or value <= 0 for value in item["classes"].values())
                or sum(item["classes"].values()) != item["resultCount"]
                or item["findings"] != dict.fromkeys(FINDINGS, 0)
                or any(type(value) is not int for value in item["findings"].values())):
            raise ValueError("Candidate scan receipt is incomplete or contains findings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("create", "verify", "verify-source-scan", "diagnose-failed-scan"))
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    version = project_version()
    if args.mode == "diagnose-failed-scan":
        print(json.dumps(failure_diagnostics(args.directory, args.source, version, args.run_id), sort_keys=True))
        return
    path = args.directory / "candidate-metadata.json"
    if args.mode in ("create", "verify-source-scan"):
        if args.mode == "create":
            receipt = create_receipt(args.directory, args.source, version, args.run_id)
        else:
            path = args.directory / "verify-scan-metadata.json"
            receipt = create_verification_receipt(args.directory, args.source, version, args.run_id)
        with path.open("x", encoding="utf-8") as target:
            json.dump(receipt, target, indent=2)
            target.write("\n")
    else:
        identities = {}
        for component in COMPONENTS:
            image = PREFIX + component + ":" + args.source
            identities[component] = archive_identity(args.directory / (component + ".tar"), image,
                                                     expected_labels=expected_release_labels(version, image))
        verify_receipt(json.loads(path.read_text(encoding="utf-8")),
                       json.loads((args.directory / "source-manifest.json").read_text(encoding="utf-8")),
                       identities, args.source, version, args.run_id)
    print("Verified candidate archive scan metadata (not legal, business or release acceptance)")


if __name__ == "__main__":
    main()
