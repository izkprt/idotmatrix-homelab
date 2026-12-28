"""Homelab screens for DeskDot (iDotMatrix 32x32).

  services.py  Homelab Status, Homelab Internet
  servers.py   Homelab Host, Homelab Two Hosts, Homelab Disks, Homelab Backups, Homelab Anomaly
  clock.py     Homelab Clock, Homelab Weather
  apps.py      Homelab Downloads, Homelab Watching, Homelab New Media, Homelab AdGuard

They build on base.py (how a screen reads its data), draw.py, texts.py, rules.py and providers.py. check.py says what is
wrong, for `install.sh check`.
"""

from deskdot import providers as deskdot_providers

__version__ = "1.5.1"  # the same as in install.sh; providers.py looks for a newer one

from . import apps, clock, servers, services  # noqa: F401  # registers the screens
from .providers import ALL

# DeskDot loads plugins before it builds its providers
_ours = {p.name for p in ALL}
deskdot_providers.ALL = (*(p for p in deskdot_providers.ALL if p.name not in _ours), *ALL)
