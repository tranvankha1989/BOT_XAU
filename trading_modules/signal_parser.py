"""Đọc tin bắn kèo Telegram (tab COPY KÈO, người dùng yêu cầu 01/12/2026). Thuần chữ, không MT5, không mạng.

Ví dụ tin:
    Sell scalp
    Entry 3621 3623
    SL 3633
    TP 3610- 3666 - 3566
-> SELL, vùng vào 3621-3623, SL 3633, TP hợp lệ [3610, 3566] (3666 nằm sai phía với lệnh SELL nên bị bỏ).

Chỉ nhận chữ BUY / SELL (không nhận "mua"/"bán": dễ nhầm với câu nói thường). Tin có cả BUY và SELL (vd câu nói thường
"k đón sell" + kèo BUY, người dùng yêu cầu 07/12/2026) -> chiều lệnh theo SL: SL dưới vùng Entry = BUY, trên = SELL
(cần dòng Entry). Tin có "lot 0.1" / "lot0.1" / "0.1 lot" -> trả "lot" (None nếu không có).
Tin có "3 lệnh" / "3lenh" / "x3 lệnh" -> trả "count" (số lệnh cho kèo này; None nếu không có; người dùng yêu cầu 10/12/2026).
"""
import re

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
_BUY_RE = re.compile(r"\bbuy\b")
_SELL_RE = re.compile(r"\bsell\b")
_ENTRY_RE = re.compile(r"\b(?:entry|điểm vào|vùng vào|giá vào)\b")
_SL_RE = re.compile(r"\b(?:sl|stop\s*loss|stoploss|cắt lỗ)\b")
_TP_RE = re.compile(r"\b(?:tp|take\s*profit|chốt lời)\s*\d?(?!\d)")
_LOT_RES = (re.compile(r"\blots?\s*[:=]?\s*(\d+(?:[.,]\d+)?)"),          # 'lot 0.1', 'lot0.1', 'lot: 0,05'
            re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*lots?\b"))         # '0.1 lot'
# '3 lệnh', '3lenh', 'x3 lệnh': số đứng TRƯỚC chữ lệnh (không nhận 'lệnh 1 TP1' vì số đứng sau)
_COUNT_RE = re.compile(r"(?<![\d.,])x?\s*(\d{1,3})\s*(?:lệnh|lenh)\b")


def parse_lot(text: str):
    """Lot ghi trong tin ('lot 0.1', 'lot0.1', 'lot: 0,05', '0.1 lot'); None nếu không có hoặc số không hợp lệ."""
    t = str(text or "").lower()
    for rx in _LOT_RES:
        for m in rx.finditer(t):
            try:
                v = float(m.group(1).replace(",", "."))
            except (TypeError, ValueError):
                continue
            if 0 < v < 100:  # 'BUY 3725 lot 0.1': bỏ số giá đứng trước chữ lot
                return v
    return None


def parse_count(text: str):
    """Số lệnh ghi trong tin ('3 lệnh', '3lenh', 'x3 lệnh'); None nếu không có hoặc = 0."""
    m = _COUNT_RE.search(str(text or "").lower())
    if not m:
        return None
    v = int(m.group(1))
    return v if v > 0 else None


def _nums(s: str) -> list:
    out = []
    for x in _NUM_RE.findall(s or ""):
        try:
            out.append(float(x.replace(",", ".")))
        except ValueError:
            pass
    return out


def _after(line: str, rx) -> str:
    m = rx.search(line)
    return line[m.end():] if m else ""


def _expand_short(first: float, second: float) -> float:
    """'3621/23' -> 3623: số thứ hai viết tắt phần đuôi của số thứ nhất."""
    if first >= 100 and 0 < second < first * 0.1 and float(second).is_integer():
        s1, s2 = str(int(first)), str(int(second))
        if len(s2) < len(s1):
            return float(s1[:-len(s2)] + s2)
    return second


def parse_signal(text: str, max_rel: float = 0.1):
    """Trả (kèo, lý do).
    kèo = {"side": "BUY"/"SELL", "entry_lo", "entry_hi", "sl", "tps": [TP hợp lệ, gần trước], "bad_tps": [TP sai phía]}
    hoặc None. lý do: "" khi đọc được; "not_signal" khi tin không giống kèo (bot im lặng);
    còn lại là câu giải thích vì sao tin giống kèo nhưng không vào được."""
    raw = str(text or "")
    t = raw.lower().replace("–", "-").replace("—", "-")
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)  # '3,620.5' -> '3620.5' (dấu phẩy ngăn nghìn); '3615,5' giữ là số lẻ
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    has_buy, has_sell = bool(_BUY_RE.search(t)), bool(_SELL_RE.search(t))
    has_sl = any(_SL_RE.search(ln) for ln in lines)
    has_entry = any(_ENTRY_RE.search(ln) for ln in lines)
    has_tp = any(_TP_RE.search(ln) for ln in lines)
    if not (has_buy or has_sell) or not (has_sl or has_entry or has_tp):
        return None, "not_signal"
    both = has_buy and has_sell
    if both and not has_entry:
        return None, "Tin có cả BUY và SELL mà không có dòng Entry, không rõ chiều lệnh"
    side = "BUY" if has_buy else "SELL"  # tin có cả 2 chữ: tạm, xác định lại theo SL bên dưới

    # Vùng vào: dòng có chữ Entry; không có thì lấy số ngay sau chữ BUY/SELL trên cùng dòng
    entry_nums = []
    for ln in lines:
        if _ENTRY_RE.search(ln):
            entry_nums = _nums(_after(ln, _ENTRY_RE))
            if entry_nums:
                break
    if not entry_nums:
        rx = _BUY_RE if side == "BUY" else _SELL_RE
        for ln in lines:
            if rx.search(ln):
                seg = _after(ln, rx)
                for cut in (_SL_RE, _TP_RE):  # 'Sell 3621 SL 3633': chỉ lấy số trước chữ SL/TP
                    m = cut.search(seg)
                    if m:
                        seg = seg[:m.start()]
                entry_nums = _nums(seg)
                if entry_nums:
                    break
    entry_nums = [x for x in entry_nums if x >= 10]
    if not entry_nums:
        return None, "Không đọc được giá vào (Entry)"
    first = entry_nums[0]
    second = _expand_short(first, entry_nums[1]) if len(entry_nums) > 1 else first
    if abs(second - first) > first * max_rel:
        second = first
    lo, hi = min(first, second), max(first, second)
    mid = (lo + hi) / 2.0

    def _plaus(xs):
        return [x for x in xs if abs(x - mid) <= mid * max_rel]

    sl = None
    for ln in lines:
        if _SL_RE.search(ln):
            cand = _plaus(_nums(_after(ln, _SL_RE)))
            if cand:
                sl = cand[0]
                break
    if sl is None:
        return None, "Không đọc được SL"
    if both:
        if sl < lo:
            side = "BUY"
        elif sl > hi:
            side = "SELL"
        else:
            return None, f"Tin có cả BUY và SELL, SL {sl:g} nằm trong vùng vào nên không rõ chiều lệnh"
    if side == "BUY" and not sl < lo:
        return None, f"SL {sl:g} không nằm dưới giá vào của lệnh BUY"
    if side == "SELL" and not sl > hi:
        return None, f"SL {sl:g} không nằm trên giá vào của lệnh SELL"

    tps_all = []
    for ln in lines:
        if _TP_RE.search(ln):
            # dòng 'TP1 3610 TP2 3600': tách theo từng chữ TP
            for part in _TP_RE.split(ln)[1:]:
                tps_all.extend(_plaus(_nums(part)))
    tps, bad = [], []
    for x in tps_all:
        ok = (x > hi) if side == "BUY" else (x < lo)
        (tps if ok else bad).append(x)
    tps = sorted(dict.fromkeys(tps), key=lambda x: abs(x - mid))
    return {"side": side, "entry_lo": lo, "entry_hi": hi, "sl": sl, "tps": tps, "bad_tps": bad, "lot": parse_lot(t),
            "count": parse_count(t)}, ""


def pick_tp(tps: list, idx: int, mode: str) -> float:
    """TP cho lệnh thứ idx (0 = lệnh đầu). mode: 'each' (lệnh 1 TP1, lệnh 2 TP2..., hết TP thì dùng TP cuối),
    'tp1' (mọi lệnh TP1), 'half_tp1' (không đặt TP cứng trên sàn; chạm TP1 bot tự chốt 50%, phần còn lại gồng lãi),
    'none' (không đặt TP). Không có TP hợp lệ -> 0."""
    if mode in ("none", "half_tp1") or not tps:
        return 0.0
    if mode == "tp1":
        return float(tps[0])
    return float(tps[min(idx, len(tps) - 1)])


# Tin quản lý lệnh "dời SL về hòa vốn" của admin (người dùng yêu cầu 01/12/2026): "SL BE", "dời SL về entry", "BE", "hòa vốn"...
_BE_RES = (
    re.compile(r"\b(?:sl|stop\s*loss|stoploss)\b[^\n]{0,20}?(?:\bbe\b|\bentry\b|\bhòa\b|\bhoà\b|giá vào|điểm vào)"),
    re.compile(r"\b(?:dời|kéo|đẩy|move)\b[^\n]{0,12}?(?:\bbe\b|\bentry\b)"),
    re.compile(r"\bh(?:òa|oà|oa)\s*v(?:ốn|on)\b"),
    re.compile(r"\bbreak\s*-?\s*even\b"),
    re.compile(r"^[^\w\n]*be[^\w\n]*$", re.MULTILINE),
)


def is_be_message(text: str) -> bool:
    """Tin bảo dời SL về Entry (hòa vốn). Tin là kèo đọc được (parse_signal không lỗi) thì KHÔNG tính."""
    t = str(text or "").lower().strip()
    if not t or len(t) > 300:
        return False
    sig, why = parse_signal(t)
    if sig is not None and not why:
        return False
    return any(rx.search(t) for rx in _BE_RES)


def zone_deviation(price: float, lo: float, hi: float) -> float:
    """Giá hiện tại cách vùng vào bao xa (0 = nằm trong vùng)."""
    if lo <= price <= hi:
        return 0.0
    return min(abs(price - lo), abs(price - hi))


def entry_levels(side: str, lo: float, hi: float, n: int, step: float = 0.0) -> list:
    """Giá vào của n lệnh, lệnh 1 ở mức Entry giá chạm TRƯỚC (SELL: mức thấp, BUY: mức cao), các lệnh sau sâu dần về phía SL.
    step = 0: chia đều trong vùng Entry của admin (2 lệnh + 'Entry 3626 3628' -> 3626, 3628; vùng 1 số -> mọi lệnh cùng mức).
    step > 0: lệnh i vào ở mức đầu +/- i x step (SELL cộng, BUY trừ), có thể vượt ra ngoài vùng của admin."""
    n = max(1, int(n))
    first, deep = (hi, lo) if side == "BUY" else (lo, hi)
    if step > 0:
        sgn = -1.0 if side == "BUY" else 1.0
        return [first + sgn * step * i for i in range(n)]
    if n == 1:
        return [first]
    return [first + (deep - first) * i / (n - 1) for i in range(n)]


def odd_offset(max_off: float, rnd) -> float:
    """Khoảng dời ngẫu nhiên 3 chữ số lẻ KHÔNG có số 0 (vd 0.123, 0.212; người dùng yêu cầu 11/12/2026: 0.300 nhìn vẫn
    tròn), trong khoảng 0.111..max_off. max_off < 0.111 -> dùng đúng max_off. rnd() trả số trong [0, 1)."""
    lo = 0.111
    if max_off < lo:
        return max_off
    for _ in range(50):
        x = round(lo + (max_off - lo) * rnd(), 3)
        if "0" not in f"{x:.3f}".split(".")[1]:
            return x
    return lo


def shift_round_levels(side: str, levels: list, offset: float, rnd=None) -> list:
    """Dời mức Entry 1 SỐ CHẴN (giá tròn, vd 3648) ra số lẻ để khớp SỚM hơn (người dùng yêu cầu 11/12/2026: entry số chẵn
    hay bị quét rồi quay đầu, lệnh chờ không khớp). BUY cộng (3648 -> 3648.212), SELL trừ (3648 -> 3647.788).
    rnd có: khoảng dời ngẫu nhiên tối đa offset (odd_offset); không có: dời đúng offset.
    CHỈ Entry 1; Entry 2, 3... giữ theo bước giá cài đặt. Entry 1 đã lẻ (vd 3646.5) giữ nguyên. offset <= 0 = tắt."""
    out = list(levels)
    if not offset or offset <= 0 or not out:
        return out
    sgn = 1.0 if side == "BUY" else -1.0
    if abs(out[0] - round(out[0])) < 1e-6:
        off = odd_offset(offset, rnd) if rnd is not None else offset
        out[0] = round(out[0] + sgn * off, 3)
    return out
