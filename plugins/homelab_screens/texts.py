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

# what a screen says in the studio when something is missing, for `install.sh check`
REASONS_PT = {
    "set the Uptime Kuma address": "preencha o endereço do Uptime Kuma",
    "the Uptime Kuma status page has no monitors": "a página de status do Uptime Kuma não tem monitores",
    "the Uptime Kuma status page has no monitor named": "a página de status do Uptime Kuma não tem o monitor",
    "set the address and the API key": "preencha o endereço e a chave de API",
    "set the address, the user and the password": "preencha o endereço, o usuário e a senha",
    "the API key was refused": "a chave de API foi recusada",
    "the user or the password was refused": "o usuário ou a senha foram recusados",
    "it now needs an API token (error": "agora precisa de um token de API (erro",
    "access refused (error": "acesso recusado (erro",
    "not found (error": "não encontrado (erro",
    "it answered with error": "respondeu com o erro",
    "it did not answer in time": "não respondeu a tempo",
    "the address is not valid, it must start with http:// or https://": "o endereço não é válido, precisa começar com "
    "http:// ou https://",
    "could not connect": "não consegui conectar",
    "the answer is not what was expected, check the address": "a resposta não é a esperada, confira o endereço",
    "no result in the last 26 hours": "nenhum resultado nas últimas 26 horas",
    "it sends no disks, see Disk health in the README": "não envia os discos, veja Saúde dos discos no README",
    "it does not say when the last backup was, see Backups in the README": "não diz quando foi o último backup, veja "
    "Backups no README",
    "does not exist": "não existe",
    "the file has no numbers": "o arquivo não tem números",
    "DeskDot is not allowed to read the file": "o DeskDot não tem permissão para ler o arquivo",
    "the file is not JSON": "o arquivo não é JSON",
    "no data yet": "ainda sem dados",
    " days": " dias",
}


def in_portuguese(line: str) -> str:
    for english, portuguese in REASONS_PT.items():
        line = line.replace(english, portuguese)
    return line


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
