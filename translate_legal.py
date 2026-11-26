"""Переводит юридическую базу и схемы на казахский и английский через Gemini.

Запуск (один раз, нужен интернет и LLM_API_KEY в .env):
    python translate_legal.py kk
    python translate_legal.py en
    python translate_legal.py kk en

Создаст legal_kk.json / legal_en.json и schemes_kk.json / schemes_en.json.
ПЕРЕВОД ДЕЛАЕТ ИИ: файлы обязательно вычитать носителю языка и юристу, потом можно править руками.
Если файла нет, бот показывает русский текст.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()
BASE = Path(__file__).parent
KEY = os.getenv("LLM_API_KEY", "")
MODEL = os.getenv("LLM_MODEL", "gemini-3.6-flash")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
LANGS = {"kk": "Kazakh (Cyrillic script)", "en": "English"}
ARTICLE = {
    "kk": "ҚР ҚК 232-1-бабы (Қазақстан Республикасының Қылмыстық кодексі)",
    "en": "Art. 232-1 of the Criminal Code of Kazakhstan",
}


async def translate(client: httpx.AsyncClient, obj, lang: str):
    prompt = (
        f"Translate all string values of this JSON from Russian to {LANGS[lang]}. "
        "Keep the JSON structure and keys exactly the same. Use simple, clear language for students. "
        "Do NOT change or invent anything: keep all numbers, phone numbers, short bank numbers, URLs, "
        "dates and brand names (Kaspi, Halyk, Jusan, Forte, Freedom, Telegram, eGov, OLX, Krisha, AnyDesk) unchanged. "
        f"Translate legal article references into the local form, for example 'ст. 232-1 УК РК' becomes '{ARTICLE[lang]}'. "
        "Output only valid JSON.\n\n" + json.dumps(obj, ensure_ascii=False)
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json", "maxOutputTokens": 8000},
    }
    for attempt in range(4):
        try:
            r = await client.post(URL, json=payload, headers={"x-goog-api-key": KEY}, timeout=120)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except Exception as e:
            print(f"  повтор {attempt + 1}: {e}")
            await asyncio.sleep(5 * (attempt + 1))
    raise SystemExit("Не удалось перевести, попробуй позже")


async def main(langs: list[str]):
    if not KEY:
        raise SystemExit("Нет LLM_API_KEY в .env")
    legal = json.loads((BASE / "legal.json").read_text(encoding="utf-8"))
    schemes = json.loads((BASE / "schemes.json").read_text(encoding="utf-8"))
    async with httpx.AsyncClient() as client:
        for lang in langs:
            print(f"== {lang}: юридические сценарии")
            out = {}
            for sc in legal["scenarios"]:
                part = {k: sc[k] for k in ("summary", "steps", "contacts", "norms", "warning") if k in sc}
                out[sc["id"]] = await translate(client, part, lang)
                print("  ", sc["id"], "готово")
            (BASE / f"legal_{lang}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

            print(f"== {lang}: схемы мошенничества")
            src = [{"name": s["name"], "description": s["description"], "signs": s["signs"]} for s in schemes]
            tr = await translate(client, src, lang)
            (BASE / f"schemes_{lang}.json").write_text(json.dumps(tr, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Готово. Вычитай файлы legal_*.json и schemes_*.json перед показом жюри.")


if __name__ == "__main__":
    wanted = [a for a in sys.argv[1:] if a in LANGS] or ["kk"]
    asyncio.run(main(wanted))
