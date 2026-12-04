# Intermediate certificates for hosts that leave them out

Some publishers' servers send their own certificate without the intermediate certificate that signed it.
Browsers fetch the missing one from the address written in the server's certificate; Python does not, and the
download fails with "unable to get local issuer certificate". `framework.MISSING_INTERMEDIATE` adds the file
below to the trust store for that host only. Verification stays on, and every other host uses certifi alone.

| Host | File | Subject | Issuer (in certifi) | SHA-256 fingerprint | Valid to |
|---|---|---|---|---|---|
| gsia.gov.af (port 8443) | certum-dv-tls-g2-r39-ca.pem | Certum DV TLS G2 R39 CA | Certum Trusted Root CA | 83:C0:A5:A7:68:44:C8:40:DF:AF:82:0F:FD:02:AD:F6:57:3A:26:82:3E:F6:AF:75:8A:33:84:A0:AC:04:40:83 | 5 Jun 2039 |

Taken on 3 Dec 2026 from the address in the server certificate's "CA Issuers" field
(http://certumdvtlsg2r39ca.repository.certum.pl/certumdvtlsg2r39ca.cer) and checked with
`openssl verify -CAfile <certifi> -untrusted <this file> <server certificate>` (OK).
Remove a row when the host sends its full chain again.
