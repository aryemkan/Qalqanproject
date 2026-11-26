"""Модуль «Безопасный кампус»: анонимные обращения в боте, уведомления охране, SOS с устройств."""
import json
import logging
import os
from pathlib import Path

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

import db
import features

load_dotenv()

log = logging.getLogger("qalqan.campus")
router = Router()

BASE = Path(__file__).parent
CAMPUS = json.loads((BASE / "campus.json").read_text(encoding="utf-8"))
PLACES = {p["id"]: p for p in CAMPUS["places"]}
KINDS = ["dark", "broken", "bully", "theft", "other"]
KIND_RU = {
    "dark": "Тёмное или опасное место",
    "broken": "Поломка или повреждение",
    "bully": "Буллинг, травля, угрозы",
    "theft": "Кража или подозрительный человек",
    "other": "Другое",
    "sos": "SOS-кнопка",
}
SECURITY_CHAT = os.getenv("SECURITY_CHAT_ID", "").strip()
_bot = None
_inc: dict[int, dict] = {}


def set_bot(bot):
    global _bot
    _bot = bot


STR = {
    "ru": {
        "intro": (
            "🏫 Безопасный кампус\n\n"
            "Сообщи о небезопасном месте: тёмный коридор, сломанный замок, буллинг, подозрительный человек.\n"
            "Обращение анонимное: администрация не видит, кто его отправил (для защиты от спама хранится только обезличенный код). "
            "Не присылай фото людей и документов.\n\n"
            "Если опасность прямо сейчас: 112 или 102.\n\n"
            "Что случилось?"
        ),
        "t_dark": "🌑 Тёмное или опасное место",
        "t_broken": "🔧 Поломка или повреждение",
        "t_bully": "🗣 Буллинг, травля, угрозы",
        "t_theft": "🎒 Кража или подозрительный человек",
        "t_other": "📝 Другое",
        "pick_place": "Где это? Выбери место или отправь геометку (📎 → Геопозиция). Можно просто написать словами.",
        "no_place": "⏭ Не указывать место",
        "ask_details": "Опиши коротко, что случилось, или пришли фото. Можно отправить и без описания.",
        "send": "✅ Отправить без описания",
        "thanks": "✅ Спасибо! Обращение №{n} принято анонимно. Оно поможет сделать кампус безопаснее.",
        "danger": "Если тебе или кому-то грозит опасность прямо сейчас, звони 112 или 102.",
        "limit": "Слишком много обращений за сутки. Попробуй завтра, а при опасности звони 112.",
        "stale": "Сессия истекла. Нажми «🏫 Кампус» ещё раз.",
        "geo": "геопозиция",
    },
    "kk": {
        "intro": (
            "🏫 Қауіпсіз кампус\n\n"
            "Қауіпті жер туралы хабарла: қараңғы дәліз, сынған құлып, буллинг, күдікті адам.\n"
            "Өтініш анонимді: әкімшілік оны кім жібергенін көрмейді (спамнан қорғау үшін тек иесіздендірілген код сақталады). "
            "Адамдардың фотосын және құжаттарды жібермеңіз.\n\n"
            "Қауіп дәл қазір болса: 112 немесе 102.\n\n"
            "Не болды?"
        ),
        "t_dark": "🌑 Қараңғы немесе қауіпті жер",
        "t_broken": "🔧 Бұзылу немесе зақым",
        "t_bully": "🗣 Буллинг, қорлау, қорқыту",
        "t_theft": "🎒 Ұрлық немесе күдікті адам",
        "t_other": "📝 Басқа",
        "pick_place": "Бұл қайда? Орынды таңда немесе геотег жібер (📎 → Геопозиция). Сөзбен жазуға да болады.",
        "no_place": "⏭ Орынды көрсетпеу",
        "ask_details": "Не болғанын қысқаша сипатта немесе фото жібер. Сипаттамасыз да жіберуге болады.",
        "send": "✅ Сипаттамасыз жіберу",
        "thanks": "✅ Рақмет! №{n} өтініш анонимді түрде қабылданды. Ол кампусты қауіпсіз етуге көмектеседі.",
        "danger": "Саған немесе басқа біреуге дәл қазір қауіп төніп тұрса, 112 немесе 102 нөміріне қоңырау шал.",
        "limit": "Тәулігіне өтініш саны тым көп. Ертең қайталап көр, қауіп болса 112-ге қоңырау шал.",
        "stale": "Сессия аяқталды. «🏫 Кампус» батырмасын қайта бас.",
        "geo": "геопозиция",
    },
    "en": {
        "intro": (
            "🏫 Safe campus\n\n"
            "Report an unsafe place: a dark corridor, a broken lock, bullying, a suspicious person.\n"
            "Reports are anonymous: the administration can't see who sent it (only an anonymised code is kept to prevent spam). "
            "Don't send photos of people or documents.\n\n"
            "If there is danger right now: call 112 or 102.\n\n"
            "What happened?"
        ),
        "t_dark": "🌑 Dark or unsafe place",
        "t_broken": "🔧 Breakage or damage",
        "t_bully": "🗣 Bullying, harassment, threats",
        "t_theft": "🎒 Theft or suspicious person",
        "t_other": "📝 Other",
        "pick_place": "Where is it? Pick a place or send a location (📎 → Location). You can also just type it.",
        "no_place": "⏭ Don't specify a place",
        "ask_details": "Briefly describe what happened, or send a photo. You can also send without a description.",
        "send": "✅ Send without description",
        "thanks": "✅ Thank you! Report #{n} was received anonymously. It helps make the campus safer.",
        "danger": "If you or someone else is in danger right now, call 112 or 102.",
        "limit": "Too many reports in 24 hours. Try again tomorrow, and call 112 if you're in danger.",
        "stale": "Session expired. Tap \"🏫 Campus\" again.",
        "geo": "location",
    },
}


def _s(lang: str) -> dict:
    return STR.get(lang, STR["ru"])


def _lang(user) -> str:
    return features.D["lang_of"](user)


def _menu(lang: str):
    return features.D["menu"](lang)


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _pname(p: dict, lang: str) -> str:
    return p["name"].get(lang) or p["name"]["ru"]


# ---------------------------------------------------------------- уведомление охраны
async def notify_security(iid, kind, place, text, lat=None, lon=None, photo=None, sos=False):
    if _bot is None:
        return
    raw = [SECURITY_CHAT] if SECURITY_CHAT else sorted(features.D.get("admin_ids", []))
    head = ("🆘 SOS" if sos else "🏫 Новое обращение") + f" №{iid}\nТип: {KIND_RU.get(kind, kind)}\nМесто: {place or 'не указано'}"
    if text:
        head += f"\n\n{text}"
    for target in raw:
        try:
            chat = int(target)
            if photo:
                await _bot.send_photo(chat, photo, caption=head[:1000])
            else:
                await _bot.send_message(chat, head)
            if lat is not None and lon is not None:
                await _bot.send_location(chat, lat, lon)
        except (TelegramAPIError, ValueError):
            log.exception("Не удалось отправить уведомление охране (%s)", target)


# ---------------------------------------------------------------- сценарий в боте
@router.message(F.text, features._is("campus"))
async def campus_menu(m: Message):
    uid, lang = m.from_user.id, _lang(m.from_user)
    features.clear_mode(uid)
    _inc.pop(uid, None)
    kb = InlineKeyboardMarkup(inline_keyboard=[[_b(_s(lang)[f"t_{k}"], f"ci:k:{k}")] for k in KINDS])
    await m.answer(_s(lang)["intro"], reply_markup=kb)


def _places_kb(lang: str) -> InlineKeyboardMarkup:
    rows, row = [], []
    for pid, p in PLACES.items():
        row.append(_b(_pname(p, lang), f"ci:p:{pid}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([_b(_s(lang)["no_place"], "ci:p:none")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _ask_details(msg: Message, uid: int, lang: str):
    _inc[uid]["step"] = "details"
    features.set_mode(uid, "incident")
    kb = InlineKeyboardMarkup(inline_keyboard=[[_b(_s(lang)["send"], "ci:send")]])
    await msg.answer(_s(lang)["ask_details"], reply_markup=kb)


@router.callback_query(F.data.startswith("ci:"))
async def campus_cb(c: CallbackQuery):
    uid, lang = c.from_user.id, _lang(c.from_user)
    parts = c.data.split(":")
    act = parts[1]

    if act == "k":
        kind = parts[2] if len(parts) > 2 else ""
        if kind not in KINDS:
            await c.answer()
            return
        _inc[uid] = {"kind": kind, "place": None, "lat": None, "lon": None, "step": "place"}
        features.set_mode(uid, "incident")
        await c.message.answer(_s(lang)["pick_place"], reply_markup=_places_kb(lang))
        await c.answer()
        return

    st = _inc.get(uid)
    if not st or features.peek_mode(uid) != "incident":
        await c.answer(_s(lang)["stale"], show_alert=True)
        return

    if act == "p":
        pid = parts[2] if len(parts) > 2 else "none"
        p = PLACES.get(pid)
        if p:
            st["place"], st["lat"], st["lon"] = p["name"]["ru"], p.get("lat"), p.get("lon")
        await _ask_details(c.message, uid, lang)
    elif act == "send":
        await _finalize(c.message, uid, lang, text="", photo=None)
    await c.answer()


def _step(m: Message, *steps: str) -> bool:
    uid = m.from_user.id
    return features.peek_mode(uid) == "incident" and _inc.get(uid, {}).get("step") in steps


def _at_place_or_details(m: Message) -> bool:
    return _step(m, "place", "details")


def _text_in_incident(m: Message) -> bool:
    t = m.text or ""
    return not t.startswith("/") and t not in features._all_labels and _step(m, "place", "details")


@router.message(F.location, _at_place_or_details)
async def got_location(m: Message):
    uid, lang = m.from_user.id, _lang(m.from_user)
    st = _inc[uid]
    st["lat"], st["lon"] = m.location.latitude, m.location.longitude
    st["place"] = st.get("place") or _s("ru")["geo"]
    await _ask_details(m, uid, lang)


@router.message(F.photo, _at_place_or_details)
async def got_photo(m: Message):
    uid, lang = m.from_user.id, _lang(m.from_user)
    await _finalize(m, uid, lang, text=(m.caption or "")[:500], photo=m.photo[-1].file_id)


@router.message(F.text, _text_in_incident)
async def got_text(m: Message):
    uid, lang = m.from_user.id, _lang(m.from_user)
    st = _inc[uid]
    if st["step"] == "place":
        st["place"] = m.text.strip()[:100]  # место описано словами
        await _ask_details(m, uid, lang)
    else:
        await _finalize(m, uid, lang, text=m.text.strip()[:500], photo=None)


async def _finalize(msg: Message, uid: int, lang: str, text: str, photo):
    st = _inc.pop(uid, None)
    features.clear_mode(uid)
    if not st:
        await msg.answer(_s(lang)["stale"], reply_markup=_menu(lang))
        return
    iid = db.add_incident(st["kind"], st["place"] or "", st["lat"], st["lon"], text, photo, "bot", uid=uid)
    if iid is None:
        await msg.answer(_s(lang)["limit"], reply_markup=_menu(lang))
        return
    await notify_security(iid, st["kind"], st["place"], text, st["lat"], st["lon"], photo)
    extra = "\n\n" + _s(lang)["danger"] if st["kind"] in ("bully", "theft") else ""
    await msg.answer(_s(lang)["thanks"].format(n=iid) + extra, reply_markup=_menu(lang))


# ---------------------------------------------------------------- команды админа
def _fmt(r: dict) -> str:
    import time

    when = time.strftime("%d.%m %H:%M", time.localtime(r["ts"]))
    return f"#{r['id']} [{r['status']}] {KIND_RU.get(r['kind'], r['kind'])} — {r['place'] or 'место не указано'} ({when})"


@router.message(Command("incidents"))
async def incidents_cmd(m: Message):
    if not features.is_admin(m.from_user.id):
        return
    rows = db.list_incidents(limit=10)
    if not rows:
        await m.answer("Обращений пока нет.")
        return
    await m.answer("Последние обращения:\n\n" + "\n".join(_fmt(r) for r in rows) + "\n\nПодробнее: /incident N\nСтатус: /resolve N, /work N, /hide N")


def _arg_id(m: Message):
    parts = (m.text or "").split()
    return int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None


@router.message(Command("incident"))
async def incident_cmd(m: Message):
    if not features.is_admin(m.from_user.id):
        return
    iid = _arg_id(m)
    r = db.get_incident(iid) if iid else None
    if not r:
        await m.answer("Использование: /incident N")
        return
    text = _fmt(r) + (f"\n\n{r['text']}" if r["text"] else "")
    if r["photo"]:
        await m.answer_photo(r["photo"], caption=text[:1000])
    else:
        await m.answer(text)
    if r["lat"] is not None and r["lon"] is not None:
        await m.answer_location(r["lat"], r["lon"])


def _status_cmd(status: str, label: str):
    async def handler(m: Message):
        if not features.is_admin(m.from_user.id):
            return
        iid = _arg_id(m)
        if iid and db.set_incident_status(iid, status):
            await m.answer(f"№{iid}: {label}")
        else:
            await m.answer("Использование: /команда N (номер обращения)")

    return handler


router.message.register(_status_cmd("done", "решено ✅"), Command("resolve"))
router.message.register(_status_cmd("working", "в работе 🛠"), Command("work"))
router.message.register(_status_cmd("hidden", "скрыто"), Command("hide"))
