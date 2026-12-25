"""The privacy pass (owner, 2026-11-14): contact details and account numbers never reach a model.

Every model call goes through ``PrivateModel`` (``model.py``): emails, phone numbers, IBANs, card numbers and
Spanish DNI/NIE numbers (``detect.py``) become placeholders such as ``⟦email 1⟧`` (``mask.py``), and the model's
text and tool-call arguments get the real values back, so the person reads them and the tools act on them.
"""
