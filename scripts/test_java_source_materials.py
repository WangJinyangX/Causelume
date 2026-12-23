import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from urllib.error import HTTPError
import warnings
import zipfile

from java_source_materials import (CENTRAL, collect_java, coordinates, official_checksum, original_notices,
                                   verify_pom)
from java_reviewed_legal import ReviewedJavaLegal


def zipped(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, value in entries:
            archive.writestr(name, value)
    return buffer.getvalue()


def pom(group, artifact, version):
    return (f'<project xmlns="http://maven.apache.org/POM/4.0.0"><groupId>{group}</groupId>'
            f'<artifactId>{artifact}</artifactId><version>{version}</version></project>').encode()


class MavenFixture:
    def __init__(self, algorithm="sha256", with_legal=True):
        self.coordinate = ("example.demo", "sample", "1.2.3")
        self.binary = zipped([("META-INF/LICENSE", b"Original legal text\n")] if with_legal else [("Fixture.class", b"example")])
        self.source = zipped([("Example.java", b"public class Example {}")])
        self.url = CENTRAL + "example/demo/sample/1.2.3/sample-1.2.3"
        self.content = {self.url + ".jar": self.binary, self.url + ".pom": pom(*self.coordinate),
                        self.url + "-sources.jar": self.source}
        self.algorithm = algorithm
        self.calls = []
        self.retained = {}

    def fetch(self, url, relative, expected=None, algorithm="sha256", record=True, refresh=False):
        self.calls.append((url, relative, expected, algorithm, record, refresh))
        if url in self.content:
            return self.content[url]
        name, _, suffix = url.rpartition(".")
        if suffix == self.algorithm and name in self.content:
            return hashlib.new(suffix, self.content[name]).hexdigest().encode()
        raise HTTPError(url, 404, "fixture missing", {}, None)

    def retain(self, path, original, evidence):
        self.retained[path] = (original, evidence)

    def collect(self, entries=None, dependencies="example.demo:sample:jar:1.2.3:runtime", reviewed=None):
        if entries is None:
            entries = [("BOOT-INF/lib/sample-1.2.3.jar", self.binary)]
        with zipfile.ZipFile(io.BytesIO(zipped(entries))) as outer:
            return collect_java(outer, dependencies, self.fetch, self.retain, reviewed)


class JavaSourceMaterialsTest(unittest.TestCase):
    def test_complete_binary_source_pom_and_legal_identity(self):
        fixture = MavenFixture()
        row, = fixture.collect()
        self.assertEqual(row["binary"]["sha256"], hashlib.sha256(fixture.binary).hexdigest())
        self.assertEqual(row["source"]["sha256"], hashlib.sha256(fixture.source).hexdigest())
        self.assertEqual(row["pom"]["sha256"], hashlib.sha256(pom(*fixture.coordinate)).hexdigest())
        material, = row["legalMaterials"]
        self.assertEqual(fixture.retained[material["path"]][0], b"Original legal text\n")
        self.assertNotIn(fixture.url + ".jar", [call[0] for call in fixture.calls])
        self.assertTrue(all(call[-1] for call in fixture.calls if call[0].endswith(".sha256")))

    def test_sha1_fallback_compares_full_official_binary_without_distributing_it(self):
        fixture = MavenFixture(algorithm="sha1")
        row, = fixture.collect()
        self.assertEqual(row["binary"]["upstreamChecksumAlgorithm"], "sha1")
        binary_call, = [call for call in fixture.calls if call[0] == fixture.url + ".jar"]
        self.assertFalse(binary_call[4])
        self.assertTrue(binary_call[5])
        self.assertEqual(row["binary"]["sha256"], hashlib.sha256(fixture.binary).hexdigest())

    def test_sha512_preferred_when_sha256_absent(self):
        fixture = MavenFixture(algorithm="sha512")
        row, = fixture.collect()
        self.assertEqual(row["binary"]["upstreamChecksumAlgorithm"], "sha512")
        self.assertNotIn(fixture.url + ".jar", [call[0] for call in fixture.calls])

    def test_sha1_full_binary_mismatch_and_source_hash_mismatch_fail(self):
        fixture = MavenFixture(algorithm="sha1")
        fetch = fixture.fetch
        def mismatch(url, *args, **kwargs):
            return b"different binary" if url == fixture.url + ".jar" else fetch(url, *args, **kwargs)
        fixture.fetch = mismatch
        with self.assertRaisesRegex(ValueError, "bytes differ"):
            fixture.collect()
        fixture = MavenFixture()
        fetch = fixture.fetch
        def mismatch_source(url, *args, **kwargs):
            return b"different source" if url == fixture.url + "-sources.jar" else fetch(url, *args, **kwargs)
        fixture.fetch = mismatch_source
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            fixture.collect()

    def test_checksum_failure_does_not_fallback_on_server_error_or_malformed_response(self):
        for code in (429, 500):
            calls = []
            def failed(url, *_args, **_kwargs):
                calls.append(url)
                raise HTTPError(url, code, "fixture", {}, None)
            with self.subTest(code=code), self.assertRaises(HTTPError):
                official_checksum(failed, CENTRAL + "sample.jar", "sample.jar")
            self.assertEqual(len(calls), 1)
        with self.assertRaises(ValueError):
            official_checksum(lambda *_args, **_kwargs: b"unexpected", CENTRAL + "sample.jar", "sample.jar")

    def test_missing_mismatched_or_ambiguous_binary_identity_fails(self):
        fixture = MavenFixture()
        with self.assertRaises(ValueError):
            fixture.collect([("BOOT-INF/lib/sample-1.2.3.jar", b"different")])
        with self.assertRaises(ValueError):
            fixture.collect(dependencies="")
        with self.assertRaises(ValueError):
            coordinates("example.a:sample:jar:1.2.3:runtime\nexample.b:sample:jar:1.2.3:runtime")

    def test_boot_jarmode_exception_is_only_the_exact_named_artifact(self):
        fixture = MavenFixture()
        base = CENTRAL + "org/springframework/boot/spring-boot-jarmode-tools/1.2.3/spring-boot-jarmode-tools-1.2.3"
        fixture.content = {base + ".jar": fixture.binary, base + ".pom": pom("org.springframework.boot", "spring-boot-jarmode-tools", "1.2.3"),
                           base + "-sources.jar": fixture.source}
        row, = fixture.collect([("BOOT-INF/lib/spring-boot-jarmode-tools-1.2.3.jar", fixture.binary)], "")
        self.assertEqual(row["groupId"], "org.springframework.boot")

    def test_missing_original_legal_text_requires_review(self):
        fixture = MavenFixture(with_legal=False)
        with self.assertRaisesRegex(ValueError, "requires exact upstream review"):
            fixture.collect()

    def test_legal_text_selection_keeps_original_bytes_and_rejects_conflicts(self):
        raw = zipped([("META-INF/LICENSE", b"Terms\r\n"), ("META-INF/component-LICENSE.txt", "Terms — author\n".encode()),
                      ("META-INF/NOTICE.class", b"program"), ("META-INF/NOTICE.invalid", b"\x00binary")])
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertEqual(dict(original_notices(archive)), {"META-INF/LICENSE": b"Terms\r\n",
                             "META-INF/component-LICENSE.txt": "Terms — author\n".encode()})
        for entries in [[("META-INF/LICENSE", b"Terms"), ("meta-inf/NOTICE", b"Terms")],
                        [("META-INF/CON/LICENSE", b"Terms")],
                        [("META-INF/LICENSE", b"Terms"), ("META-INF/LICENSE", b"Terms")]]:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                raw = zipped(entries)
            with zipfile.ZipFile(io.BytesIO(raw)) as archive, self.assertRaises(ValueError):
                list(original_notices(archive))

    def test_original_text_in_explicit_legal_directories_has_no_name_requirement(self):
        original = {"META-INF/licenses/Apache-2.0.txt": b"Original Apache text\r\n",
                    "META-INF/licenses/third-party.txt": "Attribution — author\n".encode(),
                    "META-INF/NOTICE/third-party": b"Original notice",
                    "META-INF/license/Apache-2.0": b"Versioned legal text"}
        unrelated = {"META-INF/resources/third-party.txt": b"Unrelated text",
                     "META-INF/licenses/Fixture.class": b"Program",
                     "META-INF/licenses/payload.bin": b"Unrelated bytes",
                     "META-INF/notices/binary.txt": b"\x00binary"}
        with zipfile.ZipFile(io.BytesIO(zipped(list((original | unrelated).items())))) as archive:
            self.assertEqual(dict(original_notices(archive)), original)

    def test_pom_does_not_guess_identity(self):
        fields = {"groupId": "example.demo", "artifactId": "sample", "version": "1.2.3"}
        verify_pom(pom("example.demo", "sample", "1.2.3"), fields)
        verify_pom(b"<project><parent><groupId>example.demo</groupId><version>1.2.3</version></parent>"
                   b"<artifactId>sample</artifactId></project>", fields)
        with self.assertRaises(ValueError):
            verify_pom(pom("example.demo", "sample", "1.0.0"), fields)


class ReviewedJavaLegalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def catalog(self, fixture, *, shade=None, changed_identity=None):
        source, runtime = self.root / "source", self.root / "runtime"
        source.mkdir()
        raw = b"Official example original text\r\n"
        (source / "LICENSE").write_bytes(raw)
        g, a, v = fixture.coordinate
        values = {"binary": hashlib.sha256(fixture.binary).hexdigest(),
                  "pom": hashlib.sha256(pom(g, a, v)).hexdigest(),
                  "source": hashlib.sha256(fixture.source).hexdigest()}
        if changed_identity:
            values[changed_identity] = "0" * 64
        row = {"sha256": values, "documents": ["LICENSE"], "releaseCommit": "1" * 40,
               "declaredLicense": "MIT", "sourceIdentity": {"exactGitBlobMatches": 1}}
        if shade is not None:
            row["shaded"] = shade
        catalog = {"schemaVersion": 1, "documents": {"LICENSE": {"bytes": len(raw),
                   "sha256": hashlib.sha256(raw).hexdigest(), "url": "https://raw.githubusercontent.com/example/repo/" + "1" * 40 + "/LICENSE",
                   "commit": "1" * 40, "originalPath": "LICENSE", "sourceKind": "upstream-release-original"}},
                   "artifacts": {":".join(fixture.coordinate): row}}
        if shade is not None:
            shaded_raw = b"Official example BSD original\n"
            (source / "Protobuf").mkdir()
            (source / "Protobuf/LICENSE").write_bytes(shaded_raw)
            row["documents"].append("Protobuf/LICENSE")
            catalog["documents"]["Protobuf/LICENSE"] = {
                "bytes": len(shaded_raw), "sha256": hashlib.sha256(shaded_raw).hexdigest(),
                "url": "https://raw.githubusercontent.com/protocolbuffers/protobuf/" + "2" * 40 + "/LICENSE",
                "commit": "2" * 40, "originalPath": "LICENSE", "sourceKind": "upstream-release-original"}
        (source / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        shutil.copytree(source, runtime)
        return source, runtime

    def test_exact_missing_legal_supplement_and_runtime_bytes(self):
        fixture = MavenFixture(with_legal=False)
        source, runtime = self.catalog(fixture)
        reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
        row, = fixture.collect(reviewed=reviewed)
        reviewed.finish()
        self.assertEqual(row["legalMaterials"][0]["kind"], "reviewed-original-java-legal-text")
        self.assertEqual(fixture.retained["java/reviewed-original/LICENSE"][0], b"Official example original text\r\n")
        self.assertEqual(fixture.retained["java/reviewed-original/catalog.json"][0], (runtime / "catalog.json").read_bytes())

    def test_any_reviewed_identity_change_rejected(self):
        for kind in ("binary", "pom", "source"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                fixture = MavenFixture(with_legal=False)
                source, runtime = self.catalog(fixture, changed_identity=kind)
                reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
                with self.assertRaisesRegex(ValueError, "exact identity review"):
                    fixture.collect(reviewed=reviewed)

    def test_missing_or_changed_copy_and_unknown_files_rejected(self):
        for mutation in (lambda s, r: (r / "LICENSE").unlink(),
                         lambda s, r: (r / "LICENSE").write_bytes(b"Changed runtime"),
                         lambda s, r: (s / "LICENSE").write_bytes(b"Changed source"),
                         lambda s, r: (r / "catalog.json").write_bytes(b"{}"),
                         lambda s, r: (r / "extra.txt").write_bytes(b"Unexpected")):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                fixture = MavenFixture(with_legal=False)
                source, runtime = self.catalog(fixture)
                mutation(source, runtime)
                with self.assertRaises(ValueError):
                    ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)

    def test_unused_review_requires_new_review(self):
        fixture = MavenFixture(with_legal=False)
        source, runtime = self.catalog(fixture)
        reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            reviewed.finish()

    def shaded_fixture(self, *, mismatch=False):
        fixture = MavenFixture(with_legal=False)
        fixture.coordinate = ("io.prometheus", "prometheus-metrics-exposition-formats", "1.2.3")
        g, a, v = fixture.coordinate
        fixture.url = CENTRAL + f"{g.replace('.', '/')}/{a}/{v}/{a}-{v}"
        source_prefix, original_prefix = "io/prometheus/metrics/shaded/proto/", "com/example/proto/"
        source_value = b"package io.prometheus.metrics.shaded.proto; class Example {}"
        if mismatch:
            source_value += b"// unreviewed change"
        fixture.source = zipped([(source_prefix + "Example.java", source_value)])
        fixture.content = {fixture.url + ".jar": fixture.binary, fixture.url + ".pom": pom(g, a, v),
                           fixture.url + "-sources.jar": fixture.source}
        original = zipped([(original_prefix + "Example.java", b"package com.example.proto; class Example {}")])
        og, oa, ov = ("example.proto", "original", "3.4.5")
        url = CENTRAL + "example/proto/original/3.4.5/original-3.4.5"
        parent = pom("example.proto", "parent", "3.4.5")
        fixture.content.update({url + "-sources.jar": original, url + ".pom": pom(og, oa, ov),
                                CENTRAL + "example/proto/parent/3.4.5/parent-3.4.5.pom": parent})
        shade = {"coordinate": ":".join((og, oa, ov)), "sourceSha256": hashlib.sha256(original).hexdigest(),
                 "pomSha256": hashlib.sha256(pom(og, oa, ov)).hexdigest(), "releaseCommit": "2" * 40,
                 "relocatedPrefix": source_prefix, "originalPrefix": original_prefix, "javaMembers": 1,
                 "parentPoms": {"example.proto:parent:3.4.5": hashlib.sha256(parent).hexdigest()},
                 "declaredLicense": "BSD-3-Clause",
                 "legalDocument": {"path": "Protobuf/LICENSE", "sha256": hashlib.sha256(b"Official example BSD original\n").hexdigest()}}
        return fixture, shade

    def collect_shaded(self, fixture, reviewed):
        g, a, v = fixture.coordinate
        return fixture.collect([(f"BOOT-INF/lib/{a}-{v}.jar", fixture.binary)], f"{g}:{a}:jar:{v}:runtime", reviewed)

    def test_shaded_original_source_and_parent_pom_binding(self):
        fixture, shade = self.shaded_fixture()
        source, runtime = self.catalog(fixture, shade=shade)
        reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
        row, = self.collect_shaded(fixture, reviewed)
        reviewed.finish()
        self.assertEqual(row["shadedDependency"]["relocation"]["matchedJavaMembers"], 1)
        self.assertEqual(row["shadedDependency"]["declaredLicense"], "BSD-3-Clause")
        self.assertEqual(row["shadedDependency"]["legalMaterials"][0]["path"], "java/reviewed-original/Protobuf/LICENSE")
        self.assertEqual(row["shadedDependency"]["legalMaterials"][0]["sha256"], shade["legalDocument"]["sha256"])
        self.assertEqual([item["path"] for item in row["legalMaterials"]], ["java/reviewed-original/LICENSE"])
        self.assertIn("java/reviewed-original/Protobuf/LICENSE", fixture.retained)
        self.assertIn("example.proto:parent:3.4.5", row["shadedDependency"]["parentPoms"])
        self.assertTrue(any(c[0].endswith("original-3.4.5-sources.jar") for c in fixture.calls))

    def test_shaded_license_identity_and_scope_fail_closed(self):
        for mutation in (lambda row, docs: row["shaded"].pop("declaredLicense"),
                         lambda row, docs: row["shaded"].update(declaredLicense="Apache-2.0"),
                         lambda row, docs: row["shaded"].pop("legalDocument"),
                         lambda row, docs: row["shaded"]["legalDocument"].update(path="LICENSE"),
                         lambda row, docs: row["shaded"]["legalDocument"].update(sha256="0" * 64),
                         lambda row, docs: row["documents"].remove("Protobuf/LICENSE"),
                         lambda row, docs: row["shaded"].update(releaseCommit="3" * 40),
                         lambda row, docs: docs["Protobuf/LICENSE"].update(originalPath="NOTICE")):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                fixture, shade = self.shaded_fixture()
                source, runtime = self.catalog(fixture, shade=shade)
                catalog = json.loads((source / "catalog.json").read_bytes())
                mutation(catalog["artifacts"][":".join(fixture.coordinate)], catalog["documents"])
                for root in (source, runtime):
                    (root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "shaded dependency"):
                    ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)

    def test_unreviewed_or_changed_shading_rejected(self):
        fixture, shade = self.shaded_fixture(mismatch=True)
        source, runtime = self.catalog(fixture, shade=shade)
        reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
        with self.assertRaisesRegex(ValueError, "relocated Java source differs"):
            self.collect_shaded(fixture, reviewed)
        with self.assertRaisesRegex(ValueError, "requires exact reviewed"):
            self.collect_shaded(fixture, None)

    def test_shaded_identity_and_scope_changes_rejected(self):
        for mutation in (lambda shade: shade.update(sourceSha256="0" * 64),
                         lambda shade: shade.update(pomSha256="0" * 64),
                         lambda shade: shade.update(javaMembers=2),
                         lambda shade: shade["parentPoms"].update({"example.proto:parent:3.4.5": "0" * 64})):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                fixture, shade = self.shaded_fixture()
                mutation(shade)
                source, runtime = self.catalog(fixture, shade=shade)
                reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
                with self.assertRaises(ValueError):
                    self.collect_shaded(fixture, reviewed)

    def test_known_family_version_change_requires_review_even_with_legal_text(self):
        fixture = MavenFixture()
        source, runtime = self.catalog(fixture)
        reviewed = ReviewedJavaLegal(source, runtime, fixture.fetch, fixture.retain)
        row = {"groupId": "example.demo", "artifactId": "sample", "version": "1.2.4", "legalMaterials": [{"fixture": True}]}
        with self.assertRaisesRegex(ValueError, "exact identity review"):
            reviewed.apply(row, fixture.source)

    def test_actual_catalog_original_files_and_build_context_contract(self):
        fixture = MavenFixture()
        root = Path(__file__).resolve().parents[1]
        source = root / "deploy/licenses/java-original"
        reviewed = ReviewedJavaLegal(source, source, fixture.fetch, fixture.retain)
        self.assertEqual(len(reviewed.artifacts), 15)
        self.assertEqual(len(reviewed.documents), 16)
        self.assertIn("COPY deploy/licenses/java-original/ /usr/share/causelume/licenses/java-original/", (root / "backend/Dockerfile").read_text())
        self.assertIn("!deploy/licenses/java-original/**", (root / ".dockerignore").read_text())
        self.assertIn("deploy/licenses/java-original/** -text", (root / ".gitattributes").read_text())


if __name__ == "__main__":
    unittest.main()
