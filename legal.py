import json
from pathlib import Path

DATA = json.loads(Path(__file__).with_name("legal.json").read_text(encoding="utf-8"))
META = DATA["meta"]
SCENARIOS = DATA["scenarios"]
BY_ID = {s["id"]: s for s in SCENARIOS}

# Переводы создаёт translate_legal.py (legal_kk.json, legal_en.json). Если файла нет, показываем русский текст.
TR: dict[str, dict] = {}
for _lang in ("kk", "en"):
    _p = Path(__file__).with_name(f"legal_{_lang}.json")
    if _p.exists():
        TR[_lang] = json.loads(_p.read_text(encoding="utf-8"))

AI_NOTE = {
    "kk": "🤖 Аударманы жасанды интеллект жасады. Маңызды жағдайда заңгерге жүгін.",
    "en": "🤖 AI translation. In an important case, consult a lawyer.",
}

HEAD = {
    "ru": {
        "steps": "✅ Что делать:",
        "contacts": "📞 Куда обращаться:",
        "norms": "📖 Нормы (сверь с актуальной редакцией на adilet.zan.kz):",
        "note": "ℹ️ Справочная информация, не юридическая консультация. База обновлена {date}.",
        "fallback": None,
    },
    "kk": {
        "steps": "✅ Не істеу керек:",
        "contacts": "📞 Қайда жүгіну керек:",
        "norms": "📖 Нормалар (adilet.zan.kz сайтындағы өзекті редакциямен салыстыр):",
        "note": "ℹ️ Анықтамалық ақпарат, заңгерлік кеңес емес. База жаңартылған: {date}.",
        "fallback": "(Толық нұсқа әзірге орыс тілінде / Полная версия пока на русском)",
    },
    "en": {
        "steps": "✅ What to do:",
        "contacts": "📞 Where to turn:",
        "norms": "📖 Legal norms (check the current version on adilet.zan.kz):",
        "note": "ℹ️ Reference information, not legal advice. Database updated {date}.",
        "fallback": "(Full English version is coming soon; the details below are in Russian)",
    },
}


def title(s: dict, lang: str = "ru") -> str:
    return s.get("title_" + lang) or s["title"] if lang != "ru" else s["title"]


def format_scenario(s: dict, lang: str = "ru") -> str:
    h = HEAD.get(lang, HEAD["ru"])
    tr = TR.get(lang, {}).get(s["id"]) or {}
    g = lambda key: tr.get(key) or s.get(key)
    lines = [f"⚖️ {title(s, lang)}", ""]
    if tr:
        lines += [AI_NOTE[lang], ""]
    elif h["fallback"]:
        lines += [h["fallback"], ""]
    lines += [g("summary"), "", h["steps"]]
    for i, step in enumerate(g("steps"), 1):
        lines.append(f"{i}. {step}")
    if g("contacts"):
        lines += ["", h["contacts"]] + [f"• {c}" for c in g("contacts")]
    if g("norms"):
        lines += ["", h["norms"]] + [f"• {n}" for n in g("norms")]
    if g("warning"):
        lines += ["", f"⚠️ {g('warning')}"]
    lines += ["", h["note"].format(date=META["updated"])]
    return "\n".join(lines)[:4000]


def retrieve(text: str, k: int = 2) -> list[dict]:
    """Простой поиск по ключевым словам: сколько ключей сценария встретилось в вопросе."""
    t = text.lower().replace("ё", "е")
    scored = []
    for s in SCENARIOS:
        score = sum(1 for kw in s["keywords"] if kw.lower().replace("ё", "е") in t)
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:k]]


def context_for(items: list[dict]) -> str:
    blocks = []
    for s in items:
        parts = [f"СЦЕНАРИЙ: {s['title']}", s["summary"], "Шаги:"]
        parts += [f"{i}. {st}" for i, st in enumerate(s["steps"], 1)]
        if s.get("contacts"):
            parts.append("Контакты: " + "; ".join(s["contacts"]))
        if s.get("norms"):
            parts.append("Нормы: " + "; ".join(s["norms"]))
        if s.get("warning"):
            parts.append("Важно: " + s["warning"])
        blocks.append("\n".join(parts))
    return "\n\n".join(blocks)
