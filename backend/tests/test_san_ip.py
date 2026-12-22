"""IP addresses in the SAN of self-signed and CA-signed certificates.

    cd backend && python -m unittest tests.test_san_ip
"""

import ipaddress
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography import x509  # noqa: E402

from app.api.selfsigned import _generate_ca_signed, _generate_self_signed  # noqa: E402
from app.schemas.selfsigned import SelfSignedRequest  # noqa: E402
from app.utils.crypto import parse_certificate_domains, san_entry, san_names  # noqa: E402


def _san(cert_pem: str) -> x509.SubjectAlternativeName:
    cert = x509.load_pem_x509_certificate(cert_pem.encode())
    return cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value


class SanEntryTests(unittest.TestCase):
    def test_ip_addresses_become_ip_entries(self):
        self.assertEqual(san_entry("192.168.1.1"), x509.IPAddress(ipaddress.ip_address("192.168.1.1")))
        self.assertEqual(san_entry("fd00::1"), x509.IPAddress(ipaddress.ip_address("fd00::1")))

    def test_names_stay_dns_entries(self):
        for name in ("nas.lab", "*.lab-charts.svc", "localhost", "1.2.3.4.nip.io", "999.1.1.1"):
            self.assertEqual(san_entry(name), x509.DNSName(name), name)


class GeneratedCertificateTests(unittest.TestCase):
    def _request(self, **kw):
        return SelfSignedRequest(common_name="nas.lab", san_domains=["10.0.0.5", "fd00::5", "backup.lab"],
                                 key_type="ec", key_size=256, **kw)

    def _assert_san(self, cert_pem: str):
        san = _san(cert_pem)
        self.assertEqual(san.get_values_for_type(x509.DNSName), ["nas.lab", "backup.lab"])
        self.assertEqual(san.get_values_for_type(x509.IPAddress),
                         [ipaddress.ip_address("10.0.0.5"), ipaddress.ip_address("fd00::5")])
        self.assertEqual(san_names(san), ["nas.lab", "backup.lab", "10.0.0.5", "fd00::5"])
        self.assertEqual(parse_certificate_domains(cert_pem), ["nas.lab", "backup.lab", "10.0.0.5", "fd00::5"])

    def test_self_signed(self):
        cert_pem, _ = _generate_self_signed(self._request())
        self._assert_san(cert_pem)

    def test_ca_signed(self):
        ca_pem, ca_key = _generate_self_signed(SelfSignedRequest(
            common_name="Test CA", key_type="ec", key_size=256, is_ca=True))
        cert_pem, _ = _generate_ca_signed(self._request(), ca_pem, ca_key)
        self._assert_san(cert_pem)

    def test_ip_as_common_name(self):
        cert_pem, _ = _generate_self_signed(SelfSignedRequest(common_name="10.0.0.9", key_type="ec", key_size=256))
        self.assertEqual(_san(cert_pem).get_values_for_type(x509.IPAddress), [ipaddress.ip_address("10.0.0.9")])


if __name__ == "__main__":
    unittest.main()
