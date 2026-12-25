"""Shared constants — ports, directories, limits, status strings.

No magic numbers in the rest of the codebase: anything that would otherwise
be a hardcoded literal (a port, a timeout, a size cap) lives here instead.
The values live in small domain modules and every name is re-exported here,
so ``from roost.constants import X`` works for any of them.
"""

from __future__ import annotations

from roost.constants.core import *  # noqa: F401,F403
from roost.constants.talk import *  # noqa: F401,F403
from roost.constants.bots import *  # noqa: F401,F403
from roost.constants.records import *  # noqa: F401,F403
from roost.constants.chat import *  # noqa: F401,F403
from roost.constants.approvals import *  # noqa: F401,F403
from roost.constants.computers import *  # noqa: F401,F403
from roost.constants.routines import *  # noqa: F401,F403
from roost.constants.computer_use import *  # noqa: F401,F403
from roost.constants.tools import *  # noqa: F401,F403
from roost.constants.media import *  # noqa: F401,F403
from roost.constants.certificates import *  # noqa: F401,F403
from roost.constants.door import *  # noqa: F401,F403
from roost.constants.google import *  # noqa: F401,F403

__all__ = sorted(name for name in dir() if name.isupper())
