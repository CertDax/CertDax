"""Extra CA for agents and the installer's download trust bundle.

    cd backend && python -m unittest tests.test_agent_trust
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID  # noqa: E402
from unittest import mock  # noqa: E402

from app.api.agents import INSTALL_SCRIPT_TEMPLATE  # noqa: E402
from app.services import agent_trust  # noqa: E402


def make_ca(cn, with_key=False):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    if with_key:
        return cert, key
    return pem, key_pem


def make_leaf(ca_cert, ca_key, host="certdax.sqdr.home"):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    return (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
            .issuer_name(ca_cert.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=90))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))


def make_root(cn):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                         crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    return cert, key


INTERNAL, _ = make_ca("CertDax internal CA")
LAB, LAB_KEY = make_ca("lab lab CA")
OTHER, _ = make_ca("other CA")


def render(chain):
    indented = "\n".join("    " + line for line in chain.splitlines())
    return INSTALL_SCRIPT_TEMPLATE.format(
        agent_name="nas", api_url="https://agents:11443", install_token="tok", agent_id=4,
        common_name="4.agents.certdax.internal", vault_addr="https://certdax/openbao",
        role_id="role", wrap_token="wrap", ca_chain_indented=indented, ca_chain_raw=chain,
        bootstrap_url="https://certdax")


class NormalizeTests(unittest.TestCase):
    def test_empty_is_none(self):
        self.assertIsNone(agent_trust.normalize_extra_ca_pem(None))
        self.assertIsNone(agent_trust.normalize_extra_ca_pem("  \r\n "))

    def test_crlf_and_whitespace_are_normalised(self):
        out = agent_trust.normalize_extra_ca_pem("\r\n" + LAB.replace("\n", "\r\n") + "\r\n\r\n")
        self.assertNotIn("\r", out)
        self.assertEqual(out, LAB.strip() + "\n")

    def test_several_certificates_are_kept(self):
        out = agent_trust.normalize_extra_ca_pem(LAB + OTHER)
        self.assertEqual(agent_trust.count_certificates(out), 2)

    def test_private_key_is_refused(self):
        with self.assertRaisesRegex(ValueError, "private key"):
            agent_trust.normalize_extra_ca_pem(LAB + LAB_KEY)

    def test_garbage_is_refused(self):
        with self.assertRaisesRegex(ValueError, "PEM"):
            agent_trust.normalize_extra_ca_pem("not a certificate")


class WithExtraTrustTests(unittest.TestCase):
    def test_no_extra_keeps_chain(self):
        self.assertEqual(agent_trust.with_extra_trust(INTERNAL, ""), INTERNAL)
        self.assertEqual(agent_trust.with_extra_trust(INTERNAL, None), INTERNAL)

    def test_extra_is_appended_after_chain(self):
        out = agent_trust.with_extra_trust(INTERNAL, LAB)
        self.assertEqual(agent_trust.count_certificates(out), 2)
        self.assertLess(out.index(INTERNAL.strip()), out.index(LAB.strip()))

    def test_duplicate_is_not_added_twice(self):
        out = agent_trust.with_extra_trust(INTERNAL + LAB, LAB + LAB)
        self.assertEqual(agent_trust.count_certificates(out), 2)

    def test_invalid_extra_is_ignored(self):
        with self.assertLogs("app.services.agent_trust", level="WARNING"):
            self.assertEqual(agent_trust.with_extra_trust(INTERNAL, "junk"), INTERNAL)


class InstallScriptTrustTests(unittest.TestCase):
    def test_download_bundle_starts_from_system_store(self):
        script = render(INTERNAL)
        loop = script.index("/etc/ssl/certs/ca-certificates.crt")
        append = script.index('cat >> "${CA_CERT_FILE}" <<CAPEM')
        download = script.index('--cacert "${CA_CERT_FILE}"')
        self.assertLess(loop, append)
        self.assertLess(append, download)
        self.assertNotIn('cat > "${CA_CERT_FILE}" <<CAPEM', script)

    @unittest.skipUnless(shutil.which("sh"), "needs a POSIX sh")
    def test_bundle_contains_system_and_chain(self):
        chain = agent_trust.with_extra_trust(INTERNAL, LAB)
        script = render(chain)
        subprocess.run(["sh", "-n"], input=script.encode(), check=True)
        start = script.index('CA_CERT_FILE="$(mktemp')
        end = script.index("# Download binary")
        with tempfile.TemporaryDirectory() as d:
            system = os.path.join(d, "system.pem").replace("\\", "/")
            with open(system, "w", newline="\n") as f:
                f.write(OTHER)
            part = script[start:end].replace("/etc/ssl/certs/ca-certificates.crt", system)
            part = part.replace("/tmp/certdax-ca.XXXXXX", d.replace("\\", "/") + "/ca.XXXXXX")
            out = subprocess.run(["sh", "-c", part + 'cat "${CA_CERT_FILE}"\n'],
                                 capture_output=True, check=True).stdout.decode()
        certs = x509.load_pem_x509_certificates(out.encode())
        names = [c.subject.rfc4514_string() for c in certs]
        self.assertEqual(names, ["CN=other CA", "CN=CertDax internal CA", "CN=lab lab CA"])


PUBLIC_ROOT, PUBLIC_KEY = make_root("Public Root")
LAB_ROOT, LAB_ROOT_KEY = make_root("lab lab CA")


class DetectionTests(unittest.TestCase):
    def _detect(self, chain, known=(), roots=None, url="https://certdax.sqdr.home"):
        return agent_trust.detect(url, _fetch=lambda h, p: list(chain), _known=list(known),
                                  _roots=[PUBLIC_ROOT] if roots is None else roots)

    def test_public_certificate_needs_nothing(self):
        r = self._detect([make_leaf(PUBLIC_ROOT, PUBLIC_KEY)])
        self.assertEqual(r["status"], agent_trust.STATUS_PUBLIC)
        self.assertEqual(r["ca_pem"], "")

    def test_private_ca_found_in_certdax(self):
        r = self._detect([make_leaf(LAB_ROOT, LAB_ROOT_KEY)],
                         known=[("other", make_root("other")[0]), ("lab lab CA", LAB_ROOT)])
        self.assertEqual(r["status"], agent_trust.STATUS_PRIVATE)
        self.assertEqual(r["source"], "certdax")
        self.assertEqual(r["ca_name"], "lab lab CA")
        self.assertEqual(x509.load_pem_x509_certificate(r["ca_pem"].encode()), LAB_ROOT)

    def test_private_root_sent_along_by_server(self):
        r = self._detect([make_leaf(LAB_ROOT, LAB_ROOT_KEY), LAB_ROOT])
        self.assertEqual(r["status"], agent_trust.STATUS_PRIVATE)
        self.assertEqual(r["source"], "chain")

    def test_same_name_other_key_is_not_matched(self):
        impostor, _ = make_root("lab lab CA")
        r = self._detect([make_leaf(LAB_ROOT, LAB_ROOT_KEY)], known=[("lab lab CA", impostor)])
        self.assertEqual(r["status"], agent_trust.STATUS_UNKNOWN)
        self.assertEqual(r["ca_pem"], "")

    def test_public_ca_but_wrong_name_is_not_public(self):
        r = self._detect([make_leaf(PUBLIC_ROOT, PUBLIC_KEY, host="other.example")])
        self.assertNotEqual(r["status"], agent_trust.STATUS_PUBLIC)

    def test_unreachable(self):
        def boom(h, p):
            raise OSError("connection refused")
        r = agent_trust.detect("https://certdax.sqdr.home", _fetch=boom, _known=[], _roots=[])
        self.assertEqual(r["status"], agent_trust.STATUS_UNREACHABLE)
        self.assertIn("connection refused", r["detail"])

    def test_plain_http_and_empty_are_not_checked(self):
        for url in ("", "http://certdax:8080"):
            r = agent_trust.detect(url, _fetch=lambda h, p: self.fail("must not connect"))
            self.assertEqual(r["status"], agent_trust.STATUS_NOT_HTTPS)

    def test_extra_trust_combines_manual_and_detected(self):
        other, _ = make_ca("manual CA")
        with mock.patch.object(agent_trust, "extra_ca_pem", return_value=other), \
             mock.patch.object(agent_trust, "detected_ca_pem", return_value=agent_trust._pem(LAB_ROOT)) as det:
            out = agent_trust.extra_trust_for(["https://certdax.sqdr.home/openbao", "https://certdax.sqdr.home",
                                               "http://plain"])
        self.assertEqual(agent_trust.count_certificates(out), 2)
        det.assert_called_once_with("https://certdax.sqdr.home:443")

    def test_extra_trust_empty_when_nothing_needed(self):
        with mock.patch.object(agent_trust, "extra_ca_pem", return_value=""), \
             mock.patch.object(agent_trust, "detected_ca_pem", return_value=""):
            self.assertEqual(agent_trust.extra_trust_for(["https://certdax.sqdr.home"]), "")


class FetchChainTests(unittest.TestCase):
    """fetch_served_chain against a real local TLS server."""

    def test_reads_full_chain(self):
        import ssl
        import threading
        leaf_key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.now(timezone.utc)
        leaf = (x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
                .issuer_name(LAB_ROOT.subject).public_key(leaf_key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=30))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
                .sign(LAB_ROOT_KEY, hashes.SHA256()))
        with tempfile.TemporaryDirectory() as d:
            certfile, keyfile = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
            with open(certfile, "wb") as f:
                f.write(leaf.public_bytes(serialization.Encoding.PEM) + LAB_ROOT.public_bytes(serialization.Encoding.PEM))
            with open(keyfile, "wb") as f:
                f.write(leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile, keyfile)
            import socket
            srv = socket.socket()
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            port = srv.getsockname()[1]

            def serve():
                conn, _ = srv.accept()
                try:
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        tls.recv(1)
                except Exception:
                    pass
            t = threading.Thread(target=serve, daemon=True)
            t.start()
            try:
                chain = agent_trust.fetch_served_chain("127.0.0.1", port)
            finally:
                t.join(5)
                srv.close()
        self.assertEqual(chain[0], leaf)
        if len(chain) > 1:  # Python 3.13+ exposes the whole chain
            self.assertEqual(chain[1], LAB_ROOT)
        found = agent_trust.find_root(chain, [("lab lab CA", LAB_ROOT)])
        self.assertIsNotNone(found)


if __name__ == "__main__":
    unittest.main()
