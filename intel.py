"""Извлечение номеров, карт, ссылок и @username из текста для общей базы жалоб."""
import re

SOCIAL = {"t.me", "telegram.me", "instagram.com", "wa.me", "vk.com", "facebook.com", "tiktok.com"}
PROTECTED = (
    "kaspi.kz", "egov.kz", "gov.kz", "halykbank.kz", "halyk.kz", "jusan.kz", "ffin.kz",
    "freedombank.kz", "forte.kz", "post.kz", "olx.kz", "google.com", "youtube.com",
    "telegram.org", "whatsapp.com", "wikipedia.org", "microsoft.com", "apple.com",
)

PHONE_RE = re.compile(r"(?<!\d)(?:\+?7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)")
CARD_RE = re.compile(r"(?<!\d)(?:\d[ \-]?){15}\d(?!\d)")
URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s<>\"']+|"
    r"\b[\w-]+(?:\.[\w-]+)*\.(?:kz|com|ru|org|net|info|xyz|top|click|online|site|link|cc|me|ly|app|icu|live|shop)\b(?:/[^\s<>\"']*)?",
    re.I,
)
USER_RE = re.compile(r"(?<![\w.@/])@([A-Za-z][A-Za-z0-9_]{4,31})\b")


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def extract(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def add(kind: str, value: str):
        item = (kind, value)
        if value and item not in found:
            found.append(item)

    for raw in CARD_RE.findall(text):
        d = re.sub(r"\D", "", raw)
        if len(d) == 16 and _luhn(d):
            add("card", d)

    for raw in PHONE_RE.findall(text):
        d = re.sub(r"\D", "", raw)
        if len(d) == 11 and d[0] in "78":
            d = d[1:]
        if len(d) == 10 and not d.startswith("800"):
            add("phone", "+7" + d)

    for mt in URL_RE.finditer(text):
        if mt.start() > 0 and text[mt.start() - 1] == "@":
            continue  # это часть e-mail
        raw = mt.group(0).rstrip(".,;:!?)»\"'")
        u = re.sub(r"^https?://", "", raw.lower())
        host, _, path = u.partition("/")
        host = host.split("?")[0].split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        if "." not in host:
            continue
        if host in SOCIAL:
            seg = path.split("?")[0].split("/")[0].lstrip("@")
            if seg and re.fullmatch(r"[a-z0-9_.]{3,64}", seg):
                add("user", "@" + seg)
            continue
        add("url", host)

    for name in USER_RE.findall(text):
        add("user", "@" + name.lower())

    return found[:8]


def is_protected(kind: str, value: str) -> bool:
    if kind != "url":
        return False
    return any(value == d or value.endswith("." + d) for d in PROTECTED)


def display(kind: str, value: str) -> str:
    if kind == "card":
        return "💳 •••• " + value[-4:]
    if kind == "phone":
        return "📞 " + value
    if kind == "url":
        return "🔗 " + value
    return "👤 " + value
