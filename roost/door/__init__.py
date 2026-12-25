"""The door: Roost's own CA, phone certificates and the list of phones that may come in.

This package imports nothing: ``roost.config`` reads ``roost.door.paths``, and a process without
``cryptography`` (the voice service) must still start. Import the submodule you need.
"""
