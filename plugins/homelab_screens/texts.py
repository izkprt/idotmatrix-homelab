"""The words on the panel, in each language. Its fonts are ASCII only."""

from __future__ import annotations

import unicodedata

TEXT = {
    "en": {
        "services": "SERVER", "net": "INTERNET", "downloads": "TORRENT", "watching": "WATCHING", "library": "NEW",
        "backups": "BACKUP", "adguard": "ADGUARD", "disk": "DSK",
        "ok": "ALL OK", "warn": "CHECK", "down": "DOWN", "many": "DOWN", "failed": "FAIL", "gone": "LOST",
        "never": "NONE", "idle": "IDLE", "nothing": "NOTHING", "movie": "MOVIE", "episodes": "{} EP", "ago": "{} AGO",
        "nodata": "NO DATA", "setup": "SET URL", "missing": "NOT FND", "key": "SET KEY", "badkey": "BAD KEY",
        "badlogin": "LOGIN X", "maint": "MAINT", "new": "NEW",
    },
    "pt": {
        "services": "SERVIDOR", "net": "INTERNET", "downloads": "BAIXANDO", "watching": "VENDO", "library": "NOVO",
        "backups": "BACKUP", "adguard": "ADGUARD", "disk": "HD",
        "ok": "TUDO OK", "warn": "ATENCAO", "down": "CAIU", "many": "FORA", "failed": "ERRO", "gone": "FORA",
        "never": "NADA", "idle": "NADA", "nothing": "NADA", "movie": "FILME", "episodes": "{} EP", "ago": "HA {}",
        "nodata": "S/ DADO", "setup": "POR URL", "missing": "NAO TEM", "key": "S/ CHAVE", "badkey": "CHAVE X",
        "badlogin": "SENHA X", "maint": "MANUT", "new": "NOVA",
    },
}  # fmt: skip

DAYS = {
    "en": ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"),
    "pt": ("SEG", "TER", "QUA", "QUI", "SEX", "SAB", "DOM"),
}
CONDITIONS_PT = {
    "CLEAR": "LIMPO", "FAIR": "LIMPO", "PARTLY": "PARCIAL", "CLOUDY": "NUBLADO", "FOG": "NEBLINA",
    "DRIZZLE": "GAROA", "ICY": "GELO", "RAIN": "CHUVA", "HEAVY": "FORTE", "SNOW": "NEVE",
    "SHOWER": "PANCADA", "STORM": "RAIOS",
}  # fmt: skip


def short_names(names: list[str], room: int) -> list[str]:
    """Cut to fit. The last letter stays if it is a number, or if two would look the same: PVE1 becomes PV1."""
    cut = [name[:room] for name in names]
    return [
        n[: room - 1] + n[-1] if n != c and (n[-1].isdigit() or cut.count(c) > 1) else c
        for n, c in zip(names, cut, strict=True)
    ]


def plain(text: str) -> str:
    """The panel fonts are ASCII only: drop accents."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper().strip()
