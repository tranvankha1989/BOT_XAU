"""
trading_modules/param_rules.py
Luật kiểm tra thông số người dùng nhập trên Menu (18/12/2026: bỏ bot tự động -> chỉ còn ô Mục 1 và Mục 5 Telegram).
CHỈ dùng cho giao diện (tô đỏ ô sai, tô cam ô cần lưu ý, chặn nút Lưu): KHÔNG đổi luật giao dịch.
Hàm thuần, không Tk, không MT5.
"""

# Tên ngắn hiển thị trong thông báo
PARAM_NAMES = {
    "chart_view_bars": "Số nến hiển thị trên biểu đồ",
}

# Ô số: khóa -> (kiểu, cận dưới, được bằng cận dưới?, cận trên hoặc None). "int" = số nguyên (code đọc bằng int()).
NUMERIC_RULES = {
    "chart_view_bars": ("int", 20, True, 400),
}

# Đặt 0 = Tắt luôn hợp lệ
ZERO_IS_OFF = frozenset()

# Thông số con: cha tắt (bỏ tích, hoặc = 0 với cha là số) thì ô con bị khóa trên Menu -> không kiểm tra ô con
PARENT_OF = {}
NUMERIC_PARENTS = frozenset()


def _issue(level: str, keys, msg: str) -> dict:
    return {"level": level, "keys": tuple(keys), "msg": msg}


def _to_bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on", "bật")
    return bool(v)


def _is_on(cfg: dict, key: str) -> bool:
    """Cha đang bật? Giống Menu: ô số đang gõ dở (không đọc được) coi như bật; thiếu khóa coi như bật."""
    if key not in cfg:
        return True
    v = cfg.get(key)
    if key in NUMERIC_PARENTS:
        try:
            return float(str(v).strip()) > 0
        except (TypeError, ValueError):
            return True
    return _to_bool(v)


def _parse_number(raw, typ: str):
    """Đọc ô số như code (float()/int()). Trả (số, lỗi): lỗi là None, "empty", "nan", "int"."""
    if isinstance(raw, bool):
        return None, "nan"
    if isinstance(raw, (int, float)):
        x = float(raw)
        if x != x or x in (float("inf"), float("-inf")):
            return None, "nan"
        if typ == "int" and not x.is_integer():
            return None, "int"
        return x, None
    s = "" if raw is None else str(raw).strip()
    if not s:
        return None, "empty"
    if typ == "int":
        try:
            return float(int(s)), None
        except ValueError:
            try:
                float(s)
                return None, "int"
            except ValueError:
                return None, "nan"
    try:
        x = float(s)
    except ValueError:
        return None, "nan"
    if x != x or x in (float("inf"), float("-inf")):
        return None, "nan"
    return x, None


def _shown_value(raw) -> str:
    """Giá trị người dùng đang nhập, để ghi vào câu báo (cắt bớt nếu quá dài)."""
    s = "" if raw is None else str(raw).strip()
    return s if len(s) <= 20 else s[:20] + "…"


def _bound_text(lo, lo_incl: bool, hi) -> str:
    if hi is not None:
        return f"phải từ {lo:g} đến {hi:g}" if lo_incl else f"phải lớn hơn {lo:g} và không quá {hi:g}"
    if lo == 0:
        return "không được âm" if lo_incl else "phải lớn hơn 0"
    return f"phải từ {lo:g} trở lên" if lo_incl else f"phải lớn hơn {lo:g}"


def _conflict_issues(cfg: dict, vals: dict) -> list:
    """Ô chữ và xung đột giữa các ô (chỉ khi các khóa liên quan có trong cfg)."""
    out = []
    if "symbol" in cfg and not str(cfg.get("symbol") or "").strip():
        out.append(_issue("error", ("symbol",), "Mã trên MT5 (Symbol): chưa nhập, biểu đồ và lệnh tay của tab này không chạy."))
    if "telegram_enabled" in cfg and _to_bool(cfg.get("telegram_enabled")):
        miss = [n for k, n in (("telegram_bot_token", "Bot Token"),) if k in cfg and not str(cfg.get(k) or "").strip()]
        # ID nhóm chat được để trống: khi đó bot gửi riêng cho 'ID người điều khiển' (19/11/2026); thiếu cả hai mới báo
        if ("telegram_chat_id" in cfg and not str(cfg.get("telegram_chat_id") or "").strip()
                and not str(cfg.get("telegram_admin_ids") or "").strip()):
            miss.append("ID nhóm chat hoặc ID người điều khiển")
        if miss:
            out.append(_issue("warn", ("telegram_enabled", "telegram_bot_token", "telegram_chat_id", "telegram_admin_ids"),
                              f"Đã bật Telegram nhưng chưa nhập {' và '.join(miss)}: bot sẽ không gửi/nhận tin."))
    return out


def validate_param_values(cfg: dict) -> list:
    """Kiểm tra bộ thông số (giá trị dạng chuỗi/bool như ô nhập). Trả danh sách vấn đề
    {"level": "error"|"warn", "keys": (khóa,...), "msg": câu báo}:
    - error: ô nhập sai -> tô đỏ, chặn nút Lưu.
    - warn: hợp lệ nhưng dễ hiểu nhầm -> tô cam, không chặn."""
    cfg = cfg if isinstance(cfg, dict) else {}
    issues = []
    vals = {}
    for key, (typ, lo, lo_incl, hi) in NUMERIC_RULES.items():
        if key not in cfg:
            continue
        parent = PARENT_OF.get(key)
        if parent is not None and not _is_on(cfg, parent):
            continue
        name = PARAM_NAMES.get(key, key)
        x, err = _parse_number(cfg.get(key), typ)
        if err == "empty":
            issues.append(_issue("error", (key,), f"{name}: chưa nhập."))
            continue
        shown = _shown_value(cfg.get(key))
        if err == "int":
            issues.append(_issue("error", (key,), f"{name}: đang nhập '{shown}', phải là số nguyên (VD 2)."))
            continue
        if err is not None:
            issues.append(_issue("error", (key,), f"{name}: đang nhập '{shown}', phải là số (dùng dấu chấm, VD 1.5)."))
            continue
        if key in ZERO_IS_OFF and x == 0:
            vals[key] = x
            continue
        if x < lo or (x == lo and not lo_incl) or (hi is not None and x > hi):
            issues.append(_issue("error", (key,), f"{name}: đang nhập {shown}, {_bound_text(lo, lo_incl, hi)}."))
            continue
        vals[key] = x
    issues.extend(_conflict_issues(cfg, vals))
    return issues
