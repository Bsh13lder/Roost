"""Vault: certificates (owner, 2026-12-03; docs/plans/2026-12-03-roost-vault-certificates.md)."""

from __future__ import annotations

from typing import Final

VAULT_CERT_FILE_MAX_BYTES: Final = 65536          # a .p12/.pfx file (an FNMT one is a few KB)
VAULT_CERTS_MAX: Final = 20                       # certificates one user keeps
VAULT_CERT_SITES_MAX: Final = 10                  # Use on sites per certificate
VAULT_CERT_LABEL_MAX_CHARS: Final = 80
VAULT_CERT_PASSWORD_MAX_CHARS: Final = 256        # the file's own password, used once and never stored
VAULT_CERT_INSTALL_MAX_MIN: Final = 30            # an install is removed at the latest this long after Yes
VAULT_CERT_ONE_TIME_PASSWORD_BYTES: Final = 24    # the re-packed file's fresh password (token_urlsafe)
CERT_NSS_NICKNAME: Final = "roost"                # the nickname pk12util gives the imported key and certificate
CERT_KEEPER_TIMEOUT_S: Final = 30.0               # one roost-cert call inside the computer
CERT_ROW_MAX_CHARS: Final = 2700                  # a card row: a label and holder, or every Use on site joined
