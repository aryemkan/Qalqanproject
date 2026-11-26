"""Чтение QR-кодов с фото и быстрые проверки содержимого (работает локально, без ИИ)."""
import logging

log = logging.getLogger("qalqan.qr")

try:
    import cv2
    import numpy as np
except ImportError:  # QR-сканер необязателен
    cv2 = None
    np = None
    log.warning("opencv не установлен: сканирование QR отключено (pip install opencv-python-headless)")


def available() -> bool:
    return cv2 is not None


def _try(detector, image) -> list[str]:
    found: list[str] = []
    try:
        res = detector.detectAndDecodeMulti(image)
        infos = res[1] if len(res) > 1 else []
        found += [s for s in (infos or []) if s]
    except Exception:
        pass
    if not found:
        try:
            res = detector.detectAndDecode(image)
            if res and res[0]:
                found.append(res[0])
        except Exception:
            pass
    return found


def decode(data: bytes) -> list[str]:
    """Возвращает тексты всех найденных QR-кодов (пустой список, если их нет)."""
    if cv2 is None:
        return []
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return []
    det = cv2.QRCodeDetector()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    variants = [img, gray, cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)]
    variants.append(cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 5))
    for v in variants:
        found = _try(det, v)
        if found:
            out: list[str] = []
            for s in found:
                if s not in out:
                    out.append(s)
            return out[:3]
    return []


STR = {
    "ru": {
        "head": "🔳 В QR-коде: {p}",
        "wifi": "⚠️ Этот QR подключает к Wi-Fi. Не подключайся к незнакомым сетям: через них могут перехватывать данные.",
        "pay": "⚠️ Это QR для платежа или перевода. Проверь получателя и сумму до подтверждения.",
        "crypto": "⚠️ Это QR с адресом криптокошелька. Переводы в крипте не возвращаются, не плати по незнакомым QR.",
        "call": "⚠️ Этот QR запускает звонок, SMS или письмо. Сначала проверь номер или адрес.",
    },
    "kk": {
        "head": "🔳 QR-кодта: {p}",
        "wifi": "⚠️ Бұл QR Wi-Fi желісіне қосады. Бейтаныс желілерге қосылма: олар арқылы деректеріңді ұстап алуы мүмкін.",
        "pay": "⚠️ Бұл төлем немесе аударым QR-коды. Растау алдында алушы мен соманы тексер.",
        "crypto": "⚠️ Бұл криптовалюта әмиянының мекенжайы бар QR. Криптоаударымдар қайтарылмайды, бейтаныс QR бойынша төлем жасама.",
        "call": "⚠️ Бұл QR қоңырауды, SMS-ті немесе хатты іске қосады. Алдымен нөмірді не мекенжайды тексер.",
    },
    "en": {
        "head": "🔳 The QR code contains: {p}",
        "wifi": "⚠️ This QR connects you to a Wi-Fi network. Don't join unknown networks: your data could be intercepted.",
        "pay": "⚠️ This is a QR for a payment or transfer. Check the recipient and amount before confirming.",
        "crypto": "⚠️ This QR holds a crypto wallet address. Crypto transfers can't be reversed, don't pay via unknown QR codes.",
        "call": "⚠️ This QR starts a call, SMS or email. Check the number or address first.",
    },
}


def describe(payload: str, lang: str) -> str:
    """Короткий заголовок с содержимым QR и предупреждения по его типу."""
    s = STR.get(lang, STR["ru"])
    short = payload.strip().replace("\n", " ")
    short = short if len(short) <= 200 else short[:200] + "…"
    lines = [s["head"].format(p=short)]
    low = payload.strip().lower()
    if low.startswith("wifi:"):
        lines.append(s["wifi"])
    elif low.startswith(("bitcoin:", "ethereum:", "litecoin:", "tron:", "usdt:")):
        lines.append(s["crypto"])
    elif low.startswith(("tel:", "sms:", "smsto:", "mailto:")):
        lines.append(s["call"])
    elif any(k in low for k in ("pay.kaspi", "kaspi.kz/pay", "/pay?", "payment", "qr.nspk", "pay.")):
        lines.append(s["pay"])
    return "\n".join(lines)
