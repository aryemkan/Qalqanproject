"""Дополнительные возможности Qalqan: жалобы, тренажёр, памятка, рассылки, админ-панель.

Модуль не импортирует bot.py, нужные функции передаются через init().
"""
import asyncio
import json
import random
import time
from pathlib import Path

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import db
import intel

router = Router()
BASE = Path(__file__).parent
D: dict = {}
_labels: dict[str, set] = {}
_all_labels: set = set()

QUIZ = json.loads((BASE / "quiz.json").read_text(encoding="utf-8"))
QBY = {q["id"]: q for q in QUIZ}
FACULTIES = json.loads((BASE / "faculties.json").read_text(encoding="utf-8"))
ROUND_SIZE = 5


def init(**deps):
    D.update(deps)
    for key, d in deps["buttons"].items():
        _labels[key] = set(d.values())
    _labels["lang"] |= {"🌐 Қазақ тілі", "🌐 Русский"}
    _all_labels.update(*_labels.values())


# ---------------------------------------------------------------- режимы ввода (общие с bot.py)
MODE_TTL = 600
_modes: dict[int, tuple[str, float]] = {}
_last_entities: dict[int, list] = {}


def set_mode(uid: int, name: str):
    _modes[uid] = (name, time.time())


def clear_mode(uid: int):
    _modes.pop(uid, None)


def peek_mode(uid: int):
    v = _modes.get(uid)
    return v[0] if v and time.time() - v[1] < MODE_TTL else None


def take_mode(uid: int):
    name = peek_mode(uid)
    _modes.pop(uid, None)
    return name


def remember_entities(uid: int, ents: list):
    _last_entities[uid] = ents


# ---------------------------------------------------------------- тексты
STR = {
    "ru": {
        "report_intro": "🚩 Пришли номер телефона, номер карты, ссылку или @username, с которых тебе пишут мошенники (можно несколько в одном сообщении). Я добавлю их в общую базу предупреждений. Данные хранятся в виде хэшей, другим студентам показывается только число жалоб.",
        "report_none": "Не нашёл в сообщении номера, карты, ссылки или @username. Попробуй ещё раз.",
        "report_line": "✅ {what}: жалоб теперь {n}",
        "report_dup": "ℹ️ {what}: ты уже жаловался",
        "report_protected": "⛔ {what}: официальный сайт, жалобы на него не принимаются",
        "report_limit": "Слишком много жалоб за сутки. Попробуй завтра.",
        "report_thanks": "Спасибо! Ты помог защитить других студентов 🛡",
        "report_btn": "🚩 Пожаловаться на эти данные",
        "warn": "⚠️ В базе жалоб студентов есть {what} (жалоб: {n}). Это сигнал, а не доказательство.",
        "quiz_intro": "🎓 Тренажёр «Распознай мошенника»\nВ раунде 5 вопросов. За каждый новый правильный ответ +10 очков. Очки идут в рейтинг факультетов.",
        "quiz_pts_line": "Твои очки: {pts}",
        "quiz_start": "▶️ Начать",
        "quiz_rank": "🏆 Рейтинг",
        "quiz_fac": "🏫 Мой факультет",
        "quiz_pick_fac": "Выбери свой факультет (он нужен для рейтинга):",
        "quiz_fac_set": "Факультет сохранён: {f}",
        "quiz_q": "❓ Вопрос {i}/{n}\n\n{text}\n\nЭто мошенничество?",
        "quiz_scam": "🚨 Мошенничество",
        "quiz_real": "✅ Настоящее",
        "quiz_right": "✅ Верно!",
        "quiz_wrong": "❌ Не совсем.",
        "quiz_pts": "+{p} очков",
        "quiz_next": "➡️ Дальше",
        "quiz_done": "🏁 Раунд завершён: {c} из {n}.\nТвои очки: {pts}",
        "quiz_again": "🔁 Ещё раунд",
        "quiz_rank_title": "🏆 Рейтинг факультетов (средние очки на участника)",
        "quiz_rank_empty": "Пока нет результатов. Стань первым!",
        "quiz_rank_line": "{i}. {f}: {avg} (участников: {n})",
        "quiz_stale": "Этот вопрос уже закрыт. Нажми «Начать».",
        "family": (
            "👪 Памятка: как не попасться мошенникам\n(перешли родным)\n\n"
            "1. Банк, полиция, КНБ и госорганы НИКОГДА не просят код из SMS, пароль или перевод «на безопасный счёт».\n"
            "2. Если звонят, пугают или торопят, положи трубку и перезвони сам по номеру на карте банка.\n"
            "3. Не называй никому коды из SMS и CVV с обратной стороны карты.\n"
            "4. «Внук или сын попал в беду, срочно переведи»: сначала позвони ему на его обычный номер.\n"
            "5. Не переходи по ссылкам из SMS и мессенджеров и не устанавливай приложения по просьбе незнакомых.\n"
            "6. Любая «выгодная инвестиция» или «выигрыш» с просьбой заплатить вперёд — обман.\n"
            "7. Договоритесь в семье о секретном слове. Если «родственник» звонит или шлёт голосовое с просьбой о деньгах, спроси слово: голос и даже видео сейчас можно подделать.\n\n"
            "Если что-то случилось: сразу звони в банк (номер на карте), потом в полицию 102.\n"
            "Проверить подозрительное сообщение можно в боте Qalqan: {bot}"
        ),
        "alert_head": "🚨 Qalqan: важное предупреждение",
        "stop_ok": "🔕 Рассылка предупреждений отключена. Включить: /alerts_on",
        "on_ok": "🔔 Рассылка предупреждений включена.",
        "apk": (
            "🚦 Риск: ВЫСОКИЙ\n"
            "🔎 Что это: файл .apk в чате — частая схема мошенников. Под видом «проверки выплаты», «госуслуг» или «документов» они ставят вирус, который читает SMS-коды, видит экран и даёт доступ к банковским приложениям.\n\n"
            "✅ Что делать:\n"
            "• Не открывай и не устанавливай файл, удали сообщение.\n"
            "• Приложения ставь только из Google Play.\n"
            "• Если уже установил: включи режим полёта, удали приложение, отзови у него права администратора, с другого устройства смени пароли и позвони в банк (номер на карте).\n"
            "• Сообщи в полицию: 102 или qamqor.gov.kz.\n\n"
            "Если файл прислал знакомый, его аккаунт могли взломать: позвони ему."
        ),
    },
    "kk": {
        "report_intro": "🚩 Алаяқтар жазған телефон нөмірін, карта нөмірін, сілтемені немесе @username жібер (бір хабарламада бірнешеуін де болады). Мен оларды ортақ ескерту базасына қосамын. Деректер хэш түрінде сақталады, басқа студенттерге тек шағым саны көрсетіледі.",
        "report_none": "Хабарламада нөмір, карта, сілтеме немесе @username табылмады. Қайталап көр.",
        "report_line": "✅ {what}: шағым саны {n}",
        "report_dup": "ℹ️ {what}: сен бұрын шағымдандың",
        "report_protected": "⛔ {what}: ресми сайт, оған шағым қабылданбайды",
        "report_limit": "Тәулігіне шағым саны асып кетті. Ертең қайталап көр.",
        "report_thanks": "Рақмет! Сен басқа студенттерді қорғауға көмектестің 🛡",
        "report_btn": "🚩 Осы деректерге шағымдану",
        "warn": "⚠️ Студенттердің шағым базасында {what} бар (шағым саны: {n}). Бұл белгі, дәлел емес.",
        "quiz_intro": "🎓 «Алаяқты анықта» жаттығуы\nБір турда 5 сұрақ. Әр жаңа дұрыс жауап үшін +10 ұпай. Ұпайлар факультеттер рейтингіне қосылады.",
        "quiz_pts_line": "Сенің ұпайларың: {pts}",
        "quiz_start": "▶️ Бастау",
        "quiz_rank": "🏆 Рейтинг",
        "quiz_fac": "🏫 Менің факультетім",
        "quiz_pick_fac": "Факультетіңді таңда (рейтинг үшін керек):",
        "quiz_fac_set": "Факультет сақталды: {f}",
        "quiz_q": "❓ {i}/{n}-сұрақ\n\n{text}\n\nБұл алаяқтық па?",
        "quiz_scam": "🚨 Алаяқтық",
        "quiz_real": "✅ Шынайы",
        "quiz_right": "✅ Дұрыс!",
        "quiz_wrong": "❌ Дұрыс емес.",
        "quiz_pts": "+{p} ұпай",
        "quiz_next": "➡️ Әрі қарай",
        "quiz_done": "🏁 Тур аяқталды: {n} сұрақтың {c}-ін дұрыс таптың.\nҰпайларың: {pts}",
        "quiz_again": "🔁 Тағы бір тур",
        "quiz_rank_title": "🏆 Факультеттер рейтингі (қатысушыға шаққандағы орташа ұпай)",
        "quiz_rank_empty": "Әзірге нәтиже жоқ. Бірінші бол!",
        "quiz_rank_line": "{i}. {f}: {avg} (қатысушы: {n})",
        "quiz_stale": "Бұл сұрақ жабылған. «Бастау» батырмасын бас.",
        "family": (
            "👪 Естелік: алаяқтарға алданбаудың жолдары\n(туыстарыңа жібер)\n\n"
            "1. Банк, полиция, ҰҚК және мемлекеттік органдар ешқашан SMS-тағы кодты, құпиясөзді сұрамайды және «қауіпсіз шотқа» ақша аудартпайды.\n"
            "2. Қоңырау шалып, қорқытса немесе асықтырса, тұтқаны қойып, картадағы нөмір бойынша банкке өзің қоңырау шал.\n"
            "3. SMS-тағы кодты және картаның артындағы CVV-кодты ешкімге айтпа.\n"
            "4. «Немерең немесе ұлың қиындыққа тап болды, шұғыл ақша аудар» десе, алдымен оған әдеттегі нөміріне қоңырау шал.\n"
            "5. SMS немесе мессенджердегі сілтемелерге кірме, бейтаныс адамдардың өтінішімен қосымша орнатпа.\n"
            "6. Алдын ала төлем сұрайтын кез келген «тиімді инвестиция» мен «ұтыс» — алдау.\n"
            "7. Отбасыңмен құпия сөз келісіп қой. Егер «туысың» қоңырау шалып не дауыстық хабарлама жіберіп, ақша сұраса, құпия сөзді сұра: дауысты, тіпті бейнені де қазір жасандыландыруға болады.\n\n"
            "Бірдеңе болса: бірден банкке (картадағы нөмір), содан кейін полицияға 102-ге қоңырау шал.\n"
            "Күмәнді хабарламаны Qalqan ботында тексеруге болады: {bot}"
        ),
        "alert_head": "🚨 Qalqan: маңызды ескерту",
        "stop_ok": "🔕 Ескертулер өшірілді. Қосу: /alerts_on",
        "on_ok": "🔔 Ескертулер қосылды.",
        "apk": (
            "🚦 Қауіп: ЖОҒАРЫ\n"
            "🔎 Бұл не: чаттағы .apk файлы — алаяқтардың жиі схемасы. «Төлемді тексеру», «мемлекеттік қызмет» немесе «құжаттар» деген желеумен олар SMS-кодтарды оқитын, экранды көретін және банк қосымшаларына қолжетімділік беретін вирус орнатады.\n\n"
            "✅ Не істеу керек:\n"
            "• Файлды ашпа және орнатпа, хабарламаны жой.\n"
            "• Қосымшаларды тек Google Play-ден орнат.\n"
            "• Егер орнатып қойсаң: ұшақ режимін қос, қосымшаны жой, оның әкімші құқықтарын қайтарып ал, басқа құрылғыдан құпиясөздерді ауыстыр және банкке қоңырау шал (картадағы нөмір).\n"
            "• Полицияға хабарла: 102 немесе qamqor.gov.kz.\n\n"
            "Егер файлды таныс адам жіберсе, оның аккаунты бұзылған болуы мүмкін: оған қоңырау шал."
        ),
    },
    "en": {
        "report_intro": "🚩 Send the phone number, card number, link or @username that scammers used (you can send several in one message). I'll add them to the shared warning database. Values are stored as hashes; other students only see the number of reports.",
        "report_none": "I couldn't find a phone number, card, link or @username in your message. Try again.",
        "report_line": "✅ {what}: reports now {n}",
        "report_dup": "ℹ️ {what}: you've already reported this",
        "report_protected": "⛔ {what}: official website, reports against it are not accepted",
        "report_limit": "Too many reports in 24 hours. Try again tomorrow.",
        "report_thanks": "Thank you! You helped protect other students 🛡",
        "report_btn": "🚩 Report this data",
        "warn": "⚠️ Student reports exist for {what} (reports: {n}). This is a signal, not proof.",
        "quiz_intro": "🎓 Quiz: «Spot the scam»\n5 questions per round. +10 points for each new correct answer. Points count towards the faculty ranking.",
        "quiz_pts_line": "Your points: {pts}",
        "quiz_start": "▶️ Start",
        "quiz_rank": "🏆 Ranking",
        "quiz_fac": "🏫 My faculty",
        "quiz_pick_fac": "Choose your faculty (needed for the ranking):",
        "quiz_fac_set": "Faculty saved: {f}",
        "quiz_q": "❓ Question {i}/{n}\n\n{text}\n\nIs this a scam?",
        "quiz_scam": "🚨 Scam",
        "quiz_real": "✅ Real",
        "quiz_right": "✅ Correct!",
        "quiz_wrong": "❌ Not quite.",
        "quiz_pts": "+{p} points",
        "quiz_next": "➡️ Next",
        "quiz_done": "🏁 Round complete: {c} of {n}.\nYour points: {pts}",
        "quiz_again": "🔁 Another round",
        "quiz_rank_title": "🏆 Faculty ranking (average points per participant)",
        "quiz_rank_empty": "No results yet. Be the first!",
        "quiz_rank_line": "{i}. {f}: {avg} (participants: {n})",
        "quiz_stale": "This question is closed. Tap \"Start\".",
        "family": (
            "👪 Family guide: how not to fall for scammers\n(forward this to your relatives)\n\n"
            "1. Banks, the police, national security and government bodies NEVER ask for an SMS code, a password, or a transfer to a \"safe account\".\n"
            "2. If someone calls, scares or rushes you, hang up and call back yourself using the number on your bank card.\n"
            "3. Never tell anyone SMS codes or the CVV on the back of your card.\n"
            "4. \"Your grandson or son is in trouble, send money now\": first call them on their usual number.\n"
            "5. Don't open links from SMS or messengers and don't install apps because a stranger asked.\n"
            "6. Any \"great investment\" or \"prize\" that asks you to pay first is a scam.\n"
            "7. Agree on a secret word within your family. If a \"relative\" calls or sends a voice note asking for money, ask for the word: voices and even video can be faked today.\n\n"
            "If something happened: call your bank right away (number on the card), then the police at 102.\n"
            "You can check a suspicious message in the Qalqan bot: {bot}"
        ),
        "alert_head": "🚨 Qalqan: important warning",
        "stop_ok": "🔕 Alerts are turned off. Turn on: /alerts_on",
        "on_ok": "🔔 Alerts are turned on.",
        "apk": (
            "🚦 Risk: HIGH\n"
            "🔎 What it is: an .apk file in a chat is a common scam. Disguised as a \"payout check\", \"government service\" or \"documents\", it installs malware that reads SMS codes, sees your screen and gives scammers access to banking apps.\n\n"
            "✅ What to do:\n"
            "• Don't open or install the file, delete the message.\n"
            "• Install apps only from Google Play.\n"
            "• If you already installed it: turn on airplane mode, uninstall the app, remove its administrator rights, change your passwords from another device and call your bank (number on your card).\n"
            "• Report it to the police: 102 or qamqor.gov.kz.\n\n"
            "If a friend sent the file, their account may be hacked: call them."
        ),
    },
}


def _s(lang: str) -> dict:
    return STR.get(lang, STR["ru"])


def _tx(d: dict, lang: str) -> str:
    return d.get(lang) or d["ru"]


def _lang(user) -> str:
    return D["lang_of"](user)


def _menu(lang: str):
    return D["menu"](lang)


def _is(key: str):
    def check(m: Message) -> bool:
        return (m.text or "") in _labels.get(key, ())

    return check


def is_admin(uid: int) -> bool:
    return str(uid) in D.get("admin_ids", set())


# ---------------------------------------------------------------- жалобы
def report_warnings(ents: list, lang: str) -> str:
    lines = []
    for kind, value in ents:
        n = db.report_count(kind, value)
        if n:
            lines.append(_s(lang)["warn"].format(what=intel.display(kind, value), n=n))
    return "\n".join(lines)


def do_report(uid: int, ents: list, lang: str) -> list[str]:
    out = []
    for kind, value in ents[:8]:
        what = intel.display(kind, value)
        if intel.is_protected(kind, value):
            out.append(_s(lang)["report_protected"].format(what=what))
            continue
        status, n = db.add_report(kind, value, uid)
        if status == "limit":
            out.append(_s(lang)["report_limit"])
            break
        out.append(_s(lang)["report_line" if status == "added" else "report_dup"].format(what=what, n=n))
    return out


@router.message(F.text, _is("report"))
async def report_button(m: Message):
    lang = _lang(m.from_user)
    set_mode(m.from_user.id, "report")
    await m.answer(_s(lang)["report_intro"], reply_markup=_menu(lang))


def _in_report_mode(m: Message) -> bool:
    t = m.text or ""
    return not t.startswith("/") and t not in _all_labels and peek_mode(m.from_user.id) == "report"


@router.message(F.text, _in_report_mode)
async def report_text(m: Message):
    uid, lang = m.from_user.id, _lang(m.from_user)
    ents = intel.extract(m.text)
    if not ents:
        await m.answer(_s(lang)["report_none"], reply_markup=_menu(lang))
        set_mode(uid, "report")
        return
    take_mode(uid)
    lines = do_report(uid, ents, lang)
    await m.answer("\n".join(lines) + "\n\n" + _s(lang)["report_thanks"], reply_markup=_menu(lang))


@router.callback_query(F.data == "rep:last")
async def report_last(c: CallbackQuery):
    uid, lang = c.from_user.id, _lang(c.from_user)
    ents = _last_entities.pop(uid, None)
    if not ents:
        await c.answer(_s(lang)["report_none"], show_alert=True)
        return
    lines = do_report(uid, ents, lang)
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except TelegramAPIError:
        pass
    await c.message.answer("\n".join(lines) + "\n\n" + _s(lang)["report_thanks"], reply_markup=_menu(lang))
    await c.answer()


# ---------------------------------------------------------------- тренажёр
_quiz: dict[int, dict] = {}


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _quiz_home_kb(lang: str) -> InlineKeyboardMarkup:
    s = _s(lang)
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn(s["quiz_start"], "qz:start")], [_btn(s["quiz_rank"], "qz:rank"), _btn(s["quiz_fac"], "qz:fac")]]
    )


@router.message(F.text, _is("quiz"))
async def quiz_menu(m: Message):
    uid, lang = m.from_user.id, _lang(m.from_user)
    clear_mode(uid)
    db.upsert_user(uid, lang)
    s = _s(lang)
    pts = db.quiz_points(uid)
    text = s["quiz_intro"] + (f"\n\n{s['quiz_pts_line'].format(pts=pts)}" if pts else "")
    await m.answer(text, reply_markup=_quiz_home_kb(lang))


def _faculty_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn(f, f"qz:sf:{i}")] for i, f in enumerate(FACULTIES)])


async def _send_question(msg: Message, uid: int, lang: str):
    st = _quiz[uid]
    qid = st["ids"][st["i"]]
    st["cur"] = qid
    s = _s(lang)
    text = s["quiz_q"].format(i=st["i"] + 1, n=len(st["ids"]), text=_tx(QBY[qid]["text"], lang))
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[_btn(s["quiz_scam"], f"qz:a:{qid}:1"), _btn(s["quiz_real"], f"qz:a:{qid}:0")]]
    )
    await msg.answer(text, reply_markup=kb)


async def _clear_buttons(c: CallbackQuery):
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except TelegramAPIError:
        pass


@router.callback_query(F.data.startswith("qz:"))
async def quiz_cb(c: CallbackQuery):
    uid, lang = c.from_user.id, _lang(c.from_user)
    s = _s(lang)
    parts = c.data.split(":")
    action = parts[1]

    if action == "start":
        db.upsert_user(uid, lang)
        if not db.get_faculty(uid):
            await c.message.answer(s["quiz_pick_fac"], reply_markup=_faculty_kb())
            await c.answer()
            return
        ids = random.sample(list(QBY), min(ROUND_SIZE, len(QBY)))
        _quiz[uid] = {"ids": ids, "i": 0, "c": 0, "cur": None}
        await _send_question(c.message, uid, lang)
        await c.answer()
        return

    if action == "fac":
        await c.message.answer(s["quiz_pick_fac"], reply_markup=_faculty_kb())
        await c.answer()
        return

    if action == "sf":
        try:
            f = FACULTIES[int(parts[2])]
        except (ValueError, IndexError):
            await c.answer()
            return
        db.upsert_user(uid, lang)
        db.set_faculty(uid, f)
        await _clear_buttons(c)
        await c.message.answer(s["quiz_fac_set"].format(f=f), reply_markup=_quiz_home_kb(lang))
        await c.answer()
        return

    if action == "rank":
        rows = db.leaderboard()
        if not rows:
            text = s["quiz_rank_empty"]
        else:
            lines = [s["quiz_rank_line"].format(i=i, f=f, avg=avg, n=n) for i, (f, avg, n) in enumerate(rows, 1)]
            text = s["quiz_rank_title"] + "\n\n" + "\n".join(lines)
        await c.message.answer(text)
        await c.answer()
        return

    if action == "a":
        qid, ans = parts[2], parts[3] == "1"
        st = _quiz.get(uid)
        if not st or st.get("cur") != qid or qid not in QBY:
            await c.answer(s["quiz_stale"], show_alert=True)
            return
        st["cur"] = None
        q = QBY[qid]
        correct = ans == q["scam"]
        gained = db.quiz_answer(uid, qid, correct)
        if correct:
            st["c"] += 1
        head = s["quiz_right"] if correct else s["quiz_wrong"]
        if gained:
            head += " " + s["quiz_pts"].format(p=gained)
        text = f"{head}\n\n{_tx(q['explain'], lang)}"
        await _clear_buttons(c)
        if st["i"] + 1 >= len(st["ids"]):
            text += "\n\n" + s["quiz_done"].format(c=st["c"], n=len(st["ids"]), pts=db.quiz_points(uid))
            kb = InlineKeyboardMarkup(inline_keyboard=[[_btn(s["quiz_again"], "qz:start"), _btn(s["quiz_rank"], "qz:rank")]])
            _quiz.pop(uid, None)
        else:
            kb = InlineKeyboardMarkup(inline_keyboard=[[_btn(s["quiz_next"], "qz:next")]])
        await c.message.answer(text, reply_markup=kb)
        await c.answer()
        return

    if action == "next":
        st = _quiz.get(uid)
        if not st or st.get("cur") is not None:
            await c.answer(s["quiz_stale"], show_alert=True)
            return
        st["i"] += 1
        await _clear_buttons(c)
        await _send_question(c.message, uid, lang)
        await c.answer()
        return

    await c.answer()


# ---------------------------------------------------------------- APK-файлы в чате
APK_SCHEME_ID = 12  # номер схемы «Вредоносное приложение (APK)» в schemes.json


def _is_apk(m: Message) -> bool:
    d = m.document
    if not d:
        return False
    name = (d.file_name or "").lower()
    return name.endswith((".apk", ".xapk", ".apks")) or (d.mime_type or "") == "application/vnd.android.package-archive"


@router.message(F.document, _is_apk)
async def apk_warning(m: Message):
    lang = _lang(m.from_user)
    db.record_check("apk", "high", lang, APK_SCHEME_ID)
    await m.answer(_s(lang)["apk"], reply_markup=_menu(lang))


# ---------------------------------------------------------------- памятка для родных
@router.message(F.text, _is("family"))
async def family(m: Message):
    lang = _lang(m.from_user)
    clear_mode(m.from_user.id)
    me = await m.bot.me()
    await m.answer(_s(lang)["family"].format(bot=f"t.me/{me.username}"), reply_markup=_menu(lang))


# ---------------------------------------------------------------- подписка на предупреждения
@router.message(Command("stop_alerts"))
async def stop_alerts(m: Message):
    lang = _lang(m.from_user)
    db.upsert_user(m.from_user.id, lang)
    db.set_subscribed(m.from_user.id, False)
    await m.answer(_s(lang)["stop_ok"])


@router.message(Command("alerts_on"))
async def alerts_on(m: Message):
    lang = _lang(m.from_user)
    db.upsert_user(m.from_user.id, lang)
    db.set_subscribed(m.from_user.id, True)
    await m.answer(_s(lang)["on_ok"])


# ---------------------------------------------------------------- админ: рассылка
_pending_alert: dict[int, tuple[str, str | None]] = {}


@router.message(Command("alert"))
async def alert_cmd(m: Message):
    if not is_admin(m.from_user.id):
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await m.answer("Использование:\n/alert текст — всем\n/alert ru|kk|en текст — только пользователям этого языка")
        return
    text, lang_filter = parts[1].strip(), None
    first, _, rest = text.partition(" ")
    if first.lower() in ("ru", "kk", "en") and rest.strip():
        lang_filter, text = first.lower(), rest.strip()
    recipients = db.subscribers(lang_filter)
    _pending_alert[m.from_user.id] = (text, lang_filter)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[_btn(f"📨 Отправить ({len(recipients)})", "al:go"), _btn("Отмена", "al:no")]]
    )
    await m.answer(f"Предпросмотр:\n\n🚨 {text}\n\nПолучателей: {len(recipients)}", reply_markup=kb)


@router.callback_query(F.data.in_({"al:go", "al:no"}))
async def alert_confirm(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    pending = _pending_alert.pop(c.from_user.id, None)
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except TelegramAPIError:
        pass
    if c.data == "al:no" or not pending:
        await c.message.answer("Рассылка отменена.")
        await c.answer()
        return
    text, lang_filter = pending
    await c.answer("Отправляю…")
    sent = failed = 0
    for uid, ulang in db.subscribers(lang_filter):
        try:
            await c.bot.send_message(uid, f"{_s(ulang)['alert_head']}\n\n{text}")
            sent += 1
        except TelegramForbiddenError:
            db.set_subscribed(uid, False)
            failed += 1
        except TelegramAPIError:
            failed += 1
        await asyncio.sleep(0.05)
    db.log_alert(lang_filter, sent, failed)
    await c.message.answer(f"Готово. Доставлено: {sent}, не доставлено: {failed}.")


# ---------------------------------------------------------------- админ: статистика
@router.message(Command("stats"))
async def stats(m: Message):
    if not is_admin(m.from_user.id):
        return
    s = db.stats_summary()
    schemes = D.get("schemes", [])
    top = []
    for sid, n in s["top"]:
        name = schemes[sid - 1]["name"] if 0 < sid <= len(schemes) else f"#{sid}"
        top.append(f"• {name}: {n}")
    users, subs = s["users"]
    rep_total, rep_unique = s["reports"]
    quiz_users, quiz_avg = s["quiz"]
    alert_cnt, alert_sent = s["alerts"]
    inc_total, inc_new, inc_sos = db.incident_counts()
    text = (
        f"📊 Проверок всего: {s['total']} (за 7 дней: {s['week']})\n"
        f"По типам: {dict(s['by_kind'])}\n"
        f"По риску: {dict(s['by_risk'])}\n"
        f"По языкам: {dict(s['by_lang'])}\n\n"
        f"🔥 Топ схем:\n" + ("\n".join(top) if top else "пока нет данных") + "\n\n"
        f"👥 Пользователей: {users}, подписано на предупреждения: {subs}\n"
        f"🚩 Жалоб: {rep_total}, уникальных номеров/ссылок/карт: {rep_unique}\n"
        f"🎓 Участников квиза: {quiz_users}, средние очки: {quiz_avg}\n"
        f"📨 Рассылок: {alert_cnt}, доставлено: {alert_sent}\n\n"
        f"🏫 Обращений по кампусу: {inc_total} (новых: {inc_new}, SOS: {inc_sos})\n\n"
        "Команды: /alert, /export, /incidents"
    )
    await m.answer(text)


@router.message(Command("export"))
async def export(m: Message):
    if not is_admin(m.from_user.id):
        return
    await m.answer_document(BufferedInputFile(db.daily_csv(), filename="qalqan_stats.csv"), caption="Статистика по дням (без содержимого сообщений)")
