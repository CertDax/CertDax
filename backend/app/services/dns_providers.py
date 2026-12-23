import abc
import asyncio
import logging

import httpx

logger = logging.getLogger(__name__)


def _raise_for_delete(provider: str, resp: httpx.Response) -> None:
    """Raise when a provider rejected a record delete.

    404 means the record is already gone, which is the outcome we want.
    Raising lets the caller report a failed cleanup instead of logging it
    as deleted.
    """
    if resp.status_code in (200, 202, 204, 404):
        return
    raise RuntimeError(
        f"{provider} DNS delete failed: HTTP {resp.status_code} {resp.text}"
    )


class DnsProviderBase(abc.ABC):
    @abc.abstractmethod
    async def create_txt_record(self, domain: str, name: str, value: str):
        pass

    @abc.abstractmethod
    async def delete_txt_record(self, domain: str, name: str, value: str):
        pass


class ManualDnsProvider(DnsProviderBase):
    async def create_txt_record(self, domain: str, name: str, value: str):
        logger.info(
            f"[MANUAL] Please create DNS TXT record:\n"
            f"  Name:  {name}\n"
            f"  Value: {value}\n"
            f"  Then wait for propagation."
        )

    async def delete_txt_record(self, domain: str, name: str, value: str):
        logger.info(f"[MANUAL] You can now remove the TXT record: {name}")


class AcmeDnsProvider(DnsProviderBase):
    """
    acme-dns-protocol-compatible provider.

    Works against:
      - joohoi/acme-dns (the upstream reference implementation)
      - CertDax's built-in ``certdax-acme-server`` resolver

    Credentials map to acme-dns' standard headers:

      ``api_base``  HTTP(S) URL of the acme-dns ``/update`` endpoint host
                    (e.g. ``http://certdax-acme-server:8053`` for Compose,
                    or ``https://acme-dns.example.com``).
      ``username``  ``X-Api-User`` value. For the built-in resolver this
                    is the EAB KID issued in Settings.
      ``password``  ``X-Api-Key`` value. For the built-in resolver this
                    is the EAB HMAC key.
      ``subdomain`` Optional. Pre-registered acme-dns UUID for the
                    target FQDN. Required for joohoi/acme-dns (which is
                    keyed by UUID + CNAME). Leave empty for the
                    CertDax built-in resolver, which keys by FQDN.

    Deletes are best-effort: the acme-dns wire protocol has no DELETE
    verb, so we rely on the resolver's own TTL-based expiry.
    """

    def __init__(
        self,
        api_base: str,
        username: str,
        password: str,
        subdomain: str = "",
    ):
        self.api_base = api_base.rstrip("/")
        self.username = username
        self.password = password
        self.subdomain = subdomain.strip()
        self.client = httpx.AsyncClient(
            timeout=15.0,
            headers={
                "X-Api-User": self.username,
                "X-Api-Key": self.password,
            },
        )

    def _subdomain_for(self, name: str) -> str:
        if self.subdomain:
            return self.subdomain
        # CertDax built-in resolver keys by FQDN. Strip the leading
        # _acme-challenge. label so the stored key matches the cert
        # subject the operator sees in the dashboard.
        n = name.rstrip(".")
        if n.startswith("_acme-challenge."):
            n = n[len("_acme-challenge.") :]
        return n

    async def create_txt_record(self, domain: str, name: str, value: str):
        resp = await self.client.post(
            f"{self.api_base}/update",
            json={"subdomain": self._subdomain_for(name), "txt": value},
        )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"acme-dns /update failed: HTTP {resp.status_code} {resp.text}"
            )
        logger.info(f"acme-dns TXT pushed for {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        # acme-dns wire protocol has no delete; resolvers expire on TTL.
        # Logged for traceability.
        logger.info(
            f"acme-dns TXT for {name} left to TTL expiry (no delete in protocol)"
        )


class CloudflareDnsProvider(DnsProviderBase):
    def __init__(self, api_token: str):
        self.api_token = api_token
        self.base_url = "https://api.cloudflare.com/client/v4"
        self.client = httpx.AsyncClient(
            timeout=30.0,
            headers={"Authorization": f"Bearer {self.api_token}"},
        )
        self._record_ids: dict[str, str] = {}

    async def _get_zone_id(self, domain: str) -> str:
        parts = domain.split(".")
        for i in range(len(parts) - 1):
            zone_name = ".".join(parts[i:])
            resp = await self.client.get(
                f"{self.base_url}/zones", params={"name": zone_name}
            )
            data = resp.json()
            if data.get("result"):
                return data["result"][0]["id"]
        raise RuntimeError(f"Could not find Cloudflare zone for {domain}")

    async def create_txt_record(self, domain: str, name: str, value: str):
        zone_id = await self._get_zone_id(domain)

        # Delete any existing TXT records with the same name first
        existing = await self.client.get(
            f"{self.base_url}/zones/{zone_id}/dns_records",
            params={"type": "TXT", "name": name},
        )
        existing_data = existing.json()
        for rec in existing_data.get("result", []):
            await self.client.delete(
                f"{self.base_url}/zones/{zone_id}/dns_records/{rec['id']}"
            )
            logger.info(f"Deleted existing Cloudflare TXT record: {name} (id={rec['id']})")

        resp = await self.client.post(
            f"{self.base_url}/zones/{zone_id}/dns_records",
            json={"type": "TXT", "name": name, "content": value, "ttl": 60},
        )
        data = resp.json()
        if not data.get("success"):
            raise RuntimeError(f"Cloudflare DNS create failed: {data.get('errors')}")
        self._record_ids[f"{name}:{value}"] = data["result"]["id"]
        logger.info(f"Created Cloudflare TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        record_id = self._record_ids.get(f"{name}:{value}")
        if not record_id:
            return
        zone_id = await self._get_zone_id(domain)
        resp = await self.client.delete(
            f"{self.base_url}/zones/{zone_id}/dns_records/{record_id}"
        )
        _raise_for_delete("Cloudflare", resp)
        logger.info(f"Deleted Cloudflare TXT record: {name}")


class TransIPDnsProvider(DnsProviderBase):
    def __init__(self, login: str, private_key: str):
        self.login = login
        self.private_key = private_key
        self.base_url = "https://api.transip.nl/v6"
        self._token: str | None = None
        self.client = httpx.AsyncClient(timeout=30.0)

    async def _get_token(self) -> str:
        if self._token:
            return self._token

        import json
        import time
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from app.utils.crypto import base64url_encode

        key = serialization.load_pem_private_key(
            self.private_key.encode(), password=None
        )

        body = json.dumps(
            {
                "login": self.login,
                "nonce": str(int(time.time())),
                "read_only": False,
                "expiration_time": "30 minutes",
                "label": "certdax",
                "global_key": True,
            }
        )

        signature = key.sign(body.encode(), padding.PKCS1v15(), hashes.SHA512())

        resp = await self.client.post(
            f"{self.base_url}/auth",
            content=body,
            headers={
                "Content-Type": "application/json",
                "Signature": base64url_encode(signature),
            },
        )
        data = resp.json()
        self._token = data["token"]
        return self._token

    def _get_zone_and_record(self, name: str) -> tuple[str, str]:
        parts = name.split(".")
        if len(parts) >= 3:
            zone = ".".join(parts[-2:])
            record = ".".join(parts[:-2])
        else:
            zone = name
            record = "@"
        return zone, record

    async def create_txt_record(self, domain: str, name: str, value: str):
        token = await self._get_token()
        zone, record_name = self._get_zone_and_record(name)

        # Add a single entry. A PUT of the full entry list replaces the whole
        # zone, so a failed or partial read would wipe unrelated records.
        resp = await self.client.post(
            f"{self.base_url}/domains/{zone}/dns",
            json={
                "dnsEntry": {
                    "name": record_name,
                    "expire": 60,
                    "type": "TXT",
                    "content": value,
                }
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code not in (200, 201, 204):
            raise RuntimeError(f"TransIP DNS create failed: {resp.text}")
        logger.info(f"Created TransIP TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        token = await self._get_token()
        zone, record_name = self._get_zone_and_record(name)

        # httpx's delete() takes no body, so send the DELETE via request().
        resp = await self.client.request(
            "DELETE",
            f"{self.base_url}/domains/{zone}/dns",
            json={
                "dnsEntry": {
                    "name": record_name,
                    "expire": 60,
                    "type": "TXT",
                    "content": value,
                }
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        _raise_for_delete("TransIP", resp)
        logger.info(f"Deleted TransIP TXT record: {name}")


class HetznerDnsProvider(DnsProviderBase):
    """Hetzner DNS via the Hetzner Cloud API — requires a Cloud API token with
    Read & Write permission (Hetzner Console → project → Security → API Tokens).

    The legacy DNS Console API (dns.hetzner.com) was shut down in May 2026;
    tokens created there no longer work.
    """

    def __init__(self, api_token: str):
        self.api_token = api_token
        self.base_url = "https://api.hetzner.cloud/v1"
        self.client = httpx.AsyncClient(
            timeout=30.0,
            headers={"Authorization": f"Bearer {self.api_token}"},
        )

    async def _get_zone(self, domain: str) -> str:
        parts = domain.rstrip(".").lower().split(".")
        for i in range(len(parts) - 1):
            zone_name = ".".join(parts[i:])
            resp = await self.client.get(
                f"{self.base_url}/zones", params={"name": zone_name}
            )
            if resp.status_code != 200:
                raise RuntimeError(
                    f"Hetzner DNS zone lookup failed: HTTP {resp.status_code} {resp.text}"
                )
            if resp.json().get("zones"):
                return zone_name
        raise RuntimeError(f"Could not find Hetzner DNS zone for {domain}")

    @staticmethod
    def _rrset_name(name: str, zone: str) -> str:
        # RRSet names are relative to the zone, lower case, "@" for the apex.
        fqdn = name.rstrip(".").lower()
        if fqdn == zone:
            return "@"
        return fqdn[: -(len(zone) + 1)] if fqdn.endswith(f".{zone}") else fqdn

    async def _get_txt_rrset(self, zone: str, rrset: str) -> dict | None:
        resp = await self.client.get(
            f"{self.base_url}/zones/{zone}/rrsets/{rrset}/TXT"
        )
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise RuntimeError(
                f"Hetzner DNS record lookup failed: HTTP {resp.status_code} {resp.text}"
            )
        return resp.json()["rrset"]

    async def _wait_for_action(self, resp: httpx.Response, what: str) -> None:
        # RRSet changes run as asynchronous actions; wait until the change
        # has been applied so errors surface here.
        if resp.status_code not in (200, 201):
            raise RuntimeError(
                f"Hetzner DNS {what} failed: HTTP {resp.status_code} {resp.text}"
            )
        action = resp.json().get("action")
        for _ in range(30):
            if not action or action.get("status") == "success":
                return
            if action.get("status") == "error":
                raise RuntimeError(f"Hetzner DNS {what} failed: {action.get('error')}")
            await asyncio.sleep(2)
            poll = await self.client.get(
                f"{self.base_url}/zones/actions/{action['id']}"
            )
            if poll.status_code != 200:
                raise RuntimeError(
                    f"Hetzner DNS action lookup failed: HTTP {poll.status_code} {poll.text}"
                )
            action = poll.json()["action"]
        raise RuntimeError(
            f"Hetzner DNS {what} did not finish in time (action {action['id']})"
        )

    async def create_txt_record(self, domain: str, name: str, value: str):
        zone = await self._get_zone(domain)
        rrset = self._rrset_name(name, zone)
        txt = f'"{value}"'  # Hetzner requires quoted TXT values

        existing = await self._get_txt_rrset(zone, rrset)
        if existing and txt in [r.get("value") for r in existing.get("records", [])]:
            logger.info(f"Hetzner TXT record already present: {name}")
            return
        # add_records creates the RRSet when it is missing. A TTL sent for an
        # existing RRSet must equal its current TTL, so reuse that one.
        body: dict = {"records": [{"value": txt}]}
        if existing is None:
            body["ttl"] = 60
        elif existing.get("ttl") is not None:
            body["ttl"] = existing["ttl"]
        resp = await self.client.post(
            f"{self.base_url}/zones/{zone}/rrsets/{rrset}/TXT/actions/add_records",
            json=body,
        )
        await self._wait_for_action(resp, "create")
        logger.info(f"Created Hetzner TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        # Stateless: look the record up by value, so cleanup also works from a
        # provider instance that did not create it. Other values are kept.
        zone = await self._get_zone(domain)
        rrset = self._rrset_name(name, zone)
        txt = f'"{value}"'

        existing = await self._get_txt_rrset(zone, rrset)
        if not existing or txt not in [r.get("value") for r in existing.get("records", [])]:
            return
        # remove_records deletes the RRSet itself once it is empty.
        resp = await self.client.post(
            f"{self.base_url}/zones/{zone}/rrsets/{rrset}/TXT/actions/remove_records",
            json={"records": [{"value": txt}]},
        )
        await self._wait_for_action(resp, "delete")
        logger.info(f"Deleted Hetzner TXT record: {name}")


class IonosDnsProvider(DnsProviderBase):
    """IONOS DNS API — requires an API key ("<prefix>.<secret>") from
    https://developer.hosting.ionos.com/keys"""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.hosting.ionos.com/dns/v1"
        self.client = httpx.AsyncClient(
            timeout=30.0,
            headers={"X-API-Key": self.api_key},
        )

    async def _get_zone_id(self, domain: str) -> str:
        resp = await self.client.get(f"{self.base_url}/zones")
        if resp.status_code != 200:
            raise RuntimeError(f"IONOS DNS zone lookup failed: {resp.text}")
        zones = {z["name"].rstrip(".").lower(): z["id"] for z in resp.json()}
        parts = domain.rstrip(".").lower().split(".")
        for i in range(len(parts) - 1):
            zone_name = ".".join(parts[i:])
            if zone_name in zones:
                return zones[zone_name]
        raise RuntimeError(f"Could not find IONOS DNS zone for {domain}")

    async def create_txt_record(self, domain: str, name: str, value: str):
        zone_id = await self._get_zone_id(domain)
        resp = await self.client.post(
            f"{self.base_url}/zones/{zone_id}/records",
            json=[
                {
                    "name": name.rstrip("."),
                    "type": "TXT",
                    "content": value,
                    "ttl": 60,
                    "prio": 0,
                    "disabled": False,
                }
            ],
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"IONOS DNS create failed: {resp.text}")
        logger.info(f"Created IONOS TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        # Stateless: look the record up by name and content, so cleanup works
        # even when this provider instance did not create the record. Other
        # TXT values on the same name (e.g. wildcard + base domain) are kept.
        zone_id = await self._get_zone_id(domain)
        resp = await self.client.get(
            f"{self.base_url}/zones/{zone_id}", params={"recordType": "TXT"}
        )
        if resp.status_code != 200:
            raise RuntimeError(f"IONOS DNS record lookup failed: {resp.text}")
        fqdn = name.rstrip(".").lower()
        for rec in resp.json().get("records", []):
            # IONOS returns TXT content wrapped in double quotes.
            if (
                rec.get("name", "").rstrip(".").lower() == fqdn
                and rec.get("content", "").strip('"') == value
            ):
                del_resp = await self.client.delete(
                    f"{self.base_url}/zones/{zone_id}/records/{rec['id']}"
                )
                _raise_for_delete("IONOS", del_resp)
                logger.info(f"Deleted IONOS TXT record: {name}")


class DigitalOceanDnsProvider(DnsProviderBase):
    """DigitalOcean DNS API — requires a personal access token."""

    def __init__(self, api_token: str):
        self.api_token = api_token
        self.base_url = "https://api.digitalocean.com/v2"
        self.client = httpx.AsyncClient(
            timeout=30.0,
            headers={"Authorization": f"Bearer {self.api_token}"},
        )
        self._record_ids: dict[str, int] = {}

    def _get_zone_and_record(self, name: str) -> tuple[str, str]:
        parts = name.split(".")
        if len(parts) >= 3:
            zone = ".".join(parts[-2:])
            record = ".".join(parts[:-2])
        else:
            zone = name
            record = "@"
        return zone, record

    async def create_txt_record(self, domain: str, name: str, value: str):
        zone, record_name = self._get_zone_and_record(name)
        resp = await self.client.post(
            f"{self.base_url}/domains/{zone}/records",
            json={"type": "TXT", "name": record_name, "data": value, "ttl": 60},
        )
        data = resp.json()
        if "domain_record" not in data:
            raise RuntimeError(f"DigitalOcean DNS create failed: {data}")
        self._record_ids[f"{name}:{value}"] = data["domain_record"]["id"]
        logger.info(f"Created DigitalOcean TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        record_id = self._record_ids.get(f"{name}:{value}")
        if not record_id:
            return
        zone, _ = self._get_zone_and_record(name)
        resp = await self.client.delete(
            f"{self.base_url}/domains/{zone}/records/{record_id}"
        )
        _raise_for_delete("DigitalOcean", resp)
        logger.info(f"Deleted DigitalOcean TXT record: {name}")


class VultrDnsProvider(DnsProviderBase):
    """Vultr DNS API v2 — requires an API key from https://my.vultr.com/settings/#settingsapi"""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.vultr.com/v2"
        self.client = httpx.AsyncClient(
            timeout=30.0,
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        self._record_ids: dict[str, str] = {}

    def _get_zone_and_record(self, name: str) -> tuple[str, str]:
        parts = name.split(".")
        if len(parts) >= 3:
            zone = ".".join(parts[-2:])
            record = ".".join(parts[:-2])
        else:
            zone = name
            record = ""
        return zone, record

    async def create_txt_record(self, domain: str, name: str, value: str):
        zone, record_name = self._get_zone_and_record(name)
        resp = await self.client.post(
            f"{self.base_url}/domains/{zone}/records",
            json={"type": "TXT", "name": record_name, "data": f'"{value}"', "ttl": 60},
        )
        data = resp.json()
        if "record" not in data:
            raise RuntimeError(f"Vultr DNS create failed: {data}")
        self._record_ids[f"{name}:{value}"] = data["record"]["id"]
        logger.info(f"Created Vultr TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        record_id = self._record_ids.get(f"{name}:{value}")
        if not record_id:
            return
        zone, _ = self._get_zone_and_record(name)
        resp = await self.client.delete(
            f"{self.base_url}/domains/{zone}/records/{record_id}"
        )
        _raise_for_delete("Vultr", resp)
        logger.info(f"Deleted Vultr TXT record: {name}")


class OvhDnsProvider(DnsProviderBase):
    """OVH DNS API — requires application_key, application_secret, consumer_key.

    See https://api.ovh.com/createToken/ to generate these.
    """

    def __init__(
        self,
        endpoint: str,
        application_key: str,
        application_secret: str,
        consumer_key: str,
    ):
        self.application_key = application_key
        self.application_secret = application_secret
        self.consumer_key = consumer_key
        endpoints = {
            "ovh-eu": "https://eu.api.ovh.com/1.0",
            "ovh-ca": "https://ca.api.ovh.com/1.0",
            "ovh-us": "https://api.us.ovhcloud.com/1.0",
        }
        self.base_url = endpoints.get(endpoint, endpoints["ovh-eu"])
        self.client = httpx.AsyncClient(timeout=30.0)
        self._record_ids: dict[str, int] = {}

    async def _request(self, method: str, path: str, body: str = "") -> httpx.Response:
        import hashlib
        import time

        now = str(int(time.time()))
        url = f"{self.base_url}{path}"
        sig_data = f"{self.application_secret}+{self.consumer_key}+{method.upper()}+{url}+{body}+{now}"
        signature = "$1$" + hashlib.sha1(sig_data.encode()).hexdigest()

        headers = {
            "X-Ovh-Application": self.application_key,
            "X-Ovh-Consumer": self.consumer_key,
            "X-Ovh-Timestamp": now,
            "X-Ovh-Signature": signature,
            "Content-Type": "application/json",
        }
        return await self.client.request(method, url, content=body, headers=headers)

    def _get_zone_and_subdomain(self, name: str) -> tuple[str, str]:
        parts = name.split(".")
        if len(parts) >= 3:
            zone = ".".join(parts[-2:])
            sub = ".".join(parts[:-2])
        else:
            zone = name
            sub = ""
        return zone, sub

    async def create_txt_record(self, domain: str, name: str, value: str):
        import json as _json

        zone, sub = self._get_zone_and_subdomain(name)
        body = _json.dumps(
            {"fieldType": "TXT", "subDomain": sub, "target": value, "ttl": 60}
        )
        resp = await self._request("POST", f"/domain/zone/{zone}/record", body)
        data = resp.json()
        if "id" not in data:
            raise RuntimeError(f"OVH DNS create failed: {data}")
        self._record_ids[f"{name}:{value}"] = data["id"]
        # Refresh zone
        await self._request("POST", f"/domain/zone/{zone}/refresh")
        logger.info(f"Created OVH TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        record_id = self._record_ids.get(f"{name}:{value}")
        if not record_id:
            return
        zone, _ = self._get_zone_and_subdomain(name)
        resp = await self._request("DELETE", f"/domain/zone/{zone}/record/{record_id}")
        _raise_for_delete("OVH", resp)
        # OVH only applies record changes after a zone refresh.
        resp = await self._request("POST", f"/domain/zone/{zone}/refresh")
        if resp.status_code != 200:
            raise RuntimeError(
                f"OVH DNS zone refresh failed: HTTP {resp.status_code} {resp.text}"
            )
        logger.info(f"Deleted OVH TXT record: {name}")


class Route53DnsProvider(DnsProviderBase):
    """AWS Route53 DNS — requires access_key_id and secret_access_key."""

    host = "route53.amazonaws.com"
    service = "route53"

    def __init__(self, access_key_id: str, secret_access_key: str, region: str = "us-east-1"):
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        # Route 53 is a global service; its requests are signed for us-east-1.
        self.region = region
        self.client = httpx.AsyncClient(timeout=30.0)

    def _sign(
        self,
        method: str,
        path: str,
        query: str,
        body: bytes,
        headers: dict[str, str],
        now=None,
    ) -> None:
        """Add AWS Signature Version 4 headers to ``headers`` (lower-case keys)."""
        import hashlib
        import hmac
        from datetime import datetime, timezone

        now = now or datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        headers["host"] = self.host
        headers["x-amz-date"] = amz_date

        signed_headers = ";".join(sorted(headers))
        canonical_headers = "".join(
            f"{k}:{headers[k].strip()}\n" for k in sorted(headers)
        )
        canonical_request = "\n".join(
            [
                method,
                path,
                query,
                canonical_headers,
                signed_headers,
                hashlib.sha256(body).hexdigest(),
            ]
        )
        scope = f"{date_stamp}/{self.region}/{self.service}/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode()).hexdigest(),
            ]
        )

        key = ("AWS4" + self.secret_access_key).encode()
        for part in (date_stamp, self.region, self.service, "aws4_request"):
            key = hmac.new(key, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(key, string_to_sign.encode(), hashlib.sha256).hexdigest()

        headers["authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

    async def _request(
        self, method: str, path: str, params: dict[str, str] | None = None, body: str = ""
    ) -> httpx.Response:
        from urllib.parse import quote

        # Build the query string ourselves so the signed and the sent query
        # are byte-for-byte identical.
        query = "&".join(
            f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}"
            for k, v in sorted((params or {}).items())
        )
        headers: dict[str, str] = {}
        if body:
            headers["content-type"] = "application/xml"
        self._sign(method, path, query, body.encode(), headers)
        url = f"https://{self.host}{path}" + (f"?{query}" if query else "")
        return await self.client.request(
            method, url, content=body.encode() if body else None, headers=headers
        )

    async def _get_hosted_zone_id(self, domain: str) -> str:
        import xml.etree.ElementTree as ET

        parts = domain.split(".")
        for i in range(len(parts) - 1):
            zone_name = ".".join(parts[i:]) + "."
            resp = await self._request(
                "GET",
                "/2013-04-01/hostedzonesbyname",
                {"dnsname": zone_name, "maxitems": "1"},
            )
            if resp.status_code != 200:
                raise RuntimeError(
                    f"Route53 hosted zone lookup failed: HTTP {resp.status_code} {resp.text}"
                )
            root = ET.fromstring(resp.text)
            ns = {"r53": "https://route53.amazonaws.com/doc/2013-04-01/"}
            for hz in root.findall(".//r53:HostedZone", ns):
                hz_name = hz.findtext("r53:Name", "", ns)
                if hz_name == zone_name:
                    return hz.findtext("r53:Id", "", ns).replace("/hostedzone/", "")
        raise RuntimeError(f"Could not find Route53 hosted zone for {domain}")

    async def _change_record(self, action: str, domain: str, name: str, value: str):
        zone_id = await self._get_hosted_zone_id(domain)

        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<ChangeResourceRecordSetsRequest xmlns="https://route53.amazonaws.com/doc/2013-04-01/">
  <ChangeBatch>
    <Changes>
      <Change>
        <Action>{action}</Action>
        <ResourceRecordSet>
          <Name>{name}</Name>
          <Type>TXT</Type>
          <TTL>60</TTL>
          <ResourceRecords>
            <ResourceRecord>
              <Value>"{value}"</Value>
            </ResourceRecord>
          </ResourceRecords>
        </ResourceRecordSet>
      </Change>
    </Changes>
  </ChangeBatch>
</ChangeResourceRecordSetsRequest>"""

        resp = await self._request(
            "POST", f"/2013-04-01/hostedzone/{zone_id}/rrset", body=body
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Route53 DNS {action} failed: {resp.text}")

    async def create_txt_record(self, domain: str, name: str, value: str):
        await self._change_record("UPSERT", domain, name, value)
        logger.info(f"Created Route53 TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        try:
            await self._change_record("DELETE", domain, name, value)
        except RuntimeError as e:
            # Already gone, e.g. removed by hand; nothing left to clean up.
            if "but it was not found" in str(e):
                return
            raise
        logger.info(f"Deleted Route53 TXT record: {name}")


class GoogleCloudDnsProvider(DnsProviderBase):
    """Google Cloud DNS — requires project_id and a service account JSON key."""

    def __init__(self, project_id: str, service_account_json: str):
        import json as _json

        self.project_id = project_id
        self.sa_info = _json.loads(service_account_json) if isinstance(service_account_json, str) else service_account_json
        self.base_url = "https://dns.googleapis.com/dns/v1"
        self.client = httpx.AsyncClient(timeout=30.0)
        self._token: str | None = None
        self._token_expires: float = 0

    async def _get_access_token(self) -> str:
        import json as _json
        import time

        now = time.time()
        if self._token and now < self._token_expires - 60:
            return self._token

        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        import base64

        header = base64.urlsafe_b64encode(
            _json.dumps({"alg": "RS256", "typ": "JWT"}).encode()
        ).rstrip(b"=")

        iat = int(now)
        exp = iat + 3600
        claims = _json.dumps(
            {
                "iss": self.sa_info["client_email"],
                "scope": "https://www.googleapis.com/auth/ndev.clouddns.readwrite",
                "aud": "https://oauth2.googleapis.com/token",
                "iat": iat,
                "exp": exp,
            }
        )
        payload = base64.urlsafe_b64encode(claims.encode()).rstrip(b"=")
        signing_input = header + b"." + payload

        key = serialization.load_pem_private_key(
            self.sa_info["private_key"].encode(), password=None
        )
        signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        sig_b64 = base64.urlsafe_b64encode(signature).rstrip(b"=")

        jwt = (signing_input + b"." + sig_b64).decode()

        resp = await self.client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": jwt,
            },
        )
        data = resp.json()
        self._token = data["access_token"]
        self._token_expires = now + data.get("expires_in", 3600)
        return self._token

    async def _get_managed_zone(self, domain: str) -> str:
        token = await self._get_access_token()
        resp = await self.client.get(
            f"{self.base_url}/projects/{self.project_id}/managedZones",
            headers={"Authorization": f"Bearer {token}"},
        )
        data = resp.json()
        parts = domain.split(".")
        for i in range(len(parts) - 1):
            zone_dns = ".".join(parts[i:]) + "."
            for mz in data.get("managedZones", []):
                if mz["dnsName"] == zone_dns:
                    return mz["name"]
        raise RuntimeError(f"Could not find Google Cloud DNS zone for {domain}")

    async def _get_txt_rrset(self, token: str, zone_name: str, fqdn: str) -> dict | None:
        resp = await self.client.get(
            f"{self.base_url}/projects/{self.project_id}/managedZones/{zone_name}/rrsets",
            params={"name": fqdn, "type": "TXT"},
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Google Cloud DNS record lookup failed: {resp.text}")
        rrsets = resp.json().get("rrsets", [])
        return rrsets[0] if rrsets else None

    async def _apply_change(self, token: str, zone_name: str, change: dict, what: str):
        resp = await self.client.post(
            f"{self.base_url}/projects/{self.project_id}/managedZones/{zone_name}/changes",
            json=change,
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Google Cloud DNS {what} failed: {resp.text}")

    async def create_txt_record(self, domain: str, name: str, value: str):
        token = await self._get_access_token()
        zone_name = await self._get_managed_zone(domain)
        fqdn = name if name.endswith(".") else name + "."
        txt = f'"{value}"'

        # Adding a TXT set that already exists (e.g. one a failed cleanup
        # left behind) fails with 409, so replace it with a set that also
        # holds the new value.
        existing = await self._get_txt_rrset(token, zone_name, fqdn)
        rrdatas = existing.get("rrdatas", []) if existing else []
        if txt in rrdatas:
            logger.info(f"Google Cloud DNS TXT record already present: {name}")
            return
        change: dict = {
            "additions": [
                {"name": fqdn, "type": "TXT", "ttl": 60, "rrdatas": rrdatas + [txt]}
            ]
        }
        if existing:
            change["deletions"] = [existing]
        await self._apply_change(token, zone_name, change, "create")
        logger.info(f"Created Google Cloud DNS TXT record: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str):
        token = await self._get_access_token()
        zone_name = await self._get_managed_zone(domain)
        fqdn = name if name.endswith(".") else name + "."
        txt = f'"{value}"'

        existing = await self._get_txt_rrset(token, zone_name, fqdn)
        if not existing or txt not in existing.get("rrdatas", []):
            return
        # Deletions must match the existing set exactly; put any other
        # values back in the same atomic change.
        change: dict = {"deletions": [existing]}
        remaining = [r for r in existing["rrdatas"] if r != txt]
        if remaining:
            change["additions"] = [
                {
                    "name": fqdn,
                    "type": "TXT",
                    "ttl": existing.get("ttl", 60),
                    "rrdatas": remaining,
                }
            ]
        await self._apply_change(token, zone_name, change, "delete")
        logger.info(f"Deleted Google Cloud DNS TXT record: {name}")


class Rfc2136DnsProvider(DnsProviderBase):
    """Generic RFC 2136 (DNS UPDATE) provider with TSIG authentication.

    TXT values are added next to existing ones (never replacing the RRset),
    so the apex and wildcard challenge of one order, or another ACME client
    such as cert-manager, can have a value on the same name at the same time.

    Works with any DNS server that supports RFC 2136 dynamic updates, such as
    BIND, Knot DNS, PowerDNS, NSD, and Technitium DNS.

    Credentials:
      ``nameserver``   IP or hostname of the authoritative DNS server that
                       accepts RFC 2136 UPDATE messages.
      ``port``         UDP/TCP port (default 53).
      ``key_name``     TSIG key name (e.g. ``certdax.`` or ``_acme-challenge``).
      ``key_secret``   Base64-encoded TSIG secret.
      ``key_algorithm``TSIG algorithm (default ``hmac-sha256``).
                       Supported: hmac-md5, hmac-sha1, hmac-sha224,
                       hmac-sha256, hmac-sha384, hmac-sha512.
      ``zone``         Optional. DNS zone to update. When omitted, the zone
                       is derived from the record name by dropping the
                       leftmost label.
      ``ttl``          Optional TXT record TTL in seconds (default 60).
    """

    _ALGORITHM_MAP: dict[str, str] = {
        "hmac-md5": "HMAC-MD5.SIG-ALG.REG.INT",
        "hmac-sha1": "hmac-sha1",
        "hmac-sha224": "hmac-sha224",
        "hmac-sha256": "hmac-sha256",
        "hmac-sha384": "hmac-sha384",
        "hmac-sha512": "hmac-sha512",
    }

    def __init__(
        self,
        nameserver: str,
        key_name: str,
        key_secret: str,
        key_algorithm: str = "hmac-sha256",
        port: int = 53,
        zone: str = "",
        ttl: int = 60,
    ):
        self.nameserver = nameserver
        self.port = port
        self.key_name = key_name
        self.key_secret = key_secret
        self.key_algorithm = key_algorithm.lower()
        self.zone = zone.strip().rstrip(".")
        self.ttl = ttl

    # Several TXT values can live on one name at once: the ACME client
    # publishes all challenges of an order together (see AcmeClient).
    supports_multiple_txt_values = True

    def _resolve_algorithm(self):
        import dns.tsig

        alg_name = self._ALGORITHM_MAP.get(self.key_algorithm, "hmac-sha256")
        return dns.tsig.HMAC_MD5 if alg_name == "HMAC-MD5.SIG-ALG.REG.INT" else getattr(
            dns.tsig, alg_name.upper().replace("-", "_"), dns.tsig.HMAC_SHA256
        )

    def _get_zone(self, name: str) -> str:
        """Return the zone to update.

        Explicit zone takes precedence; otherwise we derive it from the record
        name by dropping the leftmost label (e.g. _acme-challenge.example.com
        → example.com).
        """
        if self.zone:
            return self.zone
        parts = name.rstrip(".").split(".")
        if len(parts) >= 3:
            return ".".join(parts[1:])
        return ".".join(parts)

    async def _resolve_nameserver(self) -> str:
        """Return a literal IP address for the configured nameserver.

        ``dns.asyncquery.udp_with_fallback`` requires an IP address. If the
        operator configured a hostname, resolve it to an A/AAAA record first.
        """
        import dns.inet

        try:
            # Already a valid IPv4/IPv6 literal — use as-is.
            dns.inet.af_for_address(self.nameserver)
            return self.nameserver
        except ValueError:
            pass

        import dns.asyncresolver

        for rdtype in ("A", "AAAA"):
            try:
                answer = await dns.asyncresolver.resolve(self.nameserver, rdtype)
                return answer[0].address
            except Exception:
                continue

        raise RuntimeError(
            f"Could not resolve RFC 2136 nameserver '{self.nameserver}' "
            f"to an IP address"
        )

    async def _send_update(self, update) -> None:
        import asyncio
        import dns.asyncresolver
        import dns.asyncquery
        import dns.tsig
        import dns.tsigkeyring
        import dns.name

        loop = asyncio.get_event_loop()

        # Build a TSIG keyring from the base64-encoded secret and sign
        # the update message. ``from_text`` maps {name: base64_secret}
        # to {dns.name.Name: dns.tsig.Key}.
        keyring = dns.tsigkeyring.from_text({self.key_name: self.key_secret})
        update.use_tsig(
            keyring=keyring,
            keyname=dns.name.from_text(self.key_name),
            algorithm=self._resolve_algorithm(),
        )

        # ``udp_with_fallback`` needs a literal IP address; resolve the
        # configured nameserver first if it is a hostname.
        target = await self._resolve_nameserver()

        # ``udp_with_fallback`` returns a ``(response, used_tcp)`` tuple.
        response, _used_tcp = await dns.asyncquery.udp_with_fallback(
            update,
            target,
            port=self.port,
            timeout=10,
        )

        import dns.rcode

        rcode = response.rcode()
        if rcode != dns.rcode.NOERROR:
            hint = self._rcode_hint(rcode)
            raise RuntimeError(
                f"RFC 2136 UPDATE failed: {dns.rcode.to_text(rcode)}"
                + (f" — {hint}" if hint else "")
            )

    @staticmethod
    def _rcode_hint(rcode) -> str:
        """Return an operator-friendly hint for common UPDATE failures."""
        import dns.rcode

        if rcode == dns.rcode.REFUSED:
            return (
                "the DNS server rejected the update. Check that dynamic "
                "updates are enabled for this zone and that the TSIG key's "
                "update security policy allows TXT records for "
                "_acme-challenge.<domain>."
            )
        if rcode == dns.rcode.NOTAUTH:
            return (
                "the server is not authoritative for the zone, or the TSIG "
                "key name/secret/algorithm is incorrect."
            )
        if rcode == dns.rcode.NOTZONE:
            return (
                "the record name is outside the target zone. Set an explicit "
                "zone in the provider configuration."
            )
        if rcode == dns.rcode.FORMERR:
            return "the server could not parse the update message (format error)."
        return ""

    async def create_txt_record(self, domain: str, name: str, value: str) -> None:
        import dns.update
        import dns.rdatatype

        zone = self._get_zone(name)
        update = dns.update.UpdateMessage(zone + ".")
        # add, not replace: other values on this name (the other challenge of
        # the same order, or another ACME client) must stay.
        update.add(name + ".", self.ttl, dns.rdatatype.TXT, f'"{value}"')
        await self._send_update(update)
        logger.info(f"RFC 2136 TXT record created: {name}")

    async def delete_txt_record(self, domain: str, name: str, value: str) -> None:
        import dns.update
        import dns.rdatatype

        zone = self._get_zone(name)
        update = dns.update.UpdateMessage(zone + ".")
        update.delete(name + ".", dns.rdatatype.TXT, f'"{value}"')
        # Deleting an RR that does not exist is a no-op (NOERROR), so any
        # error here is a real failure; let the caller report it.
        await self._send_update(update)
        logger.info(f"RFC 2136 TXT record deleted: {name}")


class TechnitiumDnsProvider(Rfc2136DnsProvider):
    """Technitium DNS Server — RFC 2136 dynamic update with TSIG key.

    Technitium supports RFC 2136 when a TSIG key is configured on the zone.
    This provider is a thin wrapper around :class:`Rfc2136DnsProvider` that
    documents the Technitium-specific setup steps and uses sensible defaults.

    Setup in Technitium DNS:
      1. Open the zone in the Technitium dashboard.
      2. Go to **Zone Options → TSIG Keys** and add a new TSIG key.
      3. Note the key name (e.g. ``certdax``) and the base64 secret.
      4. Under **Zone Options → Dynamic Updates**, allow updates from the
         CertDax server IP using the TSIG key you just created.
      5. Use the DNS server's IP (or hostname) as ``nameserver`` below.

    Credentials:
      ``nameserver``   IP or hostname of the Technitium DNS server.
      ``port``         UDP/TCP port (default 53).
      ``key_name``     TSIG key name configured in Technitium.
      ``key_secret``   Base64-encoded TSIG secret from Technitium.
      ``key_algorithm``TSIG algorithm (default ``hmac-sha256``).
      ``zone``         Optional. Derived automatically when omitted.
      ``ttl``          Optional TXT record TTL (default 60 s).
    """

    # No extra logic — the base class handles everything.
    # This subclass exists for a distinct provider_type ("technitium") so
    # operators can tell their providers apart in the dashboard.
    pass


def get_dns_provider(provider_type: str, credentials: dict) -> DnsProviderBase:
    if provider_type == "cloudflare":
        return CloudflareDnsProvider(api_token=credentials["api_token"])
    elif provider_type == "transip":
        return TransIPDnsProvider(
            login=credentials["login"], private_key=credentials["private_key"]
        )
    elif provider_type == "hetzner":
        return HetznerDnsProvider(api_token=credentials["api_token"])
    elif provider_type == "ionos":
        return IonosDnsProvider(api_key=credentials["api_key"])
    elif provider_type == "digitalocean":
        return DigitalOceanDnsProvider(api_token=credentials["api_token"])
    elif provider_type == "vultr":
        return VultrDnsProvider(api_key=credentials["api_key"])
    elif provider_type == "ovh":
        return OvhDnsProvider(
            endpoint=credentials.get("endpoint", "ovh-eu"),
            application_key=credentials["application_key"],
            application_secret=credentials["application_secret"],
            consumer_key=credentials["consumer_key"],
        )
    elif provider_type == "route53":
        return Route53DnsProvider(
            access_key_id=credentials["access_key_id"],
            secret_access_key=credentials["secret_access_key"],
        )
    elif provider_type == "gcloud":
        return GoogleCloudDnsProvider(
            project_id=credentials["project_id"],
            service_account_json=credentials["service_account_json"],
        )
    elif provider_type == "manual":
        return ManualDnsProvider()
    elif provider_type == "acmedns":
        return AcmeDnsProvider(
            api_base=credentials["api_base"],
            username=credentials["username"],
            password=credentials["password"],
            subdomain=credentials.get("subdomain", ""),
        )
    elif provider_type == "technitium":
        return TechnitiumDnsProvider(
            nameserver=credentials["nameserver"],
            key_name=credentials["key_name"],
            key_secret=credentials["key_secret"],
            key_algorithm=credentials.get("key_algorithm", "hmac-sha256"),
            port=int(credentials.get("port", 53)),
            zone=credentials.get("zone", ""),
            ttl=int(credentials.get("ttl", 60)),
        )
    elif provider_type == "rfc2136":
        return Rfc2136DnsProvider(
            nameserver=credentials["nameserver"],
            key_name=credentials["key_name"],
            key_secret=credentials["key_secret"],
            key_algorithm=credentials.get("key_algorithm", "hmac-sha256"),
            port=int(credentials.get("port", 53)),
            zone=credentials.get("zone", ""),
            ttl=int(credentials.get("ttl", 60)),
        )
    else:
        raise ValueError(f"Unsupported DNS provider type: {provider_type}")
