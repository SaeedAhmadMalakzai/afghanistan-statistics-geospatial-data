"""A host that leaves out its intermediate certificate is verified with the kept copy, and only that host (pure)."""
from __future__ import annotations

import ssl

import certifi

from naqsha.ingest import framework as fw


def _cn(name: tuple) -> str:
    return dict(pair[0] for pair in name).get("commonName", "")   # a few roots have no common name


def test_only_the_listed_host_gets_the_kept_intermediate_and_verification_stays_on():
    assert fw._verify("https://example.org/data.csv") is True and fw._verify(None) is True
    context = fw._verify("https://gsia.gov.af:8443/wp-content/uploads/2023/01/file.xlsx")
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert "Certum DV TLS G2 R39 CA" in {_cn(c["subject"]) for c in context.get_ca_certs()}


def test_the_kept_intermediate_is_signed_by_a_root_that_certifi_already_trusts():
    kept = ssl.create_default_context(cafile=str(fw.CERTS / fw.MISSING_INTERMEDIATE["gsia.gov.af"])).get_ca_certs()
    roots = {_cn(c["subject"]) for c in ssl.create_default_context(cafile=certifi.where()).get_ca_certs()}
    assert [(_cn(c["subject"]), _cn(c["issuer"])) for c in kept] == [("Certum DV TLS G2 R39 CA", "Certum Trusted Root CA")]
    assert "Certum Trusted Root CA" in roots
