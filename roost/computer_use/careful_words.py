"""Words that keep a button Roost can't read on your card (owner, 2026-12-24).

A button of the class ``unknown`` may be judged by the routine reviewer, and a late Yes may look for it again. Not when
its name, its icon or its dialog speaks of money, deleting, an account or ringing someone: ``commit_class`` reads short
action labels, so "Withdraw funds", "Clear chat" or a bare phone icon can come out ``unknown``. The lists are wide on
purpose: a word too many only means a card."""

from __future__ import annotations

from roost.computer_use.commit_words import names_danger, normalise
from roost.computer_use.models import PageTarget

MONEY_WORDS: tuple[str, ...] = (
    "withdraw", "withdrawal", "transfer", "release", "deposit", "refund", "payout", "payment", "pay", "fund", "funds",
    "trial", "invest", "tip", "donate", "charge", "billing", "balance", "card", "wallet", "escrow",
    "retirar", "transferir", "transferencia", "liberar", "deposito", "depositar", "reembolso", "reembolsar", "fondos",
    "prueba gratuita", "prueba gratis", "invertir", "propina", "cobrar", "saldo", "tarjeta", "pago",
)
DELETE_WORDS: tuple[str, ...] = (
    "delete", "remove", "erase", "trash", "bin", "clear", "wipe", "destroy", "discard", "cancel", "terminate", "revoke",
    "block", "ban", "report", "leave", "end contract", "end call", "unsubscribe",
    "eliminar", "borrar", "quitar", "papelera", "vaciar", "limpiar", "descartar", "cancelar", "revocar", "bloquear",
    "denunciar", "reportar", "abandonar",
)
ACCOUNT_WORDS: tuple[str, ...] = (
    "account", "accounts", "password", "passcode", "passkey", "logout", "log out", "signout", "sign out", "deactivate",
    "2fa", "two factor", "cuenta", "cuentas", "contrasena", "clave", "cerrar sesion", "desactivar",
)
RING_WORDS: tuple[str, ...] = (
    "call", "dial", "ring", "facetime", "videocall", "videocam", "phone", "telephone", "video call", "video chat",
    "start video", "join video", "join meeting", "huddle",
    "llamar", "llamada", "videollamada", "videollamar", "telefono", "videochat",
)
_CAREFUL = tuple(dict.fromkeys(normalise(word) for words in (MONEY_WORDS, DELETE_WORDS, ACCOUNT_WORDS, RING_WORDS)
                               for word in words))


def needs_your_card(target: PageTarget) -> bool:
    """Its name, its icon or its dialog says money, deleting, an account or a call ("Yes" in "Clear chat?")."""
    texts = (target.text, target.visible_text, target.in_dialog)
    return any(names_danger(text) or _says(normalise(text)) for text in texts if text)


def _says(text: str) -> bool:
    return any(f" {word} " in f" {text} " for word in _CAREFUL)
