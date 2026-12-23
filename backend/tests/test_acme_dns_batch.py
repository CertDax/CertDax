"""dns-01 with an apex and its wildcard on the same _acme-challenge name.

- RFC 2136 adds a TXT value next to existing ones and deletes only its own,
  checked against a small TSIG-verifying DNS UPDATE server on localhost.
- For such providers the ACME client publishes every challenge of the order
  first, waits once, answers them all, then removes the records, so both
  values are in DNS while the CA validates (no value swap within the TTL).
- Providers that keep one value per name keep the one-by-one flow.

    cd backend && python -m unittest tests.test_acme_dns_batch
"""

import asyncio
import base64
import os
import socket
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dns.message  # noqa: E402
import dns.opcode  # noqa: E402
import dns.rcode  # noqa: E402
import dns.rdataclass  # noqa: E402
import dns.rdatatype  # noqa: E402
import dns.tsigkeyring  # noqa: E402

from app.services.acme_service import AcmeClient, AcmeError  # noqa: E402
from app.services.dns_providers import Rfc2136DnsProvider, TechnitiumDnsProvider  # noqa: E402

NAME = "_acme-challenge.example.com"


def run(coro):
    return asyncio.run(coro)


class UpdateServer:
    """Authoritative for example.com; applies TSIG-signed RFC 2136 TXT updates."""

    def __init__(self, key_name, secret):
        self.keyring = dns.tsigkeyring.from_text({key_name: secret})
        self.txt = {}  # name -> set of values
        self.zones_seen = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self._stop = False
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def close(self):
        self._stop = True
        self.sock.close()

    def values(self, name=NAME):
        return set(self.txt.get(name, set()))

    def _serve(self):
        while not self._stop:
            try:
                wire, addr = self.sock.recvfrom(65535)
            except OSError:
                return
            try:
                msg = dns.message.from_wire(wire, keyring=self.keyring)
            except Exception:
                continue  # bad TSIG: drop
            resp = dns.message.make_response(msg)
            if msg.opcode() == dns.opcode.UPDATE:
                self.zones_seen.append(msg.question[0].name.to_text().rstrip("."))
                for rrset in msg.update:
                    name = rrset.name.to_text().rstrip(".")
                    if rrset.rdtype != dns.rdatatype.TXT:
                        continue
                    # dnspython puts the wire class of an update in .deleting
                    deleting = getattr(rrset, "deleting", None)
                    if deleting == dns.rdataclass.ANY:  # delete the whole RRset
                        self.txt.pop(name, None)
                        continue
                    for rd in rrset:
                        value = b"".join(rd.strings).decode()
                        if deleting == dns.rdataclass.NONE:  # delete this value
                            self.txt.get(name, set()).discard(value)
                        else:  # add
                            self.txt.setdefault(name, set()).add(value)
            resp.set_rcode(dns.rcode.NOERROR)
            self.sock.sendto(resp.to_wire(), addr)


class Rfc2136AgainstServerTest(unittest.TestCase):
    def setUp(self):
        self.secret = base64.b64encode(os.urandom(32)).decode()
        self.server = UpdateServer("certdax.", self.secret)
        self.addCleanup(self.server.close)

    def provider(self, cls=Rfc2136DnsProvider):
        return cls(nameserver="127.0.0.1", port=self.server.port, key_name="certdax.",
                   key_secret=self.secret, zone="example.com")

    def test_replace_would_have_dropped_the_first_value(self):
        # Guard for the server itself: an RRset replace removes other values.
        import dns.update
        self.server.txt[NAME] = {"old"}
        upd = dns.update.UpdateMessage("example.com.")
        upd.replace(NAME + ".", 60, "TXT", '"new"')
        p = self.provider()
        run(p._send_update(upd))
        self.assertEqual(self.server.values(), {"new"})

    def test_second_value_is_added_next_to_the_first(self):
        p = self.provider()
        run(p.create_txt_record("example.com", NAME, "apex"))
        run(p.create_txt_record("example.com", NAME, "wildcard"))
        self.assertEqual(self.server.values(), {"apex", "wildcard"})

    def test_existing_value_of_another_client_survives(self):
        self.server.txt[NAME] = {"cert-manager"}
        p = self.provider(TechnitiumDnsProvider)
        run(p.create_txt_record("example.com", NAME, "ours"))
        self.assertEqual(self.server.values(), {"cert-manager", "ours"})
        run(p.delete_txt_record("example.com", NAME, "ours"))
        self.assertEqual(self.server.values(), {"cert-manager"})

    def test_wrong_tsig_secret_gets_no_answer(self):
        p = self.provider()
        p.key_secret = base64.b64encode(os.urandom(32)).decode()
        with self.assertRaises(Exception):
            run(p.create_txt_record("example.com", NAME, "x"))
        self.assertEqual(self.server.values(), set())


class FakeDns:
    """Records which TXT values exist, and when."""

    supports_multiple_txt_values = True

    def __init__(self):
        self.live = {}
        self.log = []

    async def create_txt_record(self, domain, name, value):
        self.live.setdefault(name, set()).add(value)
        self.log.append(("create", name, value))

    async def delete_txt_record(self, domain, name, value):
        self.live.get(name, set()).discard(value)
        self.log.append(("delete", name, value))


def acme_with(authzs, dns_provider, poll_error=None):
    """An AcmeClient whose CA side is faked; authzs: url -> authorization."""
    acme = AcmeClient("https://acme.invalid/directory")
    acme.directory = {"newOrder": "https://acme.invalid/new-order"}
    acme.create_order = mock.AsyncMock(return_value=("order", {"authorizations": list(authzs), "finalize": "fin"}))
    acme.get_authorization = mock.AsyncMock(side_effect=lambda url: authzs[url])
    acme.get_key_authorization = mock.Mock(side_effect=lambda token: f"ka-{token}")
    acme.get_dns_challenge_value = mock.Mock(side_effect=lambda ka: ka.replace("ka-", "v-"))
    seen_at_respond = []

    async def respond(url):
        # What the CA would find in DNS when it starts validating.
        seen_at_respond.append((url, set(dns_provider.live.get(NAME, set()))))

    acme.respond_to_challenge = mock.AsyncMock(side_effect=respond)
    acme.poll_authorization = mock.AsyncMock(side_effect=poll_error)
    acme.finalize_order = mock.AsyncMock()
    acme.seen_at_respond = seen_at_respond
    return acme


def authz(domain, token, status="pending"):
    return {"identifier": {"value": domain}, "status": status,
            "challenges": [{"type": "dns-01", "token": token, "url": f"chall-{token}"}]}


class BatchFlowTest(unittest.TestCase):
    def setUp(self):
        self.sleep = mock.AsyncMock()
        p = mock.patch("app.services.acme_service.asyncio.sleep", self.sleep)
        p.start()
        self.addCleanup(p.stop)

    def complete(self, acme, dns_provider):
        authz_urls = acme.create_order.return_value[1]["authorizations"]
        return run(acme._complete_dns_authorizations_together(authz_urls, dns_provider))

    def test_apex_and_wildcard_are_both_in_dns_while_validating(self):
        dns_provider = FakeDns()
        acme = acme_with({"a1": authz("example.com", "apex"), "a2": authz("*.example.com", "wild")}, dns_provider)
        self.complete(acme, dns_provider)
        self.assertEqual(acme.seen_at_respond, [
            ("chall-apex", {"v-apex", "v-wild"}),
            ("chall-wild", {"v-apex", "v-wild"}),
        ])
        self.sleep.assert_awaited_once_with(30)
        self.assertEqual(dns_provider.live[NAME], set())
        # Nothing is answered before every record is published.
        kinds = [entry[0] for entry in dns_provider.log]
        self.assertEqual(kinds, ["create", "create", "delete", "delete"])

    def test_already_valid_authorization_is_skipped(self):
        dns_provider = FakeDns()
        acme = acme_with({"a1": authz("example.com", "apex", status="valid"),
                          "a2": authz("*.example.com", "wild")}, dns_provider)
        self.complete(acme, dns_provider)
        self.assertEqual([e[2] for e in dns_provider.log if e[0] == "create"], ["v-wild"])

    def test_all_valid_needs_no_dns_and_no_wait(self):
        dns_provider = FakeDns()
        acme = acme_with({"a1": authz("example.com", "apex", status="valid")}, dns_provider)
        self.complete(acme, dns_provider)
        self.assertEqual(dns_provider.log, [])
        self.sleep.assert_not_awaited()

    def test_records_are_removed_when_validation_fails(self):
        dns_provider = FakeDns()
        acme = acme_with({"a1": authz("example.com", "apex"), "a2": authz("*.example.com", "wild")},
                         dns_provider, poll_error=AcmeError("invalid"))
        with self.assertRaises(AcmeError):
            self.complete(acme, dns_provider)
        self.assertEqual(dns_provider.live[NAME], set())

    def test_records_are_removed_when_publishing_the_second_fails(self):
        dns_provider = FakeDns()
        calls = {"n": 0}
        original = dns_provider.create_txt_record

        async def flaky(domain, name, value):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("RFC 2136 UPDATE failed: REFUSED")
            await original(domain, name, value)

        dns_provider.create_txt_record = flaky
        acme = acme_with({"a1": authz("example.com", "apex"), "a2": authz("*.example.com", "wild")}, dns_provider)
        with self.assertRaises(RuntimeError):
            self.complete(acme, dns_provider)
        self.assertEqual(dns_provider.live[NAME], set())
        acme.respond_to_challenge.assert_not_awaited()

    def test_request_certificate_picks_the_flow_by_provider(self):
        together = mock.AsyncMock()
        one_by_one = mock.AsyncMock()
        for provider, expected in ((FakeDns(), together), (mock.Mock(), one_by_one)):
            acme = acme_with({"a1": authz("example.com", "apex")}, FakeDns())
            acme._complete_dns_authorizations_together = together
            acme._complete_authorizations_one_by_one = one_by_one
            acme.poll_order = mock.AsyncMock(side_effect=AcmeError("stop after authorizations"))
            with self.assertRaises(AcmeError):
                run(acme.request_certificate(["example.com"], dns_provider=provider))
            self.assertEqual(expected.await_count, 1)

    def test_single_value_providers_keep_one_by_one(self):
        class SingleValue(FakeDns):
            supports_multiple_txt_values = False

        dns_provider = SingleValue()
        acme = acme_with({"a1": authz("example.com", "apex"), "a2": authz("*.example.com", "wild")}, dns_provider)
        acme.poll_order = mock.AsyncMock(side_effect=AcmeError("stop after authorizations"))
        with self.assertRaises(AcmeError):
            run(acme.request_certificate(["example.com", "*.example.com"], dns_provider=dns_provider))
        self.assertEqual(self.sleep.await_count, 2)
        self.assertEqual([e[0] for e in dns_provider.log], ["create", "delete", "create", "delete"])


if __name__ == "__main__":
    unittest.main()
