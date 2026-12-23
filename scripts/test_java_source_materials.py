import hashlib
import io
import unittest
from urllib.error import HTTPError
import warnings
import zipfile

from java_source_materials import (CENTRAL, collect_java, coordinates, official_checksum, original_notices,
                                   verify_pom)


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

    def collect(self, entries=None, dependencies="example.demo:sample:jar:1.2.3:runtime"):
        if entries is None:
            entries = [("BOOT-INF/lib/sample-1.2.3.jar", self.binary)]
        with zipfile.ZipFile(io.BytesIO(zipped(entries))) as outer:
            return collect_java(outer, dependencies, self.fetch, self.retain)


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


if __name__ == "__main__":
    unittest.main()
