import os
import sys
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

os.chdir(os.path.dirname(os.path.abspath(__file__)))

import json
import re
import math
import random
import time
import types
import queue
import shutil
import subprocess
import ctypes
import traceback
import threading
import calendar
import urllib.request
import urllib.error
from typing import Optional
from datetime import datetime, timedelta, timezone, date
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import numpy as np
import pandas as pd


def _load_packed_trading_modules():
    """Chế độ đóng gói (launcher + core_engine.bin): các module trading_modules.* nằm trong container nhị phân của launcher.
    Nạp chúng TRƯỚC khi import (tương thích cả launcher cũ). Chạy từ mã nguồn thì không có container -> bỏ qua."""
    try:
        raw = getattr(sys.modules.get("__main__"), "_CONTAINER_RAW_DICT", None)
        if not raw:
            return
        import marshal
        names = sorted((k for k in raw if k == "trading_modules" or k.startswith("trading_modules.")),
                       key=lambda k: (k != "trading_modules", k))
        for k in names:
            m = sys.modules.get(k)
            if m is not None and not getattr(m, "_packed_loaded", False):
                exec(marshal.loads(raw[k]), m.__dict__)
                m._packed_loaded = True
    except Exception:
        pass


_load_packed_trading_modules()
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.patches import Rectangle
from matplotlib.collections import LineCollection, PolyCollection

# Thử import MetaTrader5
try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False

# Múi giờ Việt Nam (UTC+7 / GMT+7) cố định để tính PnL và reset giới hạn ngày (không phụ thuộc giờ OS máy hay giờ Server MT5)
VN_TZ = timezone(timedelta(hours=7))

# Đường dẫn lưu cấu hình người dùng, Nhật ký (Logs) & Icon trong AppData (không tạo file phụ trong thư mục dự án)
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Kronos_MT5_Bot")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "user_settings.json")
DEFAULT_MT5_PATH = r"C:\Program Files\MetaTrader 5\terminal64.exe"  # đường dẫn cài đặt MT5 mặc định
INSTANCE_LOCK_FILE = os.path.join(SETTINGS_DIR, "app_instance.json")
LOG_DIR = os.path.join(SETTINGS_DIR, "logs")
ERROR_LOG_FILE = os.path.join(LOG_DIR, "app_error.log")
ICON_ICO_FILE = os.path.join(SETTINGS_DIR, "khatran_icon.ico")
ICON_PNG_FILE = os.path.join(SETTINGS_DIR, "khatran_icon.png")
_SINGLETON_MUTEX_HANDLE = None

try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KhaTran.Kronos.ScalpingBot.M5.v2")
except Exception:
    pass

BG_DARK = "#10141d"
PANEL_BG = "#19202c"
SECTION_HEADER_BG = "#232d3f"
TEXT_MAIN = "#eaecef"
TEXT_MUTED = "#8b98a9"
GOLD_ACCENT = "#f0b90b"
GREEN_UP = "#0ecb81"
RED_DOWN = "#f6465d"
CYAN_LIVE = "#00e5ff"

# =============================================================================
# TỪ ĐIỂN HƯỚNG DẪN CHI TIẾT CÁC THÔNG SỐ CÀI ĐẶT (PARAM HELP GUIDE)
# Hiển thị khi người dùng bấm vào biểu tượng chấm hỏi tròn [?] cạnh mỗi thông số
# =============================================================================
PARAM_HELP_GUIDE = {
    # ─── MỤC 1: CÀI ĐẶT CƠ BẢN ───
    "symbol": {
        "title": "Mã trên MT5 của tab đang mở (Vàng / BTC)",
        "what_is_it": "Mã dùng cho biểu đồ, lệnh tay và copy kèo của tab đang mở (nút Vàng / BTC trên thanh biểu đồ). Tên mã khai báo trên sàn MT5 (ví dụ: XAUUSD, XAUUSDm, BTCUSD, EURUSD, GBPUSD...). Ký tự đuôi như 'm', 'c', 'pro' phụ thuộc vào loại tài khoản và sàn môi giới (Exness, ICMarkets, XM...).",
        "how_to_set": "- Kiểm tra chính xác tên mã hiển thị trong cửa sổ Market Watch trên MT5 của bạn.\n- Tài khoản Standard Exness: Nhập 'XAUUSDm'. Tài khoản Pro/Zero: Nhập 'XAUUSD'.\n- Mỗi tab Vàng / BTC nhớ mã riêng."
    },
    "mt5_path": {
        "title": "Đường dẫn MT5 (terminal64.exe)",
        "what_is_it": "Vị trí chương trình MetaTrader 5 mà bot sẽ mở và kết nối. Bot dùng tài khoản đang đăng nhập trên MT5 này (DEMO hay THẬT tùy bạn đăng nhập).",
        "how_to_set": "- Mặc định: C:\\Program Files\\MetaTrader 5\\terminal64.exe\n- Nếu cài MT5 ở thư mục khác (vd. bản MT5 riêng của Exness): bấm chuột phải biểu tượng MT5 > Open file location, rồi dán đường dẫn đầy đủ tới terminal64.exe vào đây và bấm Kết nối MT5.\n- Đường dẫn sai/không tồn tại: bot tự tìm MT5 đang chạy trên máy."
    },

    "manual_be": {
        "title": "Quản lý lệnh vào tay: tự dời SL về BE+",
        "what_is_it": "Bật/tắt RIÊNG từng mã (Vàng, BTC, Dầu), không phụ thuộc bot đang chạy hay dừng (chỉ cần app mở và kết nối MT5). Bot theo dõi lệnh bạn tự vào bằng tay trên MT5 (máy tính hoặc điện thoại, Magic = 0) của mã đặt ở tab XAUUSD (Vàng), tab BTCUSD (BTC) và ô 'Mã trên MT5' của Dầu. Khi lệnh tay đã lãi đạt 'Mức kích hoạt' (mặc định 1R), bot dời SL về Entry + 'Giá BE+'.\n- 1R = khoảng cách từ giá vào tới SL đầu tiên bot thấy trên lệnh (SL còn ở vùng lỗ).\n- Lệnh tay KHÔNG đặt SL: ô 'SL tự đặt' > 0 thì bot đặt SL sao cho chạm SL lỗ đúng số USD đó theo lot của lệnh; = 0 thì bot bỏ qua lệnh.\n- Ô 'Chốt lời' > 0: lệnh nào lãi từ số USD đó trở lên thì bot đóng lệnh đó.\n- Mỗi lệnh bot chỉ dời SL 1 lần; sau đó bạn tự sửa SL thế nào bot cũng không đụng lại.\n- Ngoài 'Chốt lời', bot không đóng lệnh tay; không sửa TP, không nới SL ra xa. Lệnh của bot và lệnh của EA khác (Magic khác 0) không bị ảnh hưởng.",
        "how_to_set": "- TẮT (Mặc định).\n- BẬT khi bạn có vào lệnh tay và muốn bot giữ hòa vốn giúp."
    },
    "manual_be_trigger_r": {
        "title": "Mức kích hoạt lệnh tay (R)",
        "what_is_it": "Lệnh tay lãi được bao nhiêu R thì bot dời SL về Entry + BE+. 1R = khoảng cách giá vào tới SL ban đầu của lệnh tay.",
        "how_to_set": "- 1.0 (Mặc định): lãi bằng đúng phần rủi ro thì dời (VD SL cách 3 giá, lãi 3 giá thì dời).\n- Muốn dời sớm hơn: 0.8. Phải lớn hơn 0."
    },
    "manual_be_trigger_price": {
        "title": "Dời BE lệnh tay khi lãi (pip)",
        "what_is_it": "Lệnh tay lãi được bao nhiêu PIP (tính từ Entry) thì bot dời SL về Entry + BE+. Vàng 1 giá = 10 pip (theo ô '1 pip = ? giá'). VD 30 pip: BUY vào 2650, giá lên 2653 thì dời SL. Chữ nhỏ cạnh ô cho biết bằng bao nhiêu giá. Lệnh chưa có SL: cần ô 'SL tự đặt' > 0 (bot đặt SL trước rồi mới dời BE). Đặt được qua Telegram: 'set be30'.",
        "how_to_set": "- Vàng 30 pip, BTC 100 pip, Dầu 10 pip (Mặc định). Phải lớn hơn 0.\n- Telegram (chủ bot): 'set sl10' = SL tự đặt 10 USD, 'set be30' = dời BE khi lãi 30 pip, 'set tp5' = chốt lời 5 USD; gộp được 'set sl10 be30 tp5'; 'set on' / 'set off' = bật/tắt; mặc định là Vàng, BTC / Dầu thêm chữ btc / dau (vd 'set btc sl10', 'set dau on be10'); gõ 'set' để xem cả 3 mã."
    },
    "manual_trail_usd": {
        "title": "Trượt SL lệnh tay theo lãi (USD)",
        "what_is_it": "Bảo vệ phần lãi của lệnh tay theo bậc USD. VD đặt 2: lãi 2 USD -> SL về Entry + BE+; lãi 4 USD -> SL khóa 2 USD; lãi 6 USD -> khóa 4 USD... SL luôn đi sau phần lãi khoảng 1 bậc, chỉ nhích theo chiều có lãi, không lùi.\n- Nếu ô Chốt lời (USD) > 0: chạm Chốt lời KHÔNG đóng lệnh, trượt chỉ bắt đầu SAU mốc đó. VD Chốt lời 50, bậc 10: lãi dưới 60 chỉ có dời BE; lãi 60 -> SL khóa 50 USD; lãi 70 -> khóa 60 USD... Ô này = 0 thì chạm Chốt lời đóng ngay như cũ.\n- Bot tự đổi USD ra khoảng giá theo lot từng lệnh (tính theo giá, không tính phí/swap). Bạn tự kéo SL cao hơn thì bot không kéo xuống. Lệnh GIỮ (/giu) và lệnh bạn đã bỏ SL bot đặt thì bot không đụng.",
        "how_to_set": "- 0 = TẮT (Mặc định).\n- Nên đặt khoảng nửa số USD của ô Chốt lời; bậc quá nhỏ so với dao động của mã thì dễ bị quét sớm.\n- Telegram: 'set tr2' (Vàng), 'set btc tr2', 'set dau tr2'; 'tr0' = tắt."
    },
    "manual_notify": {
        "title": "Báo Telegram lệnh tay",
        "what_is_it": "Chọn những tin bot gửi Telegram cho lệnh tay (Vàng, BTC, Dầu):\n- Chỉ báo đóng lệnh: mỗi lệnh 1 tin 1 dòng khi lệnh đóng (lãi/lỗ, giá vào -> ra, lý do).\n- Báo tất cả: thêm tin đặt SL, dời BE như trước.\n- Tắt: không gửi gì, chỉ ghi nhật ký trên app.\nKhông ảnh hưởng tin copy kèo, cảnh báo giá, báo cáo.",
        "how_to_set": "- Chỉ báo đóng lệnh (Mặc định).\n- Telegram: 'set bao dong' / 'set bao het' / 'set bao tat'."
    },
    "manual_own_only": {
        "title": "Chỉ quản lý lệnh chưa có SL/TP",
        "what_is_it": "BẬT: lệnh tay nào lúc bot thấy lần đầu đã có SL hoặc TP (bạn tự đặt) thì bot để yên hoàn toàn: không dời BE, không trượt SL, không chốt lời, không gánh. Bot chỉ quản lý lệnh vào chưa có cả SL lẫn TP. Lệnh bot đang quản lý (lúc đầu chưa có SL/TP) mà bạn kéo SL hoặc TP trên MT5 thì bot VẪN quản lý theo mức mới bạn kéo; muốn bot thôi đụng lệnh đó thì gõ /giu <số lệnh> trên Telegram. Lệnh có SL/TP từ đầu mà muốn bot quản lý: gõ /quanly <số lệnh>. SL do bot tự đặt / tự dời không tính là bạn sửa (bot nhớ trong file, tắt mở app vẫn đúng).\n- Lưu ý: lệnh đang mở từ trước bản cập nhật mà đã có SL (kể cả SL bot đặt trước đó) thì bot coi là lệnh có SL và để yên.\n- TẮT: bot quản lý mọi lệnh tay như cũ.",
        "how_to_set": "- BẬT (Mặc định).\n- Telegram: 'set rieng on' / 'set rieng off' (Vàng), 'set btc rieng on', 'set dau rieng on'."
    },
    "manual_cover": {
        "title": "Lệnh lãi gánh SL lệnh vào sau",
        "what_is_it": "Khi đang có lệnh tay lãi mà bạn vào thêm lệnh cùng chiều, bot kéo SL của lệnh đang lãi nhiều nhất lên chỗ khóa được số lãi bằng số USD các lệnh vào sau sẽ lỗ nếu chạm SL của chúng (cộng thêm BE+). Giá quay đầu thì lệnh lãi bù đúng lệnh lỗ, cả nhóm hòa vốn.\n- Mỗi lệnh vẫn tự dời BE / trượt SL / chốt lời như cũ; lệnh lãi lấy mức SL cao hơn giữa trượt SL và gánh. SL lệnh vào sau giữ nguyên.\n- Lãi chưa đủ để gánh thì bot chờ, không kéo nửa chừng.\n- Lệnh vào sau phải có SL (hoặc ô SL tự đặt > 0). Chỉ tính lệnh cùng chiều; lệnh GIỮ (/giu) không tính. Chỉ ghi nhật ký, không báo Telegram.",
        "how_to_set": "- TẮT (Mặc định).\n- Telegram: 'set gop on' / 'set gop off' (Vàng), 'set btc gop on', 'set dau gop on'."
    },
    "manual_pip": {
        "title": "1 pip = ? giá",
        "what_is_it": "Cỡ 1 pip của mã này tính theo giá. Các ô Mục 3, Mục 4 (Copy kèo dùng cỡ pip của Vàng) gõ theo PIP, bot đổi ra giá theo ô này. Chữ nhỏ '=... giá' cạnh mỗi ô là giá trị bot dùng thật.\n- Đổi ô này thì số pip trên các ô hiện lại theo cỡ mới, mức giá bot dùng KHÔNG đổi.",
        "how_to_set": "- Vàng 0.1 (1 giá = 10 pip), BTC 1, Dầu 0.01 (Mặc định).\n- Sàn tính pip khác thì sửa theo sàn."
    },
    "manual_be_plus": {
        "title": "BE+ cho lệnh tay (pip)",
        "what_is_it": "Số pip cộng thêm vào Entry khi dời SL lệnh tay (BUY: Entry + số này, SELL: Entry - số này) để lệnh chạm SL vẫn có lãi nhỏ bù phí. Riêng cho lệnh tay, không dùng chung ô 'Giá lãi nhỏ cộng vào Entry khi BE+' của bot.",
        "how_to_set": "- Vàng 2 pip (= 0.2 giá), BTC 5 pip, Dầu 2 pip (Mặc định).\n- 0 = dời SL về đúng Entry. Không được âm."
    },
    "manual_auto_sl": {
        "title": "SL tự đặt cho lệnh tay chưa có SL (USD)",
        "what_is_it": "Lệnh tay vào mà CHƯA đặt SL thì bot tự đặt SL sao cho nếu chạm SL thì lệnh lỗ đúng số USD này, tính theo lot của lệnh: BUY đặt SL thấp hơn giá vào, SELL đặt SL cao hơn giá vào. VD vàng 0.01 lot, ô = 10 USD: BUY vào 3800 thì SL = 3790; lệnh 0.1 lot thì SL = 3799. TP giữ nguyên.\n- Sau khi đặt, 1R của lệnh = khoảng giá tới SL này, nên phần tự dời SL về BE+ chạy tiếp như lệnh có SL.\n- Mỗi lệnh bot chỉ đặt 1 lần; bạn tự xóa SL đó thì bot không đặt lại.\n- Lệnh đã lỗ quá số USD này (SL sẽ nằm sai phía) thì bot KHÔNG đặt và ghi nhật ký nhắc bạn tự đặt SL.\n- Số lỗ thật có thể lệch vài cent do trượt giá, chưa tính phí/qua đêm.",
        "how_to_set": "- 0 = Tắt (Mặc định): lệnh tay không có SL bot bỏ qua.\n- Ví dụ: 10 = mỗi lệnh lỗ tối đa khoảng 10 USD. Không được âm.\n- Bản 1.3.56 ô này tính theo GIÁ; từ bản này tính theo USD nên số cũ không chép sang, cần gõ lại."
    },
    "manual_tp_usd": {
        "title": "Chốt lời lệnh tay theo USD",
        "what_is_it": "Lệnh tay nào đang lãi (cột Lợi nhuận trên MT5) từ số USD này trở lên thì bot đóng lệnh đó ngay. Tính RIÊNG từng lệnh, không cộng dồn các lệnh. VD ô = 10: lệnh lãi 10.05 USD thì bot đóng.\n- Nếu ô Trượt SL mỗi bậc lãi > 0: chạm Chốt lời KHÔNG đóng mà để SL trượt tiếp (VD Chốt lời 50, bậc 10: lãi 60 -> SL khóa 50, lãi 70 -> khóa 60).\n- Chỉ chạy khi ô BẬT quản lý lệnh tay của mã đó đang tích.\n- Lệnh đóng bằng giá thị trường nên số lãi thật có thể lệch vài cent so với lúc bot thấy.",
        "how_to_set": "- 0 = Tắt (Mặc định).\n- Ví dụ: 10 = lãi 10 USD là chốt. Không được âm."
    },
    "manual_symbol": {
        "title": "Mã dầu trên MT5",
        "what_is_it": "Tên mã dầu đúng như trong Market Watch của MT5 (Exness: USOILm). Dầu chỉ có quản lý lệnh tay. Bot chỉ xét lệnh bạn tự vào (Magic = 0) của đúng mã này; lệnh dầu tay cũng hiện ở tab LỆNH TAY, Báo cáo Telegram và tab Lịch sử (chọn Mã USOIL).",
        "how_to_set": "- USOILm (Mặc định, tài khoản Exness có đuôi m).\n- Sàn khác thì gõ đúng tên mã của sàn đó (vd USOIL, XTIUSD).\n- Giá BE+ của dầu tính theo giá dầu: 0.02 (Mặc định) = 2 cent."
    },
    "sigcopy_enabled": {
        "title": "Copy kèo từ nhóm Telegram",
        "what_is_it": "Bot đọc tin bắn kèo của admin trong một nhóm Telegram (vd 'Sell / Entry 3621 3623 / SL 3633 / TP 3610 - 3566') và tự vào lệnh Vàng (mã tab XAUUSD) theo tin đó.\n- Bot KHÔNG BAO GIỜ gửi tin vào nhóm bắn kèo; mọi thông báo gửi vào 'ID nhóm chat' của bạn (Mục 2) hoặc chat riêng.\n- Chỉ vào khi đọc rõ chiều BUY/SELL, giá vào và SL đúng phía. TP nằm sai phía bị bỏ.\n- Lệnh copy có Magic riêng (20261201): bot AI và tab LỆNH TAY không đụng tới.\n- Chạy cả khi bot AI đang dừng, chỉ cần app mở, Telegram bật (Mục 2) và kết nối MT5.",
        "how_to_set": "- Trước tiên: @BotFather -> /setprivacy -> chọn bot -> Disable, rồi xóa bot khỏi nhóm và thêm lại.\n- Thử trên tài khoản DEMO vài ngày, xem bot đọc tin có đúng không rồi mới dùng tài khoản thật.\n- Mặc định TẮT."
    },
    "sigcopy_group_id": {
        "title": "ID nhóm bắn kèo",
        "what_is_it": "ID của nhóm Telegram có admin bắn kèo (số âm, dạng -100...). Khác với 'ID nhóm chat' ở Mục 2 (nhóm riêng của bạn nhận thông báo).",
        "how_to_set": "- Để trống rồi bật Telegram: khi có tin trong nhóm, nhật ký app ghi dòng '[Copy kèo] Bot đang ở nhóm ... ID -100...' -> chép số đó dán vào đây.\n- KHÔNG dùng @getidsbot trong nhóm người khác (bot đó sẽ nhắn vào nhóm)."
    },
    "sigcopy_sender_ids": {
        "title": "ID người bắn kèo",
        "what_is_it": "Chỉ nhận kèo từ các ID Telegram này (cách nhau dấu phẩy). Tin của người khác trong nhóm bị bỏ qua.\n- Để trống: nhận kèo của MỌI admin nhóm (bot tự hỏi Telegram danh sách admin, 10 phút 1 lần) và tin admin gửi ẩn danh/kênh liên kết.",
        "how_to_set": "- Khi có tin của người không nằm trong danh sách, nhật ký app ghi tên + ID người đó: chép ID admin dán vào đây cho chắc."
    },
    "sigcopy_num_orders": {
        "title": "Số lệnh mỗi kèo",
        "what_is_it": "Mỗi tin kèo bot vào bao nhiêu lệnh (1-10). Dùng cùng ô TP 'Theo tin': lệnh 1 lấy TP1, lệnh 2 lấy TP2...",
        "how_to_set": "- 1 (Mặc định). Ví dụ kèo có 2 TP: đặt 2 lệnh để mỗi TP 1 lệnh.\n- Tin kèo có ghi '3 lệnh' / 'x3 lệnh' thì kèo đó vào đúng 3 lệnh (tối đa 10, nhiều hơn thì bỏ qua và dùng ô này)."
    },
    "sigcopy_lot": {
        "title": "Lot mỗi lệnh copy",
        "what_is_it": "Khối lượng của TỪNG lệnh copy. Tổng lot của 1 kèo = Lot x Số lệnh mỗi kèo.",
        "how_to_set": "- 0.01 (Mặc định). Tự làm tròn theo bước lot của sàn."
    },
    "sigcopy_tp_mode": {
        "title": "Cách đặt TP lệnh copy",
        "what_is_it": "- Theo tin: lệnh 1 lấy TP gần nhất, lệnh 2 lấy TP kế tiếp...; hết TP thì lệnh sau dùng TP cuối.\n- Tất cả lệnh lấy TP1: mọi lệnh lấy TP gần nhất.\n- Chốt 50% tại TP1, còn lại gồng lãi: không đặt TP cứng trên sàn; khi giá chạm TP1 bot ưu tiên đóng ceil(N/2) lệnh có Entry xấu nhất (5 đóng 3, 4 đóng 2, 3 đóng 2, 2 đóng 1; nếu chỉ có 1 lệnh thì cắt 50% lot). Các lệnh Entry đẹp còn lại giữ gồng tự do (TẮT trượt SL và KHÔNG quản lý TP) tới khi bạn tự đóng.\n- Không đặt TP: chỉ đặt SL (bạn tự đóng hoặc nhờ dời SL về Entry).\n- Kèo không có TP hợp lệ: lệnh vào không có TP.",
        "how_to_set": "- 'Theo tin' (Mặc định)."
    },
    "sigcopy_max_dev": {
        "title": "Lệch tối đa so với vùng vào (pip)",
        "what_is_it": "CHỈ dùng khi Cách vào = 'Vào ngay giá hiện tại' (cách vào lệnh chờ Limit thì ô này bị khóa, không có tác dụng: lệnh chờ khớp đúng giá đặt). Lúc nhận tin, giá hiện tại nằm trong vùng Entry hoặc cách vùng không quá số pip này thì bot vào ngay giá thị trường; xa hơn thì bỏ kèo (báo lý do).",
        "how_to_set": "- 20 pip = 2 giá vàng (Mặc định)."
    },
    "sigcopy_entry_mode": {
        "title": "Cách vào lệnh copy",
        "what_is_it": "- Từng mức Entry (lệnh chờ): lệnh 1 ở mức Entry giá chạm trước (SELL: mức thấp, BUY: mức cao), lệnh 2... sâu dần về phía SL. Mức nào giá đã chạm thì vào ngay; chưa tới thì đặt lệnh chờ Limit (kèm SL, TP). Lệnh chờ tự hủy khi quá 'Thời gian chờ khớp'. Giá đã chạy quá TP1 vẫn đặt lệnh chờ, đợi giá quay về vùng Entry. Kèo trùng (cùng chiều, SL, TP1) đang còn lệnh thì không vào thêm.\n- Vào ngay giá hiện tại: mọi lệnh vào ngay nếu giá lệch vùng Entry không quá ô 'Lệch tối đa', xa hơn thì bỏ kèo.\n- Tự hủy chỉ chạy khi app mở: tắt app thì lệnh chờ vẫn nằm trên MT5 và vẫn có thể khớp.",
        "how_to_set": "- 'Từng mức Entry (lệnh chờ)' (Mặc định). Ví dụ 'Sell Entry 3626 3628' + 2 lệnh: lệnh 1 chờ 3626, lệnh 2 chờ 3628.\n- Hủy mọi lệnh chờ từ xa: gõ /copy_cancel trên Telegram."
    },
    "sigcopy_entry_step": {
        "title": "Bước giữa các lệnh copy (pip)",
        "what_is_it": "Khoảng cách giữa các mức vào của 1 kèo, tính theo pip.\n- 0 = theo Entry admin: chia đều trong vùng Entry của tin (2 lệnh: đúng 2 mức admin ghi).\n- Lớn hơn 0: lệnh 1 ở mức Entry đầu, lệnh 2 cách thêm số pip này về phía SL, lệnh 3 cách 2 lần... (có thể ra ngoài vùng của admin). Mức nào quá sát SL thì bỏ các lệnh còn lại.",
        "how_to_set": "- 0 (Mặc định). Ví dụ SELL Entry 3626, 3 lệnh, bước 15 pip (= 1.5 giá): vào ở 3626, 3627.5, 3629."
    },
    "sigcopy_round_offset": {
        "title": "Dời Entry số chẵn ra số lẻ (pip)",
        "what_is_it": "Admin hay ghi Entry số chẵn (vd 3648). Giá hay quét sát số chẵn rồi quay đầu nên lệnh chờ đúng 3648 không khớp. Ô này dời Entry 1 (lệnh đầu tiên) đi một chút để khớp SỚM hơn: BUY cộng thêm (3648 thành 3648.212), SELL trừ bớt (3648 thành 3647.788). Mỗi kèo bot tự chọn ngẫu nhiên khoảng dời có 3 chữ số lẻ không có số 0 (vd 0.123, 0.212 giá), từ 0.111 giá tới số trong ô. Entry 2, 3... vẫn theo bước cài đặt. Entry 1 đã lẻ (vd 3646.5) giữ nguyên. SL, TP không đổi.",
        "how_to_set": "- 3 pip = 0.3 giá vàng (Mặc định): dời ngẫu nhiên 0.111 tới 0.3 giá. Muốn có cả số như 0.434 thì đặt 5 pip. 0 = tắt, đặt đúng mức admin ghi. Tối đa 50 pip."
    },
    "sigcopy_pending_hours": {
        "title": "Thời gian chờ khớp lệnh chờ",
        "what_is_it": "Lệnh chờ copy kèo quá số giờ này chưa khớp thì bot tự hủy (tính theo giờ server MT5). 0 = không bao giờ tự hủy.",
        "how_to_set": "- 2 (Mặc định). Tối đa 72."
    },
    "sigcopy_cancel_on_tp1": {
        "title": "Hủy lệnh chờ còn lại khi chạm TP1 / lệnh 1 dời BE",
        "what_is_it": "Bật: kèo đã có lệnh KHỚP mà giá chạm TP1, hoặc lệnh của kèo đã dời SL về Entry (tự dời, nút Dời BE hay tin BE của admin) thì bot hủy các lệnh chờ CÒN LẠI của cùng kèo đó. Kèo chưa khớp lệnh nào thì vẫn chờ như cũ (kể cả khi giá đã vượt TP1).\nTắt: lệnh chờ chỉ hủy khi quá thời gian chờ.",
        "how_to_set": "- Tắt (Mặc định). Nên bật để Entry 2 không khớp muộn sau khi kèo đã xong."
    },
    "sigcopy_admin_buttons": {
        "title": "Cho admin nhóm bấm nút copy kèo",
        "what_is_it": "Bật: admin trong nhóm Telegram của bạn (ô 'ID nhóm chat' Mục 2) bấm được các nút Dời BE / Chốt 50% / Đóng hết / Đóng/Hủy BUY / Đóng/Hủy SELL (Đóng hết đóng cả lệnh copy kèo + lệnh tay Vàng và hủy lệnh chờ; Đóng/Hủy BUY, SELL chỉ làm với lệnh và lệnh chờ đúng chiều đó). Tin báo kết quả ghi tên người bấm. Tắt: chỉ người có ID ở ô 'ID người điều khiển' Mục 2 bấm được. Bật/tắt bot và các lệnh khác luôn chỉ người có ID.",
        "how_to_set": "- Tắt (Mặc định)."
    },
    "sigcopy_all_buttons": {
        "title": "Cho MỌI thành viên nhóm bấm nút copy kèo",
        "what_is_it": "Bật: BẤT KỲ ai trong nhóm Telegram của bạn (ô 'ID nhóm chat' Mục 2) bấm được các nút Dời BE / Chốt 50% / Đóng hết / Đóng/Hủy BUY / Đóng/Hủy SELL dưới tin bot gửi trong nhóm đó, không cần là admin. Đóng hết đóng cả lệnh copy kèo + lệnh tay Vàng và hủy lệnh chờ; Đóng/Hủy BUY, SELL chỉ làm với chiều đó. Tin báo kết quả ghi tên người bấm. Bật/tắt bot và các lệnh khác vẫn chỉ người có ID ở ô 'ID người điều khiển'.",
        "how_to_set": "- Tắt (Mặc định). Chỉ bật khi nhóm toàn người tin cậy: thành viên mới vào nhóm cũng bấm Đóng hết được."
    },
    "sigcopy_follow_be_msg": {
        "title": "Làm theo tin dời BE của admin",
        "what_is_it": "Bật: admin nhắn kiểu 'SL BE', 'dời SL về entry', 'BE', 'hòa vốn' (trong nhóm, hoặc bạn chuyển tiếp vào chat riêng với bot) thì bot làm như bấm nút Dời BE cho mọi lệnh copy đang mở: lệnh đang lãi đủ xa thì dời SL về Entry + BE+; lệnh đang lỗ thì dời TP về Entry + BE+ (giá quay về hòa vốn là thoát lệnh).",
        "how_to_set": "- Tắt (Mặc định)."
    },
    "sigcopy_be_mode": {
        "title": "Dời SL về Entry (lệnh copy)",
        "what_is_it": "- Khi giá chạm TP1: giá đi tới TP gần nhất của kèo thì mọi lệnh copy còn mở của kèo đó dời SL về Entry + BE+.\n- Khi lãi đạt số giá: lệnh nào lãi đủ số giá ở ô 'Số giá lãi để dời BE' (vd 5 = giá đi có lợi 5 USD với Vàng) thì RIÊNG lệnh đó dời SL về Entry + BE+, lệnh khác chưa đủ thì chờ.\n- Khi lãi đạt 1R: lệnh lãi bằng khoảng Entry tới SL thì dời SL về Entry + BE+.\n- Tắt: giữ nguyên SL của kèo.\nMỗi lệnh dời 1 lần; SL đã ở Entry trở lên thì không đụng.",
        "how_to_set": "- 'Khi giá chạm TP1' (Mặc định)."
    },
    "sigcopy_be_price": {
        "title": "Số pip lãi để dời BE (lệnh copy)",
        "what_is_it": "Chỉ dùng khi 'Dời SL về Entry' = 'Khi lãi đạt số giá'. Lệnh copy nào có giá đi có lợi từ số pip này trở lên (tính từ giá vào của chính lệnh đó) thì bot dời SL lệnh đó về Entry + BE+, mỗi lệnh 1 lần. TP1, TP2 của từng lệnh giữ nguyên.",
        "how_to_set": "- 50 pip = 5 giá vàng (Mặc định)."
    },
    "sigcopy_be_plus": {
        "title": "BE+ (lệnh copy, pip)",
        "what_is_it": "Khi dời SL về Entry, đặt SL cách Entry thêm số pip này về phía có lãi (che phí spread).",
        "how_to_set": "- 2 pip = 0.2 giá vàng (Mặc định)."
    },
    "sigcopy_trail_price": {
        "title": "Trượt SL sau TP (lệnh copy, pip)",
        "what_is_it": "Lớn hơn 0: lệnh copy KHÔNG đặt TP trên sàn; bot nhớ TP của từng lệnh (lệnh 1 TP1, lệnh 2 TP2... theo ô TP) và chỉ kéo SL khi giá chạy QUÁ TP đó. Mỗi lần giá đi thêm 1 bước thì SL khóa thêm 1 bước.\nVí dụ: TP1 cách Entry 100 pip, bước 20 pip: giá đi 120 -> SL khóa 100; giá đi 140 -> SL khóa 120; SL chỉ nhích lên, không lùi.\n- Lệnh không có TP (ô TP = Không đặt TP) thì lấy TP1 của kèo làm mốc; kèo không có TP thì trượt từ Entry (bước 1 SL về Entry + BE+).\n- Lệnh copy đang mở có TP trên sàn khi bạn bật ô này: bot bỏ TP trên sàn và lấy TP đó làm mốc.\n- Lưu ý: tắt app / mất mạng thì lệnh không tự chốt lời, chỉ còn SL trên sàn. Tắt ô này thì lệnh đang mở vẫn không có TP.",
        "how_to_set": "- 0 = Tắt (Mặc định).\n- Vàng: 20 pip = mỗi bước 2 giá."
    },


    "chart_view_bars": {
        "title": "Số nến hiển thị trên biểu đồ",
        "what_is_it": "Số cây nến biểu đồ hiện ra lúc mở app, đổi tab, đổi khung hoặc nháy đúp để Reset. Ít nến thì mỗi nến rộng và cao hơn, dễ nhìn; nhiều nến thì thấy được quãng dài hơn. Chỉ đổi cách hiển thị, không ảnh hưởng bot vào lệnh.",
        "how_to_set": "- 110 (Mặc định).\n- Muốn nến cao, to hơn: 60 - 90.\n- Muốn xem quãng dài: 150 - 250.\n- Cho phép từ 20 đến 400. Lăn chuột trên biểu đồ vẫn phóng to / thu nhỏ tạm thời như cũ."
    },

    # ─── MỤC 5: THÔNG BÁO & ĐIỀU KHIỂN TELEGRAM ───
    "telegram_enabled": {
        "title": "Bật/Tắt kết nối Telegram",
        "what_is_it": "Kích hoạt tin báo lệnh tay / copy kèo và cho phép bạn ra lệnh từ xa bằng điện thoại qua Telegram.",
        "how_to_set": "- Tích chọn để bật tính năng."
    },
    "telegram_bot_token": {
        "title": "Telegram Bot Token",
        "what_is_it": "Mã bảo mật HTTP API của Bot Telegram do @BotFather cấp.",
        "how_to_set": "- Mở ứng dụng Telegram, tìm kiếm @BotFather, gửi lệnh /newbot để tạo bot và copy mã token dán vào đây."
    },
    "telegram_chat_id": {
        "title": "ID nhóm chat Telegram (có thể để trống)",
        "what_is_it": "ID nhóm Telegram mà bot gửi thông báo vào (số âm, dạng -5282444977 hoặc -100...).\n- Để TRỐNG: bot gửi tin RIÊNG cho 'ID người điều khiển' (ô bên dưới), không nói gì trong nhóm; người điều khiển gõ lệnh (/stats@tên_bot...) trong nhóm bot vẫn làm và trả lời vào chat riêng.\n- Vẫn dán được ID cá nhân (số dương) như bản cũ.",
        "how_to_set": "- Thêm @getidsbot (hoặc @RawDataBot) vào nhóm, lấy số 'id' của phần 'This chat' (có dấu -), dán vào đây; lấy xong xóa bot đó khỏi nhóm.\n- Không dùng nhóm: để trống và điền 'ID người điều khiển'."
    },
    "telegram_admin_ids": {
        "title": "ID người điều khiển (chỉ người này được ra lệnh)",
        "what_is_it": "ID tài khoản Telegram CÁ NHÂN được phép ra lệnh (bật/tắt copy kèo, set, cb, /giu, chốt 50...), kể cả khi gõ trong nhóm. Người khác trong nhóm chỉ xem được thông báo và Báo cáo.\n- Để trống: Chat ID là chat riêng thì như cũ (chính bạn); Chat ID là NHÓM (số âm) thì không ai ra lệnh được qua Telegram.\n- Có thể điền nhiều ID, cách nhau dấu phẩy. Bạn cũng nhắn riêng cho bot để điều khiển được.",
        "how_to_set": "- Nhắn riêng cho @getidsbot hoặc @userinfobot để lấy ID của bạn (số dương, dạng 123456789) rồi dán vào đây.\n- Không dán ID nhóm (số âm) vào ô này."
    },
}

def _base_profile_settings(symbol: str) -> dict:
    """Hồ sơ tab (18/12/2026, bỏ bot tự động): chỉ còn mã biểu đồ, khung, MT5, hiển thị và Telegram."""
    return {
        "symbol": symbol,
        "tf": "M5",
        "mt5_path": DEFAULT_MT5_PATH,
        "realtime_chart": True,
        "chart_view_bars": "110",
        "telegram_enabled": False,
        "telegram_bot_token": "",
        "telegram_chat_id": "",
        "telegram_admin_ids": "",
    }


DEFAULT_PROFILE_SETTINGS = {
    "XAUUSD": _base_profile_settings("XAUUSDm"),
    "BTCUSD": _base_profile_settings("BTCUSDm"),
}

# Trạng thái riêng từng tab (chỉ còn trạng thái xem biểu đồ)
PROFILE_STATE_ATTRS = (
    "user_zoomed",
    "saved_xlim",
    "saved_ylim",
)
AI_MANAGED_STATE_ATTRS = frozenset()


class ThinScrollbar(tk.Canvas):
    """Thanh cuộn dọc mảnh cho menu trái (24/11/2026, người dùng yêu cầu: thanh ttk to, lộ liễu).
    Con trượt 3px màu tối gần nền; rê chuột vào thì nở 6px và sáng lên; nội dung vừa khung thì ẩn hẳn.
    Kéo con trượt / bấm vào rãnh vẫn cuộn; con lăn chuột do nơi dùng tự gắn (_menu_bind_wheel)."""

    def __init__(self, master, command, bg, thumb="#2c3648", thumb_hover="#55688a", width=6):
        super().__init__(master, width=width, bg=bg, highlightthickness=0, bd=0)
        self._command = command
        self._thumb_colors = (thumb, thumb_hover)
        self._first, self._last = 0.0, 1.0
        self._hover = False
        self._drag_y = None
        self._drag_first = 0.0
        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last):
        """Gọi bởi yscrollcommand của Canvas (giống ttk.Scrollbar.set)."""
        try:
            self._first, self._last = float(first), float(last)
        except Exception:
            return
        self._redraw()

    def _thumb_span(self):
        h = max(1, self.winfo_height())
        y1 = int(self._first * h)
        y2 = max(y1 + 24, int(self._last * h))
        if y2 > h:
            y1, y2 = max(0, h - (y2 - y1)), h
        return y1, y2, h

    def _redraw(self):
        try:
            self.delete("thumb")
            if self._first <= 0.0 and self._last >= 1.0:
                return  # nội dung vừa khung: không cần cuộn -> ẩn
            active = self._hover or self._drag_y is not None
            y1, y2, _h = self._thumb_span()
            w = max(1, self.winfo_width())
            x1 = 0 if active else max(0, w - 3)
            self.create_rectangle(x1, y1, w, y2, fill=self._thumb_colors[1 if active else 0], outline="", tags="thumb")
        except Exception:
            pass

    def _set_hover(self, on):
        self._hover = on
        self._redraw()

    def _on_press(self, event):
        try:
            if self._first <= 0.0 and self._last >= 1.0:
                return
            y1, y2, h = self._thumb_span()
            if y1 <= event.y <= y2:
                self._drag_y = event.y
                self._drag_first = self._first
            else:
                # Bấm vào rãnh: nhảy con trượt về chỗ bấm
                self._command("moveto", event.y / h - (self._last - self._first) / 2)
        except Exception:
            pass

    def _on_drag(self, event):
        try:
            if self._drag_y is not None:
                h = max(1, self.winfo_height())
                self._command("moveto", self._drag_first + (event.y - self._drag_y) / h)
        except Exception:
            pass

    def _on_release(self, event):
        self._drag_y = None
        self._redraw()


class CollapsibleSection(tk.Frame):
    """Mục giao diện có thể thu gọn / sổ xuống theo kiểu Accordion (mặc định thu gọn)."""
    def __init__(self, parent, title: str, initially_open: bool = False, group_list: list = None, on_reset: callable = None):
        super().__init__(parent, bg=PANEL_BG)
        self.pack(fill=tk.X, pady=2)
        self.title = title
        self.is_open = initially_open
        self.group_list = group_list
        self.on_reset = on_reset
        if self.group_list is not None:
            self.group_list.append(self)

        self.header_frame = tk.Frame(self, bg=SECTION_HEADER_BG)
        self.header_frame.pack(fill=tk.X)

        self.header_btn = tk.Button(
            self.header_frame,
            text=self._get_header_text(),
            bg=SECTION_HEADER_BG,
            fg=GOLD_ACCENT,
            activebackground="#2d3a52",
            activeforeground=GOLD_ACCENT,
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            anchor="w",
            padx=8,
            pady=4,
            command=self.toggle
        )
        self.header_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Nút "↺ Mặc định" bên phải tiêu đề đã được ẩn theo yêu cầu; mỗi mục vẫn có nút khôi phục mặc định ở cuối mục.
        self.reset_btn = None

        self.content = tk.Frame(self, bg=PANEL_BG, padx=6, pady=3)
        if self.is_open:
            self.content.pack(fill=tk.X)

    def _get_header_text(self) -> str:
        arrow = "▾" if self.is_open else "▸"
        return f"{arrow}  {self.title}"

    def close_section(self):
        if self.is_open:
            self.is_open = False
            self.header_btn.config(text=self._get_header_text())
            self.content.pack_forget()

    def toggle(self):
        if not self.is_open and self.group_list is not None:
            for other in self.group_list:
                if other is not self:
                    other.close_section()
        self.is_open = not self.is_open
        self.header_btn.config(text=self._get_header_text())
        if self.is_open:
            self.content.pack(fill=tk.X)
        else:
            self.content.pack_forget()



class DatePickerDialog:
    """Cửa sổ Pop-up Lịch chọn ngày độc lập, thuần Tkinter không phụ thuộc bên ngoài."""
    def __init__(self, parent, initial_date=None, on_date_selected=None):
        self.parent = parent
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Chọn Ngày")
        self.dialog.configure(bg="#19202c")
        self.dialog.resizable(False, False)
        self.dialog.transient(parent)
        self.dialog.grab_set()

        self.on_date_selected = on_date_selected
        if isinstance(initial_date, str):
            try:
                self.curr_dt = datetime.strptime(initial_date.strip(), "%Y-%m-%d").date()
            except Exception:
                self.curr_dt = date.today()
        elif isinstance(initial_date, (datetime, date)):
            self.curr_dt = initial_date if isinstance(initial_date, date) else initial_date.date()
        else:
            self.curr_dt = date.today()

        self.sel_year = self.curr_dt.year
        self.sel_month = self.curr_dt.month
        self.selected_date = self.curr_dt

        # Thanh tiêu đề Tháng/Năm kèm nút chuyển tháng
        hdr = tk.Frame(self.dialog, bg="#10141d", padx=8, pady=6)
        hdr.pack(fill=tk.X)

        tk.Button(
            hdr, text="◀", bg="#232d3f", fg="#eaecef", relief=tk.FLAT, font=("Segoe UI", 9, "bold"),
            padx=6, pady=2, cursor="hand2", command=self._prev_month
        ).pack(side=tk.LEFT)

        self.lbl_month_year = tk.Label(
            hdr, text=f"Tháng {self.sel_month:02d} / {self.sel_year}",
            bg="#10141d", fg=GOLD_ACCENT, font=("Segoe UI", 10, "bold")
        )
        self.lbl_month_year.pack(side=tk.LEFT, expand=True)

        tk.Button(
            hdr, text="▶", bg="#232d3f", fg="#eaecef", relief=tk.FLAT, font=("Segoe UI", 9, "bold"),
            padx=6, pady=2, cursor="hand2", command=self._next_month
        ).pack(side=tk.RIGHT)

        # Hàng tiêu đề thứ trong tuần (T2 -> CN)
        days_frame = tk.Frame(self.dialog, bg="#19202c", padx=6, pady=4)
        days_frame.pack(fill=tk.X)

        day_names = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
        for idx, d_name in enumerate(day_names):
            fg_c = RED_DOWN if idx == 6 else (GOLD_ACCENT if idx == 5 else TEXT_MUTED)
            tk.Label(
                days_frame, text=d_name, width=4, bg="#19202c", fg=fg_c, font=("Segoe UI", 8, "bold")
            ).grid(row=0, column=idx, padx=2, pady=2)

        # Lưới các ngày trong tháng
        self.cal_grid_frame = tk.Frame(self.dialog, bg="#19202c", padx=6, pady=4)
        self.cal_grid_frame.pack(fill=tk.BOTH, expand=True)

        # Thanh nút dưới cùng (Hôm nay / Đóng)
        btn_bar = tk.Frame(self.dialog, bg="#10141d", padx=8, pady=6)
        btn_bar.pack(fill=tk.X)

        tk.Button(
            btn_bar, text="Hôm Nay", bg="#235c46", fg="#ffffff", font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT, padx=8, pady=2, cursor="hand2", command=self._select_today
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_bar, text="Đóng", bg="#232d3f", fg="#eaecef", font=("Segoe UI", 8),
            relief=tk.FLAT, padx=8, pady=2, cursor="hand2", command=self.dialog.destroy
        ).pack(side=tk.RIGHT)

        self._render_calendar()

        # Căn giữa cửa sổ con so với cửa sổ cha
        try:
            self.dialog.update_idletasks()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            w = self.dialog.winfo_width()
            h = self.dialog.winfo_height()
            x = px + max(0, (pw - w) // 2)
            y = py + max(0, (ph - h) // 2)
            self.dialog.geometry(f"+{x}+{y}")
        except Exception:
            pass

    def _prev_month(self):
        if self.sel_month == 1:
            self.sel_month = 12
            self.sel_year -= 1
        else:
            self.sel_month -= 1
        self._render_calendar()

    def _next_month(self):
        if self.sel_month == 12:
            self.sel_month = 1
            self.sel_year += 1
        else:
            self.sel_month += 1
        self._render_calendar()

    def _select_today(self):
        t = date.today()
        self._on_day_click(t.year, t.month, t.day)

    def _render_calendar(self):
        self.lbl_month_year.config(text=f"Tháng {self.sel_month:02d} / {self.sel_year}")
        for w in self.cal_grid_frame.winfo_children():
            w.destroy()

        cal = calendar.monthcalendar(self.sel_year, self.sel_month)
        today = date.today()

        for r_idx, week in enumerate(cal):
            for c_idx, day_num in enumerate(week):
                if day_num == 0:
                    lbl = tk.Label(self.cal_grid_frame, text="", width=4, bg="#19202c")
                    lbl.grid(row=r_idx, column=c_idx, padx=2, pady=2)
                else:
                    is_today = (self.sel_year == today.year and self.sel_month == today.month and day_num == today.day)
                    is_sel = (self.sel_year == self.selected_date.year and self.sel_month == self.selected_date.month and day_num == self.selected_date.day)

                    bg_c = GOLD_ACCENT if is_sel else ("#1b4d3e" if is_today else "#232d3f")
                    fg_c = "#000000" if is_sel else (GREEN_UP if is_today else "#eaecef")

                    btn = tk.Button(
                        self.cal_grid_frame, text=str(day_num), width=4, bg=bg_c, fg=fg_c,
                        font=("Segoe UI", 8, "bold" if (is_today or is_sel) else "normal"),
                        relief=tk.FLAT, cursor="hand2",
                        command=lambda y=self.sel_year, m=self.sel_month, d=day_num: self._on_day_click(y, m, d)
                    )
                    btn.grid(row=r_idx, column=c_idx, padx=2, pady=2)

    def _on_day_click(self, year, month, day):
        chosen_date = date(year, month, day)
        date_str = chosen_date.strftime("%Y-%m-%d")
        if self.on_date_selected:
            self.on_date_selected(date_str)
        self.dialog.destroy()


from trading_modules.param_rules import validate_param_values
from trading_modules.pnl_calendar import PnlCalendarDialog, daily_pnl
from trading_modules.symbol_profile import symbol_tolerances
from trading_modules.signal_parser import parse_signal, pick_tp, zone_deviation, entry_levels, is_be_message, shift_round_levels


class _UiSafeRLock:
    """RLock cho MT5 (chống treo app triệt để, 24/11/2026).
    Luồng giao diện chờ khóa theo nhịp 20ms; giữa các nhịp CHỈ phục vụ lời gọi Tk mà luồng nền gửi sang
    (không chạy hẹn giờ after, không chạy sự kiện cửa sổ). Nhờ vậy luồng nền đang giữ khóa mà gọi Tk (ghi log, đọc ô
    cài đặt, dọn rác Python...) vẫn chạy xong và nhả khóa -> không còn cảnh hai bên chờ nhau mãi (log máy 2: 19/11 05:05,
    23/11 06:08, 23/11 19:10). Luồng nền, lời gọi không chặn hoặc có timeout: giữ nguyên như RLock thường."""

    _SERVICE_FLAGS = tk._tkinter.FILE_EVENTS | tk._tkinter.DONT_WAIT

    def __init__(self, tk_getter):
        self._lock = threading.RLock()
        self._tk_getter = tk_getter

    def acquire(self, blocking=True, timeout=-1):
        if not blocking or timeout >= 0 or threading.current_thread() is not threading.main_thread():
            return self._lock.acquire(blocking, timeout)
        while not self._lock.acquire(timeout=0.02):
            try:
                tkapp = self._tk_getter()
                if tkapp is not None:
                    tkapp.dooneevent(self._SERVICE_FLAGS)
            except Exception:
                pass
        return True

    def release(self):
        self._lock.release()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
        return False


class KronosDesktopApp:
    def __init__(self, root: tk.Tk, lic_mgr=None):
        self.root = root
        self.root.title("Trading AI PRO by Kha Tran Design — Scalping Vàng & Quản Lý Lệnh Real-Time (MT5 Exness)")
        self.root.geometry("1450x880")
        self.root.configure(bg=BG_DARK)
        self._apply_window_and_taskbar_icon()

        if lic_mgr is None:
            try:
                from kronos_license import LicenseManager
                self.lic_mgr = LicenseManager()
            except Exception:
                self.lic_mgr = None
        else:
            self.lic_mgr = lic_mgr

        try:
            from kronos_updater import AppUpdater, get_current_app_version
            self.app_version = get_current_app_version()
            self.updater = AppUpdater(self.app_version)
        except Exception:
            self.app_version = "1.3.7"
            self.updater = None

        self._has_new_version = False
        self._latest_update_info = None
        self._version_blink_after_id = None
        self._version_blink_state = False
        self._new_version_tag = ""

        self.local_cache = {}
        self._cm_protect_path = os.path.join(SETTINGS_DIR, "protected_tickets.json")  # lệnh GIỮ (/giu), chỉ app thật lưu file
        self._pa_path = os.path.join(SETTINGS_DIR, "price_alerts.json")  # cảnh báo giá Telegram (cb), chỉ app thật lưu file
        self._mm_managed_path = os.path.join(SETTINGS_DIR, "manual_managed.json")  # lệnh tay bot quản lý (06/12), chỉ app thật
        self._sigcopy_free_run_path = os.path.join(SETTINGS_DIR, "sigcopy_free_run.json")  # lệnh đã chốt 50% -> gồng tự do (15/12)
        self._p50_path = os.path.join(SETTINGS_DIR, "partial_close_targets.json")  # hẹn chốt 50% theo giá <ID> chot 50 <giá> (15/12)
        self.left_menu_visible = False  # Mặc định thu gọn vào
        self.drawer_width = 465  # Mở rộng menu trái (14/12/2026) để không bị cắt chữ, icon (?) và gợi ý giá
        self.drawer_x = -self.drawer_width - 5
        self._drawer_anim_job = None
        self.heartbeat_toggle = False
        self._loading_settings = False

        # Trạng thái tương tác biểu đồ kiểu TradingView (Zoom / Pan / Kéo thanh giá Y-Scale & X-Scale / Chuột phải Reset)
        self.user_zoomed = False
        self.saved_xlim = None
        self.saved_ylim = None
        self._selected_deal_ticket_focus = None
        self._active_viewing_closed_deal = None
        self._closed_deals_by_ticket = {}
        self._drag_start_px = None
        self._drag_start_xlim = None
        self._drag_start_ylim = None
        self._drag_mode = None  # "PAN", "Y_SCALE", hoặc "X_SCALE"
        self._chart_visible_bars = 110
        self._chart_hist_df = None
        self._chart_mean_df = None
        self._chart_all_times = []
        self._chart_n_hist = 0
        self._chart_pred_gap = 0
        self._chart_total_x = 0
        self._pos_text_artists = []
        self._forming_wick_line = None
        self._forming_body_rect = None
        self._live_price_hline = None
        self._live_price_annot = None
        self._candle_countdown_annot = None
        self._last_drawn_chart_key = None
        self._last_drawn_pos_sig = None
        self._redraw_pending = False
        self._redraw_full_needed = True
        self._chart_bg_bbox = None
        self._last_deals_check_ts = 0.0
        self._cached_deals_stats = (0.0, 0, None)
        self._cached_deals_by_sym = {}
        self._cached_closed_deals_map = {}
        self._cached_pid_magic = {}
        self._pid_magic_backoff = {}
        self._logged_magic_fail_pids = set()
        self._mt5_lock = _UiSafeRLock(lambda: getattr(getattr(self, "root", None), "tk", None))
        self._log_file_lock = threading.Lock()
        self._order_guard_lock = threading.Lock()
        # Hàng đợi lời gọi giao diện từ luồng nền (chống treo app, 24/11/2026): xem _ui_after / _ui_queue_pump
        self._ui_call_queue = queue.SimpleQueue()
        self._ui_hb_mono = None
        self._pos_action_in_flight = set()
        self._modify_fail_until = {}  # ticket -> mốc time.monotonic() được phép sửa SL/TP lại (backoff 15s)
        self._modify_fail_log_ts = {}  # ticket -> mốc log lỗi sửa SL/TP gần nhất (1 lần/15s/ticket)
        self._last_mt5_order_mono = 0.0
        self._app_closing = False
        self.active_profile_key = "XAUUSD"
        self.profile_settings = {
            "XAUUSD": dict(DEFAULT_PROFILE_SETTINGS["XAUUSD"]),
            "BTCUSD": dict(DEFAULT_PROFILE_SETTINGS["BTCUSD"]),
        }
        self.chart_view_tf_by_profile = {
            "XAUUSD": "M5",
            "BTCUSD": "M5",
        }
        self.profile_ctx = {
            "XAUUSD": self._create_empty_profile_ctx("XAUUSD"),
            "BTCUSD": self._create_empty_profile_ctx("BTCUSD"),
        }
        self.log_text_by_profile = {}
        self.cross_vline = None
        self.cross_hline = None
        self.cross_price_annot = None
        self.cross_time_annot = None
        self.cross_ohlc_text = None
        self._last_hover_xy = None
        self._saved_bottom_panel_h = self.BOTTOM_PANEL_DEFAULT_H
        self.right_paned = None

        # Trạng thái cửa sổ kiểu MacBook (Traffic Light Minimize / Maximize / Close + Kéo thanh tiêu đề)
        self._win_maximized = False
        self._win_normal_geom = self._get_centered_geometry(1450, 880)
        self._win_drag_offset = None
        self._mac_ctrl_hover = False
        self._minimizing_to_taskbar = False

        # Trạng thái màn hình Loading khởi động kiểu MacBook (Xoay tròn + % Real-Time)
        self._is_initial_loading = True
        self._loading_cur_pct = 0.0
        self._loading_target_pct = 12.0
        self._spinner_step = 0
        self._spinner_lines = []
        self._loading_anim_job = None

        # Trạng thái Telegram Notifier & Điều Khiển Từ Xa
        self._telegram_worker_token = 0
        self._telegram_sent_deal_tickets = set()
        self._telegram_queue = queue.Queue()
        self._app_session_start_ts = int(time.time())
        # Nút bấm chỉ nằm dưới tin Telegram MỚI NHẤT: nhớ mã tin đang có nút để gỡ khi gửi tin mới
        self._tg_kb_lock = threading.Lock()
        self._tg_last_kb_msg_id = None
        # Nhớ tin đang có nút qua lần mở app sau (cập nhật/khởi động lại), để tin cũ không còn sót nút (21/11/2026)
        self._tg_kb_state_file = os.path.join(SETTINGS_DIR, "telegram_kb_state.json")

        # Tab LỆNH TAY: cài đặt RIÊNG từng mã Vàng/BTC (không thuộc hồ sơ tab), lưu khóa "manual_mgr" trong user_settings.json
        self.manual_mgr_vars = {
            pk: {"enabled": tk.BooleanVar(value=False), "trigger_r": tk.StringVar(value=d["trigger_r"]),
                 "be_plus": tk.StringVar(value=d["be_plus"]), "sl_usd": tk.StringVar(value=d["sl_usd"]),
                 "tp_usd": tk.StringVar(value=d["tp_usd"]), "trail_usd": tk.StringVar(value=d.get("trail_usd", "0")),
                 "cover": tk.BooleanVar(value=False), "own_only": tk.BooleanVar(value=bool(d.get("own_only", True))),
                 "pip": tk.StringVar(value=d.get("pip", "0.1")),
                 **({"symbol": tk.StringVar(value=d["symbol"])} if "symbol" in d else {})}
            for pk, d in self.MANUAL_MGR_DEFAULTS.items()
        }
        # Mức báo Telegram lệnh tay (06/12/2026), lưu khóa "manual_notify" trong user_settings.json
        self.manual_notify_var = tk.StringVar(value=self.MANUAL_NOTIFY_MODES[0])
        # Tab COPY KÈO (01/12/2026): lưu khóa "signal_copy" trong user_settings.json
        self.sigcopy_vars = {k: (tk.BooleanVar(value=bool(v)) if isinstance(v, bool) else tk.StringVar(value=v))
                             for k, v in self.SIGCOPY_DEFAULTS.items()}

        self._cleanup_workspace_junk()
        self._init_file_logger()
        self._setup_styles()
        self._build_ui()
        self.load_user_settings()
        self._bind_auto_save_settings()
        self._build_startup_loading_overlay()
        self._register_active_instance_lock()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close_window)
        self.root.bind("<Escape>", self._deselect_all_orders_and_reset)
        self.root.bind("<ButtonPress>", lambda e: self._hide_hover_note(), add="+")
        self.root.bind("<Escape>", lambda e: self._hide_hover_note(), add="+")

        # Khởi động luồng gửi tin và luồng điều khiển Telegram từ xa qua điện thoại
        threading.Thread(target=self._telegram_dispatcher_loop, daemon=True).start()
        self._tg_poll_gen = 0
        self._tg_poll_beat = time.time()
        self._tg_start_polling()
        threading.Thread(target=self._tg_poll_watchdog_loop, daemon=True).start()

        # Khởi động kết nối MT5 và luồng Real-Time; không còn AI phân tích lần đầu nên đóng màn hình chờ sau 1,5 giây
        self.root.after(150, self.check_mt5_connection)
        self.root.after(1500, self._finish_startup_loading)
        self.root.after(1000, self._realtime_tick_loop)
        self.root.after(2000, self._check_update_on_startup)
        # Bơm hàng đợi giao diện của luồng nền + luồng canh treo giao diện (chỉ ghi log chẩn đoán)
        self.root.after(30, self._ui_queue_pump)
        # Chụp ô Telegram Mục 2 mỗi giây cho luồng nghe lệnh / gửi tin (không bắt luồng nền chờ giao diện, 29/12/2026)
        self.root.after(20, self._tg_cfg_pump)
        threading.Thread(target=self._ui_freeze_watchdog_loop, daemon=True).start()

    def _create_empty_profile_ctx(self, profile_key: str) -> dict:
        """Trạng thái riêng từng tab XAUUSD / BTCUSD (18/12/2026: chỉ còn trạng thái xem biểu đồ)."""
        return {"user_zoomed": False, "saved_xlim": None, "saved_ylim": None}

    def _ui_after(self, delay_ms: int, fn, *args):
        """Gọi hàm cập nhật giao diện an toàn từ mọi luồng (Thread-Safe).
        Luồng nền: chỉ bỏ vào _ui_call_queue rồi đi tiếp, luồng giao diện lấy ra chạy trong _ui_queue_pump (~30ms/lần).
        Lý do (24/11/2026, app treo "Not responding" vĩnh viễn): root.after gọi từ luồng nền bắt luồng đó CHỜ luồng giao diện
        xử lý; nếu luồng nền đang giữ _mt5_lock (vd _modify_position_sltp ghi log) mà luồng giao diện lại đang chờ _mt5_lock
        trong vòng tick 1 giây -> hai bên chờ nhau mãi."""
        try:
            if threading.current_thread() is threading.main_thread():
                if delay_ms == 0:
                    fn(*args)
                else:
                    self.root.after(delay_ms, fn, *args)
            else:
                q = getattr(self, "_ui_call_queue", None)
                if q is not None:
                    q.put((delay_ms, fn, args))
                else:
                    self.root.after(delay_ms, fn, *args)
        except Exception:
            pass

    def _ui_queue_pump(self):
        """Luồng giao diện: chạy các lời gọi do luồng nền gửi qua _ui_after (mỗi lần tối đa ~50ms để không đứng hình),
        đồng thời đánh dấu nhịp sống cho _ui_freeze_watchdog_loop."""
        self._ui_hb_mono = time.monotonic()
        try:
            q = self._ui_call_queue
            deadline = time.monotonic() + 0.05
            while True:
                try:
                    delay_ms, fn, args = q.get_nowait()
                except queue.Empty:
                    break
                try:
                    if delay_ms and delay_ms > 0:
                        self.root.after(delay_ms, fn, *args)
                    else:
                        fn(*args)
                except Exception:
                    try:
                        self.root.report_callback_exception(*sys.exc_info())
                    except Exception:
                        pass
                if time.monotonic() >= deadline:
                    break
        except Exception:
            pass
        finally:
            if not getattr(self, "_app_closing", False):
                try:
                    self.root.after(30, self._ui_queue_pump)
                except Exception:
                    pass

    def _ui_freeze_watchdog_loop(self):
        """Chẩn đoán (24/11/2026): luồng giao diện không phản hồi >= 15 giây -> ghi ngăn xếp của mọi luồng vào log lỗi,
        1 lần mỗi đợt treo, để biết chính xác chỗ kẹt. Chỉ đọc và ghi file: không gọi Tk, không gọi MT5, không đụng lệnh."""
        freeze_start = None
        last_loop = baseline = time.monotonic()
        while not getattr(self, "_app_closing", False):
            time.sleep(2.0)
            try:
                now = time.monotonic()
                if now - last_loop > 10.0:  # máy vừa ngủ/đứng cả tiến trình: bỏ qua quãng đó
                    baseline = now
                last_loop = now
                hb = self._ui_hb_mono
                if hb is None:  # bơm giao diện chưa chạy lần nào (app đang khởi động)
                    continue
                stall = now - max(hb, baseline)
                if stall >= 15.0:
                    if freeze_start is None:
                        freeze_start = now - stall
                        main_id = threading.main_thread().ident
                        names = {t.ident: t.name for t in threading.enumerate()}
                        frames = sys._current_frames()
                        parts = []
                        for tid in sorted(frames, key=lambda i: i != main_id):
                            tag = " [LUỒNG GIAO DIỆN]" if tid == main_id else ""
                            stack = "".join(traceback.format_stack(frames[tid], limit=30))
                            parts.append(f"--- Luồng {names.get(tid, '?')} (id={tid}){tag}\n{stack}")
                        self._write_file_log(
                            f"🧊 [UI_WATCHDOG] Giao diện không phản hồi {stall:.0f} giây. Ngăn xếp các luồng:\n" + "\n".join(parts),
                            is_error=True)
                elif freeze_start is not None:
                    self._write_file_log(f"✅ [UI_WATCHDOG] Giao diện hoạt động lại sau khoảng {now - freeze_start:.0f} giây.", is_error=True)
                    freeze_start = None
            except Exception:
                pass

    def _get_symbol_tolerances(self, symbol: str, tick=None) -> dict:
        """
        Trả về bộ ngưỡng đệm kỹ thuật tự động co giãn chuẩn xác theo từng mã giao dịch (XAUUSDm vs BTCUSDm):
        - Vàng (XAUUSDm ~ 4,670$, spread ~ 0.16$): bước nhảy Trailing 0.40$, đệm dời SL 0.50$, dung sai bằng nhau 0.05$.
        - Bitcoin (BTCUSDm ~ 75,860$, spread ~ 6.40$): bước nhảy Trailing >= 5.0$ (hoặc 0.8x Spread), đệm dời SL >= 8.0$ (hoặc 1.2x Spread),
          giúp BTCUSD không bị spam lệnh sửa SL mỗi giây hoặc bị MT5 từ chối vì Stops Level.
        """
        spread = 0.0
        stops_dist = 0.0
        try:
            if MT5_AVAILABLE:
                with self._mt5_lock:
                    if tick is None and symbol:
                        tick = mt5.symbol_info_tick(symbol)
                    if tick is not None and tick.ask > 0 and tick.bid > 0:
                        spread = max(float(tick.ask - tick.bid), 0.0)
                    if symbol:
                        s_info = mt5.symbol_info(symbol)
                        if s_info is not None:
                            stops_lvl = getattr(s_info, "trade_stops_level", 0) or 0
                            pt = getattr(s_info, "point", 0.01) or 0.01
                            stops_dist = float(stops_lvl) * float(pt)
        except Exception:
            pass

        return symbol_tolerances(symbol, spread, stops_dist)

    def _get_profile_cfg(self, profile_key: str = None) -> dict:
        """Lấy thông số cài đặt độc lập của Tab được chỉ định (an toàn đa luồng, không bao giờ trộn thông số giữa XAUUSD và BTCUSD)."""
        pk = profile_key or self.active_profile_key
        if (
            pk == self.active_profile_key
            and not self._loading_settings
            and hasattr(self, "symbol_var")
            and threading.current_thread() is threading.main_thread()
        ):
            try:
                smap = self._get_settings_vars_map()
                cfg = {k: v.get() for k, v in smap.items()}
                self.profile_settings[pk] = dict(cfg)
                return dict(cfg)
            except Exception:
                pass
        return dict(self.profile_settings.get(pk, DEFAULT_PROFILE_SETTINGS.get(pk, {})))

    def _sync_self_to_active_ctx(self, include_ai_state: bool = False):
        """
        Lưu trạng thái giao diện và thông số của Tab đang mở vào bộ nhớ riêng của Tab đó.
        Mặc định KHÔNG ghi đè ngược các thuộc tính do luồng AI quản lý (AI_MANAGED_STATE_ATTRS) để tránh xung đột với luồng quét AI ngầm.
        """
        if self._loading_settings:
            return
        pk = self.active_profile_key
        ctx = self.profile_ctx[pk]
        for attr in PROFILE_STATE_ATTRS:
            if not include_ai_state and attr in AI_MANAGED_STATE_ATTRS:
                continue
            ctx[attr] = getattr(self, attr, None)
        if hasattr(self, "symbol_var") and threading.current_thread() is threading.main_thread():
            smap = self._get_settings_vars_map()
            self.profile_settings[pk] = {k: v.get() for k, v in smap.items()}

    def _sync_active_ctx_to_self(self):
        """Nạp trạng thái biểu đồ + thông số Menu của tab đang chọn lên giao diện."""
        pk = self.active_profile_key
        ctx = self.profile_ctx[pk]
        for attr in PROFILE_STATE_ATTRS:
            setattr(self, attr, ctx.get(attr))
        self._loading_settings = True
        try:
            smap = self._get_settings_vars_map()
            prof_cfg = self.profile_settings.get(pk, DEFAULT_PROFILE_SETTINGS[pk])
            for k, var in smap.items():
                if k in prof_cfg:
                    var.set(prof_cfg[k])
        finally:
            self._loading_settings = False
        if hasattr(self, "drawer_title_lbl"):
            self.drawer_title_lbl.config(text=f"BẢNG ĐIỀU KHIỂN & CÀI ĐẶT ({pk})")

    def _switch_active_profile(self, target_key: str):
        """Đổi mã biểu đồ / bộ cài đặt tab giữa XAUUSD và BTCUSD (nút Vàng / BTC trên thanh công cụ biểu đồ)."""
        if target_key not in ("XAUUSD", "BTCUSD"):
            return
        if target_key != self.active_profile_key:
            self._sync_self_to_active_ctx()
            self.active_profile_key = target_key
            self._sync_active_ctx_to_self()
            self._pip_refresh_all()
            self.save_user_settings()
        elif hasattr(self, "drawer_title_lbl"):
            self.drawer_title_lbl.config(text=f"BẢNG ĐIỀU KHIỂN & CÀI ĐẶT ({target_key})")
        for k, b in getattr(self, "chart_sym_btns", {}).items():
            try:
                b.config(bg=GOLD_ACCENT if k == target_key else "#222c3c", fg="#000000" if k == target_key else TEXT_MAIN)
            except Exception:
                pass
        active_view_tf = getattr(self, "chart_view_tf_by_profile", {}).get(target_key, self.tf_var.get().strip())
        self._highlight_active_tf_btn(active_view_tf)

    def _cleanup_workspace_junk(self):
        """Tự động dọn dẹp mọi thư mục đệm (__pycache__, .pytest_cache, file .pyc/.tmp/.log) nếu có phát sinh."""
        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            for root_dir, dirs, files in os.walk(base_dir):
                if ".git" in root_dir:
                    continue
                for d in list(dirs):
                    if d in ("__pycache__", ".pytest_cache", ".mypy_cache"):
                        shutil.rmtree(os.path.join(root_dir, d), ignore_errors=True)
                for f in files:
                    if f.endswith((".pyc", ".pyo", ".tmp", ".log")):
                        try:
                            os.remove(os.path.join(root_dir, f))
                        except Exception:
                            pass
        except Exception:
            pass

    def _build_startup_loading_overlay(self):
        """Màn hình khởi động 'Đang tải dữ liệu' với vòng xoay kiểu MacBook và phần trăm Real-Time (0% -> 100%)."""
        self.loading_overlay = tk.Frame(self.root, bg="#0d1119")
        self.loading_overlay.place(x=0, y=0, relwidth=1.0, relheight=1.0)
        self.loading_overlay.lift()

        center_box = tk.Frame(self.loading_overlay, bg="#0d1119", padx=40, pady=35)
        center_box.place(relx=0.5, rely=0.47, anchor="center")

        # Vòng xoay 12 nan hoa kiểu MacBook / macOS Activity Indicator
        self.spinner_canvas = tk.Canvas(center_box, width=116, height=116, bg="#0d1119", highlightthickness=0)
        self.spinner_canvas.pack(pady=(0, 14))

        cx, cy = 58, 58
        r_in, r_out = 26, 48
        self._spinner_lines = []
        for i in range(12):
            angle_rad = math.radians(i * 30 - 90)
            x1 = cx + r_in * math.cos(angle_rad)
            y1 = cy + r_in * math.sin(angle_rad)
            x2 = cx + r_out * math.cos(angle_rad)
            y2 = cy + r_out * math.sin(angle_rad)
            line_id = self.spinner_canvas.create_line(
                x1, y1, x2, y2, width=5, capstyle=tk.ROUND, fill="#252f42"
            )
            self._spinner_lines.append(line_id)

        # Hiển thị Phần trăm Real-Time ngay chính giữa bên dưới vòng xoay
        self.loading_pct_lbl = tk.Label(
            center_box, text="0%", bg="#0d1119", fg=GOLD_ACCENT,
            font=("Segoe UI", 22, "bold")
        )
        self.loading_pct_lbl.pack(pady=(0, 4))

        self.loading_title_lbl = tk.Label(
            center_box, text="Đang tải dữ liệu...", bg="#0d1119", fg=TEXT_MAIN,
            font=("Segoe UI", 13, "bold")
        )
        self.loading_title_lbl.pack(pady=(0, 6))

        self.loading_sub_lbl = tk.Label(
            center_box, text="Đang khởi tạo kết nối MetaTrader 5...",
            bg="#0d1119", fg="#8b98a9", font=("Segoe UI", 9)
        )
        self.loading_sub_lbl.pack(pady=(0, 14))

        # Thanh tiến trình mượt mà bên dưới
        self.loading_bar_canvas = tk.Canvas(
            center_box, width=320, height=6, bg="#1b2333", highlightthickness=0
        )
        self.loading_bar_canvas.pack()
        self.loading_bar_fill = self.loading_bar_canvas.create_rectangle(
            0, 0, 0, 6, fill=GOLD_ACCENT, outline=""
        )

        self._animate_startup_loader()

    def _animate_startup_loader(self):
        if not self._is_initial_loading or not hasattr(self, "loading_overlay") or not self.loading_overlay.winfo_exists():
            return

        # Chốt an toàn (08/12/2026): màn hình chờ không bao giờ khóa app quá 3 phút (vd không có lần AI phân tích đầu tiên)
        if getattr(self, "_loading_t0", None) is None:
            self._loading_t0 = time.monotonic()
        elif time.monotonic() - self._loading_t0 > 180.0:
            self._finish_startup_loading()
            return

        # 1. Cập nhật hiệu ứng xoay tròn 12 nan hoa kiểu MacBook
        palette = [
            "#ffffff", "#ffe082", "#f0b90b", "#d4a10a",
            "#b3860b", "#8f6b0d", "#6e5310", "#523f14",
            "#3c3018", "#2d261c", "#23201d", "#1c1b1b"
        ]
        for idx, line_id in enumerate(self._spinner_lines):
            color_idx = (self._spinner_step - idx) % 12
            self.spinner_canvas.itemconfig(line_id, fill=palette[color_idx])
        self._spinner_step = (self._spinner_step + 1) % 12

        # 2. Tăng phần trăm Real-Time mượt mà hướng tới _loading_target_pct
        if self._loading_cur_pct < self._loading_target_pct:
            diff = self._loading_target_pct - self._loading_cur_pct
            step = max(0.7, diff * 0.18) if diff > 3.0 else 0.45
            self._loading_cur_pct = min(self._loading_target_pct, self._loading_cur_pct + step)
        elif self._loading_cur_pct < 95.0:
            # Nhích nhẹ khi đang đợi mô hình AI tính toán kịch bản
            self._loading_cur_pct = min(95.0, self._loading_cur_pct + 0.15)

        pct_int = int(round(self._loading_cur_pct))
        self.loading_pct_lbl.config(text=f"{pct_int}%")
        bar_w = int(320 * (min(max(self._loading_cur_pct, 0.0), 100.0) / 100.0))
        self.loading_bar_canvas.coords(self.loading_bar_fill, 0, 0, bar_w, 6)

        self._loading_anim_job = self.root.after(50, self._animate_startup_loader)

    def _finish_startup_loading(self):
        """Đưa phần trăm lên 100% và đóng màn hình Loading để vào thẳng giao diện chính."""
        if not self._is_initial_loading:
            return
        self._is_initial_loading = False
        if self._loading_anim_job is not None:
            try:
                self.root.after_cancel(self._loading_anim_job)
            except Exception:
                pass
            self._loading_anim_job = None

        if hasattr(self, "loading_overlay") and self.loading_overlay.winfo_exists():
            try:
                self.loading_pct_lbl.config(text="100%")
                self.loading_title_lbl.config(text="Hoàn tất dữ liệu!")
                self.loading_sub_lbl.config(text="Đang mở giao diện biểu đồ Real-Time...")
                self.loading_bar_canvas.coords(self.loading_bar_fill, 0, 0, 320, 6)
            except Exception:
                pass
            self.root.after(220, lambda: self.loading_overlay.destroy() if hasattr(self, "loading_overlay") and self.loading_overlay.winfo_exists() else None)

    def _get_centered_geometry(self, win_w: int = 1450, win_h: int = 880) -> str:
        """Tính toán tọa độ để cửa sổ ứng dụng luôn nằm chính giữa màn hình khi khởi động."""
        try:
            self.root.update_idletasks()
            rect = (ctypes.c_long * 4)()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
                x0, y0, x1, y1 = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
                work_w = max(x1 - x0, win_w)
                work_h = max(y1 - y0, win_h)
                pos_x = x0 + max(0, (work_w - win_w) // 2)
                pos_y = y0 + max(0, (work_h - win_h) // 2)
                return f"{win_w}x{win_h}+{pos_x}+{pos_y}"
        except Exception:
            pass
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        pos_x = max(0, (sw - win_w) // 2)
        pos_y = max(0, (sh - 40 - win_h) // 2)
        return f"{win_w}x{win_h}+{pos_x}+{pos_y}"

    def _apply_window_and_taskbar_icon(self):
        """Gán biểu tượng Cá Voi viền tròn trong suốt, căn giữa màn hình và kích hoạt thanh tiêu đề MacBook."""
        try:
            centered_geom = self._get_centered_geometry(1450, 880)
            self._win_normal_geom = centered_geom
            self.root.geometry(centered_geom)
            app_dir = os.path.dirname(os.path.abspath(__file__))
            candidate_icos = [
                os.path.join(app_dir, "license-key-icon.ico"),
                os.path.join(app_dir, "tools", "license-key-icon.ico"),
                os.path.join(app_dir, "tools", "app_icon.ico"),
                ICON_ICO_FILE
            ]
            for ico_p in candidate_icos:
                if os.path.exists(ico_p):
                    self.root.iconbitmap(default=ico_p)
                    self.root.wm_iconbitmap(ico_p)
                    break
            if os.path.exists(ICON_PNG_FILE):
                self._app_icon_img = tk.PhotoImage(file=ICON_PNG_FILE)
                self.root.iconphoto(True, self._app_icon_img)
        except Exception:
            pass
        self._apply_dark_titlebar()
        self.root.after(120, self._apply_dark_titlebar)
        self.root.bind("<Map>", self._on_window_map_restore)

    def _apply_dark_titlebar(self):
        """Ẩn thanh tiêu đề vuông [— □ ✕] mặc định của Windows để dùng 3 nút tròn Traffic Light kiểu MacBook, đồng thời giữ nguyên Icon dưới Taskbar."""
        try:
            self.root.overrideredirect(True)
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_APPWINDOW = 0x00040000
            WS_EX_TOOLWINDOW = 0x00000080
            SWP_FRAMECHANGED = 0x0020
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_NOZORDER = 0x0004
            ex_style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            new_ex_style = (ex_style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
            # Cửa sổ không viền mất cờ thu nhỏ -> bấm icon Taskbar lần 2 không thu nhỏ. Thêm lại WS_MINIMIZEBOX | WS_SYSMENU
            # (không có WS_CAPTION nên không hiện lại thanh tiêu đề Windows) để Windows tự thu nhỏ / khôi phục khi bấm icon.
            GWL_STYLE = -16
            WS_MINIMIZEBOX = 0x00020000
            WS_SYSMENU = 0x00080000
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
            new_style = style | WS_MINIMIZEBOX | WS_SYSMENU
            if style != new_style:
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)
            if ex_style != new_ex_style or style != new_style:
                if ex_style != new_ex_style:
                    ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex_style)
                ctypes.windll.user32.SetWindowPos(
                    hwnd, 0, 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED
                )
        except Exception:
            pass

    def _on_window_map_restore(self, event=None):
        pass

    def _minimize_window(self):
        """Thu nhỏ cửa sổ xuống thanh Taskbar Windows êm ái khi bấm nút tròn màu Vàng kiểu MacBook mà không bị chớp giật viền trắng."""
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            # SW_MINIMIZE = 6 kích hoạt hiệu ứng thu nhỏ DWM tự nhiên của Windows, không gọi overrideredirect(False) để tránh làm vỡ/chớp cửa sổ
            ctypes.windll.user32.ShowWindow(hwnd, 6)
        except Exception:
            try:
                self.root.iconify()
            except Exception:
                pass

    def _toggle_maximize_window(self, event=None):
        """Phóng to toàn màn hình (chừa thanh Taskbar) hoặc thu hồi kích thước cũ khi bấm nút tròn màu Xanh lá kiểu MacBook."""
        try:
            if not getattr(self, "_win_maximized", False):
                self._win_normal_geom = self.root.geometry()
                rect = (ctypes.c_long * 4)()
                if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
                    x0, y0, x1, y1 = rect[0], rect[1], rect[2], rect[3]
                    self.root.geometry(f"{x1 - x0}x{y1 - y0}+{x0}+{y0}")
                else:
                    sw = self.root.winfo_screenwidth()
                    sh = self.root.winfo_screenheight() - 42
                    self.root.geometry(f"{sw}x{sh}+0+0")
                self._win_maximized = True
            else:
                self.root.geometry(getattr(self, "_win_normal_geom", "1450x880+60+40"))
                self._win_maximized = False
            self._draw_mac_window_controls()
            self.root.after(100, self._init_right_paned_sash)
        except Exception:
            pass

    def _start_win_drag(self, event):
        if getattr(self, "_win_maximized", False):
            return
        self._win_drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _on_win_drag(self, event):
        if getattr(self, "_win_maximized", False) or not getattr(self, "_win_drag_offset", None):
            return
        nx = event.x_root - self._win_drag_offset[0]
        ny = max(0, event.y_root - self._win_drag_offset[1])
        self.root.geometry(f"+{nx}+{ny}")

    def _draw_mac_window_controls(self):
        """Vẽ cụm 3 nút tròn Thu Phóng & Đóng chuẩn MacBook (Vàng: Thu nhỏ − | Xanh lá: Phóng to ⤢ | Đỏ: Đóng ×)."""
        if not hasattr(self, "mac_win_ctrl_canvas") or not self.mac_win_ctrl_canvas.winfo_exists():
            return
        c = self.mac_win_ctrl_canvas
        c.delete("all")
        w, h = 92, 28
        cy = h / 2.0
        r = 7.5
        hover = getattr(self, "_mac_ctrl_hover", False)

        centers = [
            (18.0, "#ffbd2e", "#dfa123", "MIN"),
            (46.0, "#28c840", "#1aab29", "MAX"),
            (74.0, "#ff5f57", "#e0443e", "CLOSE"),
        ]
        for cx, fill_col, border_col, kind in centers:
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=fill_col, outline=border_col, width=1)
            if hover:
                if kind == "MIN":
                    c.create_line(cx - 3.8, cy, cx + 3.8, cy, fill="#5a3e00", width=1.8, capstyle=tk.ROUND)
                elif kind == "MAX":
                    c.create_polygon(
                        cx - 3.6, cy - 3.6, cx + 1.2, cy - 3.6, cx - 3.6, cy + 1.2,
                        fill="#084d14", outline=""
                    )
                    c.create_polygon(
                        cx + 3.6, cy + 3.6, cx - 1.2, cy + 3.6, cx + 3.6, cy - 1.2,
                        fill="#084d14", outline=""
                    )
                elif kind == "CLOSE":
                    c.create_line(cx - 3.2, cy - 3.2, cx + 3.2, cy + 3.2, fill="#5a0004", width=1.8, capstyle=tk.ROUND)
                    c.create_line(cx - 3.2, cy + 3.2, cx + 3.2, cy - 3.2, fill="#5a0004", width=1.8, capstyle=tk.ROUND)

    def _on_mac_win_ctrl_click(self, event):
        x = event.x
        if x < 32:
            self._minimize_window()
        elif x < 60:
            self._toggle_maximize_window()
        else:
            self._on_close_window()

    def _update_license_badge_ui(self):
        """Cập nhật hiển thị số ngày bản quyền hoặc trạng thái trên thanh Header."""
        if not hasattr(self, "license_badge_btn") or not self.license_badge_btn.winfo_exists():
            return
        if not hasattr(self, "lic_mgr") or self.lic_mgr is None:
            return
        try:
            st = self.lic_mgr.check_status()
            b_text = st.get("badge_text", "[ Bản quyền ]")
            b_color = st.get("badge_color", "#38bdf8")
            self.license_badge_btn.config(
                text=b_text,
                fg=b_color,
                activeforeground=b_color,
            )
        except Exception:
            pass

    def _open_license_dialog(self):
        """Mở cửa sổ Kích Hoạt Bản Quyền Ứng Dụng để xem HWID hoặc nhập key gia hạn."""
        if not hasattr(self, "lic_mgr") or self.lic_mgr is None:
            try:
                from kronos_license import LicenseManager
                self.lic_mgr = LicenseManager()
            except Exception:
                return
        try:
            from kronos_license import show_activation_dialog
            show_activation_dialog(self.root, self.lic_mgr, is_startup_block=False)
            self._update_license_badge_ui()
        except Exception as e:
            self.log_error("OPEN_LICENSE_DIALOG", e)

    def _check_update_on_startup(self):
        """Tự động kiểm tra bản cập nhật mới trên GitHub Release khi khởi động ứng dụng."""
        if not hasattr(self, "updater") or self.updater is None:
            return

        def _on_res(res):
            if res.get("has_update"):
                self._latest_update_info = res
                self._ui_after(0, lambda: self._start_version_badge_blink(res.get("latest_version")))

        self.updater.check_update_async(_on_res)

    def _start_version_badge_blink(self, latest_ver: str):
        """Bật hiệu ứng nhấp nháy chữ trên nút phiên bản khi có bản cập nhật mới."""
        self._has_new_version = True
        self._new_version_tag = latest_ver
        self._version_blink_state = False
        self._run_version_badge_blink()

    def _run_version_badge_blink(self):
        if not getattr(self, "_has_new_version", False):
            return
        if not hasattr(self, "version_badge_btn") or not self.version_badge_btn.winfo_exists():
            return

        self._version_blink_state = not self._version_blink_state
        if self._version_blink_state:
            self.version_badge_btn.config(
                text=f"Có bản cập nhật v{self._new_version_tag}!",
                bg=PANEL_BG,
                fg="#fef08a",
                activebackground=PANEL_BG,
                activeforeground="#fef08a",
            )
        else:
            self.version_badge_btn.config(
                text=f"Có bản cập nhật v{self._new_version_tag}!",
                bg=PANEL_BG,
                fg="#f59e0b",
                activebackground=PANEL_BG,
                activeforeground="#fde047",
            )
        self._version_blink_after_id = self.root.after(600, self._run_version_badge_blink)

    def _on_click_version_badge(self):
        """Mở cửa sổ giới thiệu tính năng của bản cập nhật mới hoặc kiểm tra phiên bản thủ công."""
        if not hasattr(self, "updater") or self.updater is None:
            try:
                from kronos_updater import AppUpdater, get_current_app_version
                self.app_version = get_current_app_version()
                self.updater = AppUpdater(self.app_version)
            except Exception:
                return

        if getattr(self, "_has_new_version", False) and getattr(self, "_latest_update_info", None):
            try:
                import importlib, sys
                if "kronos_updater" in sys.modules:
                    importlib.reload(sys.modules["kronos_updater"])
            except Exception:
                pass
            from kronos_updater import show_update_modal
            show_update_modal(self.root, self.updater, self._latest_update_info, on_complete=self._on_update_hot_applied)
        else:
            self.version_badge_btn.config(text="Đang kiểm tra...", fg="#38bdf8")

            def _on_checked(res):
                def _ui():
                    if res.get("has_update"):
                        self._latest_update_info = res
                        self._start_version_badge_blink(res.get("latest_version"))
                        try:
                            import importlib, sys
                            if "kronos_updater" in sys.modules:
                                importlib.reload(sys.modules["kronos_updater"])
                        except Exception:
                            pass
                        from kronos_updater import show_update_modal
                        show_update_modal(self.root, self.updater, res, on_complete=self._on_update_hot_applied)
                    else:
                        self.version_badge_btn.config(
                            text=f"Phiên bản mới nhất  v{self.app_version}  🔄",
                            bg=PANEL_BG,
                            fg="#10b981",
                        )
                        self.show_toast(f"Bạn đang sử dụng phiên bản mới nhất (v{self.app_version}).", is_error=False, duration_ms=2500)

                self._ui_after(0, _ui)

            self.updater.check_update_async(_on_checked)

    def _stop_version_badge_blink(self):
        """Dừng hiệu ứng nhấp nháy chữ trên nút phiên bản."""
        self._has_new_version = False
        after_id = getattr(self, "_version_blink_after_id", None)
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
            self._version_blink_after_id = None

    def _on_update_hot_applied(self, success: bool, new_version: str = ""):
        """
        Xử lý ngay sau khi gói cập nhật OTA đã tải xong:
        - Nạp lại mã nguồn & động cơ mới vào RAM (hỗ trợ cả file .py lẫn khối nhị phân mã hóa core_engine.bin khi chạy từ Trading AI PRO.exe).
        - Tự động làm mới toàn bộ giao diện (UI), nạp lại cài đặt (Settings) và gọi lại Backend (MT5 + AI Scan + Auto Loop)
          để áp dụng 100% tính năng & thông số mới ngay lập tức mà không cần người dùng tắt/mở lại App thủ công.
        """
        if not success:
            return
        v_str = str(new_version or self.app_version).strip().lstrip("vV")
        self.app_version = v_str
        self._has_new_version = False
        self._latest_update_info = None
        self._stop_version_badge_blink()

        # 1. Lưu lại cài đặt hiện tại và ghi nhớ trạng thái AUTO của từng Tab (XAUUSD / BTCUSD) trước khi làm mới
        try:
            self.save_user_settings(show_feedback=False)
        except Exception:
            pass

        # Khởi động lại MƯỢT: ẩn cửa sổ ngay rồi mở tiến trình mới, bỏ bước dựng lại UI tại chỗ
        # (trước đây dựng lại UI rồi 300ms sau vẫn khởi động lại -> app chớp tắt nhiều lần)
        if getattr(self, "updater", None) is not None:
            try:
                self._app_closing = True
                self.log(f"🎉 [CẬP NHẬT] Đã nâng cấp lên v{v_str}, đang khởi động lại ứng dụng...")
            except Exception:
                pass
            try:
                self.root.withdraw()
                self.root.update_idletasks()
            except Exception:
                pass
            try:
                if MT5_AVAILABLE and self._mt5_lock.acquire(timeout=3.0):
                    try:
                        mt5.shutdown()
                    finally:
                        self._mt5_lock.release()
            except Exception:
                pass
            try:
                self._release_active_instance_lock()
            except Exception:
                pass
            self.updater.restart_application()
            return

        # 2. Hot-Reload toàn bộ module phụ trợ & mã nguồn chính mới vào RAM (từ file .py hoặc giải mã core_engine.bin)
        try:
            import importlib
            import importlib.util
            import marshal
            import hashlib
            import types

            reloaded_mod = None
            app_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
            bot_py_candidates = [
                os.path.join(app_dir, "mt5_scalping_bot.py"),
                os.path.abspath(__file__),
            ]
            for cand_py in bot_py_candidates:
                if cand_py and os.path.exists(cand_py) and cand_py.lower().endswith(".py"):
                    try:
                        for sub_mod, sub_fn in (("kronos_license", "kronos_license.py"), ("kronos_updater", "kronos_updater.py")):
                            sub_p = os.path.join(os.path.dirname(cand_py), sub_fn)
                            if os.path.exists(sub_p):
                                s_spec = importlib.util.spec_from_file_location(sub_mod, sub_p)
                                s_mod = importlib.util.module_from_spec(s_spec)
                                s_spec.loader.exec_module(s_mod)
                                sys.modules[sub_mod] = s_mod
                        spec = importlib.util.spec_from_file_location("mt5_scalping_bot_reloaded", cand_py)
                        reloaded_mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(reloaded_mod)
                        break
                    except Exception:
                        reloaded_mod = None

            # Dự phòng giải mã trực tiếp từ core_engine.bin trong RAM nếu chạy bản .exe đóng gói không có file .py
            if reloaded_mod is None:
                bin_path = os.path.join(app_dir, "core_engine.bin")
                if os.path.exists(bin_path):
                    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                    salt = b"TRADING_AI_PRO_KHA_TRAN_DESIGN_IMMUTABLE_PROPRIETARY_SALT_2026"
                    eng_key = hashlib.sha256(b"KHA_TRAN_TRADING_ALGORITHM_AES_KEY_V1" + salt).digest()
                    aad_hdr = b"TRADING_AI_PRO_ENCRYPTED_BINARY_CONTAINER_V1"
                    with open(bin_path, "rb") as f_bin:
                        raw_bin = f_bin.read()
                    container_bytes = AESGCM(eng_key).decrypt(raw_bin[:12], raw_bin[12:], aad_hdr)
                    raw_dict = marshal.loads(container_bytes)
                    for sub_m in ("kronos_license", "kronos_updater"):
                        if sub_m in raw_dict:
                            m_obj = types.ModuleType(sub_m)
                            exec(marshal.loads(raw_dict[sub_m]), m_obj.__dict__)
                            sys.modules[sub_m] = m_obj
                    if "mt5_scalping_bot" in raw_dict:
                        reloaded_mod = types.ModuleType("mt5_scalping_bot_reloaded")
                        exec(marshal.loads(raw_dict["mt5_scalping_bot"]), reloaded_mod.__dict__)

            if reloaded_mod is not None:
                cur_mod = sys.modules.get(__name__)
                for const_name in (
                    "DEFAULT_PROFILE_SETTINGS",
                    "PARAM_HELP_GUIDE",
                    "PROFILE_STATE_ATTRS",
                    "AI_MANAGED_STATE_ATTRS",
                ):
                    if hasattr(reloaded_mod, const_name):
                        val_const = getattr(reloaded_mod, const_name)
                        globals()[const_name] = val_const
                        if cur_mod is not None:
                            setattr(cur_mod, const_name, val_const)

                if hasattr(reloaded_mod, "KronosDesktopApp"):
                    new_cls = reloaded_mod.KronosDesktopApp
                    for k, v in new_cls.__dict__.items():
                        if callable(v) or isinstance(v, property):
                            setattr(KronosDesktopApp, k, v)
                            if cur_mod is not None and hasattr(cur_mod, "KronosDesktopApp"):
                                setattr(getattr(cur_mod, "KronosDesktopApp"), k, v)
        except Exception as reload_err:
            self.log(f"⚠️ [OTA HOT-PATCH] Nạp phương thức mới: {reload_err}")

        # 3. Khởi tạo bổ sung các thuộc tính mới (nếu phiên bản mới vừa thêm vào __init__)
        default_new_attrs = {
            "_chart_pred_gap": 0,
            "log_text_by_profile": {},
            "chart_view_tf_by_profile": {"XAUUSD": "M5", "BTCUSD": "M5"},
        }
        for attr_k, attr_def in default_new_attrs.items():
            if not hasattr(self, attr_k) or isinstance(attr_def, dict):
                setattr(self, attr_k, dict(attr_def) if isinstance(attr_def, dict) else attr_def)

        # 4. Dựng lại toàn bộ Giao diện (UI) tại chỗ và nạp lại Cài đặt mới (load_user_settings)
        try:
            for child in list(self.root.winfo_children()):
                try:
                    child.destroy()
                except Exception:
                    pass
            self._setup_styles()
            self._build_ui()
            self.load_user_settings()
            self._bind_auto_save_settings()
        except Exception as ui_err:
            self.log(f"⚠️ [OTA UI REBUILD] Làm mới giao diện: {ui_err}")

        # 5. Cập nhật nhãn phiên bản mới nhất trên Header & Thanh tiêu đề
        if hasattr(self, "version_badge_btn") and self.version_badge_btn.winfo_exists():
            self.version_badge_btn.config(
                text=f"Phiên bản mới nhất  v{v_str}  ✓",
                bg=PANEL_BG,
                fg="#10b981",
            )
        try:
            self.root.title(f"Trading AI PRO — MT5 Bot Auto Scalping | v{v_str}")
        except Exception:
            pass

        # 6. Tự động Request lại toàn bộ Backend: Kết nối MT5, Bản quyền, Khởi động lại luồng AUTO bằng code mới & Quét lại AI ngay lập tức!
        try:
            if hasattr(self, "updater") and self.updater is not None:
                self.updater.current_version = v_str
            self.check_mt5_connection()
            self._update_license_badge_ui()

            # Xóa cache chữ ký biểu đồ cũ và vẽ lại biểu đồ mới
            self._last_drawn_chart_key = None
            self._last_drawn_pos_sig = None
            self._refresh_realtime_chart(force_full_redraw=True)
            self.show_toast(
                f"✓ Đã nâng cấp v{v_str}, nạp lại Cài đặt thành công!",
                is_error=False,
                duration_ms=2500
            )
            self.log(
                f"🎉 [CẬP NHẬT & ĐỒNG BỘ BACKEND] Đã nâng cấp lên v{v_str}, tự động nạp lại cài đặt mới và khởi chạy lại dịch vụ nền."
            )
            # Tự động khởi chạy lại tiến trình mới sạch sẽ sau 300ms để đảm bảo 100% core_engine.bin và các luồng ngầm chạy mã mới nhất
            if hasattr(self, "updater") and self.updater is not None:
                self.root.after(300, self.updater.restart_application)
        except Exception as be_err:
            self.log(f"⚠️ [OTA BACKEND RELOAD] Khởi tạo lại dịch vụ nền: {be_err}")
            if hasattr(self, "updater") and self.updater is not None:
                self.root.after(300, self.updater.restart_application)

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG_DARK)
        style.configure("Panel.TFrame", background=PANEL_BG)
        style.configure("TLabel", background=PANEL_BG, foreground=TEXT_MAIN, font=("Segoe UI", 9))
        style.configure("Treeview", background="#131822", foreground=TEXT_MAIN, fieldbackground="#131822", rowheight=23, font=("Consolas", 9))
        style.configure(
            "Treeview.Heading",
            background="#1e293b",
            foreground=GOLD_ACCENT,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            borderwidth=0,
            lightcolor="#1e293b",
            darkcolor="#1e293b",
            bordercolor="#131822",
        )
        style.map(
            "Treeview.Heading",
            background=[("pressed", "#1e293b"), ("active", "#1e293b")],
            foreground=[("pressed", GOLD_ACCENT), ("active", GOLD_ACCENT)],
            relief=[("pressed", "flat"), ("active", "flat")],
        )
        style.configure("TNotebook", background=BG_DARK, borderwidth=0, tabmargins=[2, 2, 2, 0])
        style.configure(
            "TNotebook.Tab",
            background="#1a2230",
            foreground="#8b98a9",
            padding=[14, 5],
            font=("Segoe UI", 9, "bold"),
            borderwidth=1
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#0284c7"), ("active", "#28354a")],
            foreground=[("selected", "#ffffff"), ("active", "#ffffff")],
            padding=[("selected", [14, 5]), ("!selected", [14, 5])],
            expand=[("selected", [0, 0, 0, 0]), ("!selected", [0, 0, 0, 0])]
        )

    def _build_ui(self):
        # =====================================================================
        # 1. THANH TIÊU ĐỀ KIỂU MACBOOK: NÚT ☰ BÊN TRÁI, ĐỒNG HỒ GIỮA, 3 NÚT TRÒN THU PHÓNG MACBOOK BÊN PHẢI
        # =====================================================================
        top_bar = tk.Frame(self.root, bg=PANEL_BG, pady=4, padx=10, highlightthickness=1, highlightbackground="#252f42")
        top_bar.pack(fill=tk.X, padx=8, pady=(6, 4))
        top_bar.bind("<ButtonPress-1>", self._start_win_drag)
        top_bar.bind("<B1-Motion>", self._on_win_drag)
        top_bar.bind("<Double-Button-1>", self._toggle_maximize_window)

        self.menu_toggle_btn = tk.Button(
            top_bar, text="☰", bg="#252f42", fg="#ffffff",
            activebackground="#32415c", activeforeground="#ffffff",
            font=("Segoe UI", 12, "bold"), relief=tk.FLAT, width=3, pady=0, cursor="hand2",
            command=self.toggle_left_menu
        )
        self.menu_toggle_btn.pack(side=tk.LEFT, padx=(0, 8))

        app_title_lbl = tk.Label(
            top_bar, text="Trading AI PRO by Kha Tran Design",
            bg=PANEL_BG, fg=GOLD_ACCENT, font=("Segoe UI", 9, "bold")
        )
        app_title_lbl.pack(side=tk.LEFT, padx=(0, 8))
        app_title_lbl.bind("<ButtonPress-1>", self._start_win_drag)
        app_title_lbl.bind("<B1-Motion>", self._on_win_drag)
        app_title_lbl.bind("<Double-Button-1>", self._toggle_maximize_window)

        # Nút Huy hiệu Phiên bản & Kiểm tra cập nhật (Chữ màu xanh lá, không nền)
        self.version_badge_btn = tk.Button(
            top_bar,
            text=f"Phiên bản mới nhất  v{self.app_version}  🔄",
            bg=PANEL_BG,
            fg="#10b981",
            activebackground=PANEL_BG,
            activeforeground="#34d399",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            bd=0,
            padx=4,
            pady=0,
            cursor="hand2",
            command=self._on_click_version_badge,
        )
        self.version_badge_btn.pack(side=tk.LEFT, padx=(0, 10))
        self.version_badge_btn.bind(
            "<Enter>",
            lambda e: self.version_badge_btn.config(fg="#34d399")
            if not getattr(self, "_has_new_version", False)
            else None
        )
        self.version_badge_btn.bind(
            "<Leave>",
            lambda e: self.version_badge_btn.config(fg="#10b981")
            if not getattr(self, "_has_new_version", False)
            else None
        )

        # Cụm 3 nút tròn Thu Phóng & Đóng cửa sổ chuẩn MacBook ở góc trên bên phải (Thay cho — □ ✕ vuông của Windows)
        self.mac_win_ctrl_canvas = tk.Canvas(
            top_bar, width=92, height=28, bg=PANEL_BG, highlightthickness=0, cursor="hand2"
        )
        self.mac_win_ctrl_canvas.pack(side=tk.RIGHT, padx=(8, 0))
        self.mac_win_ctrl_canvas.bind("<Enter>", lambda e: (setattr(self, "_mac_ctrl_hover", True), self._draw_mac_window_controls()))
        self.mac_win_ctrl_canvas.bind("<Leave>", lambda e: (setattr(self, "_mac_ctrl_hover", False), self._draw_mac_window_controls()))
        self.mac_win_ctrl_canvas.bind("<Button-1>", self._on_mac_win_ctrl_click)
        self._draw_mac_window_controls()

        # Nút Huy hiệu Bản quyền nằm ở góc phải ngay cạnh cụm nút thu phóng cửa sổ
        self.license_badge_btn = tk.Button(
            top_bar,
            text="[ Bản quyền ]",
            bg="#111827",
            fg="#38bdf8",
            activebackground="#1e293b",
            activeforeground="#38bdf8",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=2,
            cursor="hand2",
            command=self._open_license_dialog,
        )
        self.license_badge_btn.pack(side=tk.RIGHT, padx=(0, 10))
        self._update_license_badge_ui()

        # Căn giữa thông số đếm giờ & giá Live ngay chính giữa thanh trên cùng
        self.live_clock_lbl = tk.Label(
            top_bar, text="LIVE | Bid: --- | Ask: --- | Đóng nến: --:--",
            bg="#121722", fg=CYAN_LIVE, font=("Consolas", 9, "bold"), padx=14, pady=4
        )
        self.live_clock_lbl.pack(anchor="center")
        self.live_clock_lbl.bind("<ButtonPress-1>", self._start_win_drag)
        self.live_clock_lbl.bind("<B1-Motion>", self._on_win_drag)
        self.live_clock_lbl.bind("<Double-Button-1>", self._toggle_maximize_window)

        # KHUNG CHÍNH (RIGHT PANEL CHIẾM TOÀN MÀN HÌNH)
        self.main_frame = tk.Frame(self.root, bg=BG_DARK)
        self.main_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=2)
        main_frame = self.main_frame

        # =====================================================================
        # 2. CỘT PHẢI (HIỂN THỊ CỐ ĐỊNH 100% KHÔNG BỊ CO GIÃN KHI ĐÓNG/MỞ MENU)
        # =====================================================================
        self.right_panel = tk.Frame(main_frame, bg=BG_DARK)
        self.right_panel.pack(fill=tk.BOTH, expand=True)
        right_panel = self.right_panel

        # =====================================================================
        # 3. NGĂN KÉO MENU TRÁI (CHIỀU CAO BẰNG 100% CHIỀU CAO APP, NÚT ☰ NẰM TRONG TAB MENU)
        # =====================================================================
        self.left_panel = tk.Frame(
            self.root, bg=PANEL_BG, width=self.drawer_width, padx=10, pady=8,
            highlightthickness=1, highlightbackground="#384661"
        )
        self.left_panel.pack_propagate(False)
        # Đặt trực tiếp trên self.root với y=0, relheight=1.0 để chiều cao bằng đúng 100% chiều cao App!
        self.left_panel.place(x=self.drawer_x, y=0, relheight=1.0, width=self.drawer_width)
        left_panel = self.left_panel

        # THANH TIÊU ĐỀ TRÊN CÙNG CỦA MENU: CHỨA NÚT 3 GẠCH (☰) NẰM CHUNG TRONG TAB MENU
        drawer_header = tk.Frame(left_panel, bg=PANEL_BG)
        drawer_header.pack(fill=tk.X, pady=(0, 6))

        self.drawer_close_btn = tk.Button(
            drawer_header, text="☰", bg="#252f42", fg="#ffffff",
            activebackground="#32415c", activeforeground="#ffffff",
            font=("Segoe UI", 12, "bold"), relief=tk.FLAT, width=3, pady=0,
            command=self.toggle_left_menu
        )
        self.drawer_close_btn.pack(side=tk.LEFT, padx=(0, 8))

        # Ổ khóa bên phải tiêu đề: mặc định KHÓA (thông số mờ, không sửa được); bấm để mở khóa chỉnh thông số (chỉ giao diện)
        self._params_locked = True
        self._param_syncs = []
        # Ổ khóa tự vẽ (không dùng emoji: mỗi máy Windows vẽ emoji 🔒 một kiểu khác nhau)
        self.params_lock_btn = tk.Canvas(
            drawer_header, width=22, height=22, bg=PANEL_BG, highlightthickness=0, bd=0, cursor="hand2"
        )
        self.params_lock_btn.bind("<Button-1>", lambda _e: self.toggle_params_lock())
        self._draw_params_lock_icon(True)
        self.params_lock_btn.pack(side=tk.RIGHT, padx=(8, 0))

        self.drawer_title_lbl = tk.Label(
            drawer_header, text="BẢNG ĐIỀU KHIỂN & CÀI ĐẶT (XAUUSD)",
            bg=PANEL_BG, fg=GOLD_ACCENT, font=("Segoe UI", 9, "bold"), anchor="w"
        )
        self.drawer_title_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # KHỐI ĐẦU MENU: KẾT NỐI MT5, CHART REAL-TIME & DÒNG HIỂN THỊ SỐ DƯ BÊN DƯỚI
        menu_top_card = tk.Frame(left_panel, bg="#121722", padx=8, pady=6, highlightthickness=1, highlightbackground="#263147")
        menu_top_card.pack(fill=tk.X, pady=(0, 6))

        mt5_row = tk.Frame(menu_top_card, bg="#121722")
        mt5_row.pack(fill=tk.X, pady=(0, 4))
        self.mt5_connect_btn = tk.Button(
            mt5_row, text="Kết nối MT5", bg="#2b3548", fg=TEXT_MAIN,
            font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=10, pady=2,
            command=self.check_mt5_connection
        )
        self.mt5_connect_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.auto_trade_var = tk.BooleanVar(value=False)
        self.realtime_chart_var = tk.BooleanVar(value=True)
        self.realtime_chk = tk.Checkbutton(
            mt5_row, text="Chart Real-Time",
            variable=self.realtime_chart_var, bg="#121722", fg=CYAN_LIVE, selectcolor=BG_DARK,
            activebackground="#121722", activeforeground=CYAN_LIVE, disabledforeground=CYAN_LIVE,
            font=("Segoe UI", 8, "bold")
        )
        self.realtime_chk.pack(side=tk.RIGHT)

        # Dòng thông tin Số dư nằm riêng bên dưới chữ Kết nối MT5 (không có ô tick)
        self.mt5_status_lbl = tk.Label(
            menu_top_card, text="Đang kết nối MT5...", bg="#121722", fg=GOLD_ACCENT,
            font=("Segoe UI", 8, "bold"), anchor="w"
        )
        self.mt5_status_lbl.pack(fill=tk.X, pady=(2, 2))

        # Hiện / ẩn khung tín hiệu phía trên + bảng tab phía dưới (người dùng yêu cầu 06/12/2026): tick = hiện,
        # bỏ tick = ẩn cho biểu đồ rộng. Bỏ kiểu rê chuột tự ẩn của v1.3.86 (người dùng không muốn)
        self.show_panels_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            menu_top_card, text="Hiện khung tín hiệu + bảng dưới (bỏ tick: chart rộng)",
            variable=self.show_panels_var, command=self._panels_on_toggle,
            bg="#121722", fg=TEXT_MAIN, selectcolor=BG_DARK,
            activebackground="#121722", activeforeground=GOLD_ACCENT,
            font=("Segoe UI", 8), anchor="w"
        ).pack(fill=tk.X)

        # VÙNG CUỘN CHỨA CÁC MỤC CÀI ĐẶT (24/11/2026, người dùng yêu cầu): màn hình thấp thì Mục dài bị khuất -> cuộn bằng
        # thanh cuộn / con lăn chuột. Tiêu đề + ô Kết nối MT5 cố định ở trên; nút LƯU cố định ở đáy (vùng cuộn pack SAU save_card).
        menu_scroll_outer = tk.Frame(left_panel, bg=PANEL_BG)
        self.menu_scroll_canvas = tk.Canvas(menu_scroll_outer, bg=PANEL_BG, highlightthickness=0, bd=0, yscrollincrement=20)
        menu_scroll_sb = ThinScrollbar(menu_scroll_outer, command=self.menu_scroll_canvas.yview, bg=PANEL_BG)  # mảnh, gần ẩn (24/11)
        self.menu_scroll_canvas.configure(yscrollcommand=menu_scroll_sb.set)
        menu_scroll_sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.menu_scroll_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        menu_body = tk.Frame(self.menu_scroll_canvas, bg=PANEL_BG)
        self.menu_body = menu_body
        _menu_body_id = self.menu_scroll_canvas.create_window((0, 0), window=menu_body, anchor="nw")
        menu_body.bind("<Configure>", lambda e: self._menu_scroll_refresh())
        self.menu_scroll_canvas.bind(
            "<Configure>",
            lambda e: (self.menu_scroll_canvas.itemconfigure(_menu_body_id, width=e.width), self._menu_scroll_refresh())
        )

        self.accordion_sections = []

        # Mục 1: Cài đặt cơ bản (18/12/2026: bỏ bot tự động, chỉ còn mã biểu đồ, MT5, hiển thị)
        sec1 = CollapsibleSection(
            menu_body, "1. Cài đặt cơ bản", initially_open=False,
            group_list=self.accordion_sections,
            on_reset=lambda: self.reset_section_settings(1)
        )
        self.symbol_var = self._add_labeled_entry(sec1.content, "Mã trên MT5 (tab đang mở):", "XAUUSDm", help_key="symbol")
        self._bind_hint_dep(self.symbol_var, clear_upl=True)
        # Khung nến biểu đồ mặc định (chọn nhanh trên thanh công cụ biểu đồ), không hiện ô
        self.tf_var = tk.StringVar(value="M5")
        self.mt5_path_var = self._add_labeled_entry(sec1.content, "Đường dẫn MT5:", DEFAULT_MT5_PATH, entry_width=18, help_key="mt5_path")
        # Số nến hiển thị trên biểu đồ (người dùng yêu cầu 09/12/2026): chỉ đổi cách hiển thị
        self.chart_view_bars_var = self._add_labeled_entry(sec1.content, "Số nến hiển thị trên biểu đồ:", "110", help_key="chart_view_bars")
        self.chart_view_bars_var.trace_add("write", lambda *_: self._on_chart_view_bars_changed())
        tk.Button(
            sec1.content, text="↺ Khôi phục mặc định Mục 1 (Cài đặt cơ bản)", bg="#161e2e", fg="#94a3b8",
            activebackground="#25334c", activeforeground=GOLD_ACCENT,
            font=("Segoe UI", 7, "bold"), relief=tk.FLAT, pady=2, cursor="hand2",
            command=lambda: self.reset_section_settings(1)
        ).pack(fill=tk.X, pady=(6, 2))

        # Mục 2: 5. Thông báo & Điều khiển Telegram (Mặc định thu gọn)
        sec5 = CollapsibleSection(
            menu_body, "2. Thông báo Telegram", initially_open=False,
            group_list=self.accordion_sections,
            on_reset=lambda: self.reset_section_settings(2)
        )
        self.telegram_enabled_var = tk.BooleanVar(value=False)
        self._add_checkbutton(sec5.content, "Bật thông báo Telegram:", self.telegram_enabled_var, help_key="telegram_enabled")
        self.telegram_bot_token_var = self._add_labeled_entry(sec5.content, "Bot Token:", "", show="*", entry_width=18, help_key="telegram_bot_token")
        self.telegram_chat_id_var = self._add_labeled_entry(sec5.content, "ID nhóm chat (có thể trống):", "", entry_width=18, help_key="telegram_chat_id")
        self.telegram_admin_ids_var = self._add_labeled_entry(sec5.content, "ID người điều khiển:", "", entry_width=18, help_key="telegram_admin_ids")

        # Nút Kiểm tra kết nối Telegram
        test_tg_btn = tk.Button(
            sec5.content, text="⚡ Gửi thử tin nhắn (Test Connection)",
            bg="#1e293b", fg=CYAN_LIVE, activebackground="#334155", activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"), relief=tk.FLAT, pady=3, cursor="hand2",
            command=self.test_telegram_connection
        )
        test_tg_btn.pack(fill=tk.X, pady=(4, 6))


        # Hướng dẫn nhanh lấy Token và ID
        tg_hint_lbl = tk.Label(
            sec5.content,
            text="💡 Token: Chat @BotFather lấy mã | ID: Chat @userinfobot",
            bg=PANEL_BG, fg="#64748b", font=("Segoe UI", 7, "italic"), justify=tk.LEFT
        )
        tg_hint_lbl.pack(fill=tk.X, pady=(2, 4))

        tk.Button(
            sec5.content, text="↺ Khôi phục mặc định Mục 2 (Telegram)", bg="#161e2e", fg="#94a3b8",
            activebackground="#25334c", activeforeground=GOLD_ACCENT,
            font=("Segoe UI", 7, "bold"), relief=tk.FLAT, pady=2, cursor="hand2",
            command=lambda: self.reset_section_settings(2)
        ).pack(fill=tk.X, pady=(4, 2))

        # Mục 3 (Lệnh tay) + Mục 4 (Copy kèo): cài đặt chuyển từ tab dưới lên menu (01/12/2026)
        try:
            self._build_menu_manual_sigcopy(menu_body)
        except Exception as _e:
            self._write_file_log(f"[MENU] Không dựng được Mục 3/4: {_e}", is_error=True)

        # KHỐI LƯU CÀI ĐẶT DUY NHẤT Ở ĐÁY CÙNG MENU TRÁI (DƯỚI CÙNG GIAO DIỆN)
        save_card = tk.Frame(left_panel, bg="#121722", padx=8, pady=6, highlightthickness=1, highlightbackground="#263147")
        save_card.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 4))
        menu_scroll_outer.pack(fill=tk.BOTH, expand=True)  # pack sau nút Lưu để nút Lưu luôn hiện ở đáy

        self.save_settings_btn = tk.Button(
            save_card,
            text="💾 LƯU CÀI ĐẶT NGAY (SAVE)",
            bg="#0d7a46",
            fg="#ffffff",
            activebackground="#159f54",
            activeforeground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=5,
            cursor="hand2",
            command=self.manual_save_user_settings
        )
        self.save_settings_btn.pack(fill=tk.X, pady=(1, 2))

        # Hàng 2 nút Xuất / Nhập cấu hình tinh gọn, tối giản (Slate thanh lịch, không màu mè)
        io_row = tk.Frame(save_card, bg="#121722")
        io_row.pack(fill=tk.X, pady=(2, 2))

        self.export_settings_btn = tk.Button(
            io_row,
            text="📤 Xuất Cấu Hình",
            bg="#1e293b",
            fg="#cbd5e1",
            activebackground="#334155",
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=6,
            pady=3,
            cursor="hand2",
            command=self.export_settings_file
        )
        self.export_settings_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2))

        self.import_settings_btn = tk.Button(
            io_row,
            text="📥 Nhập Cấu Hình",
            bg="#1e293b",
            fg="#cbd5e1",
            activebackground="#334155",
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=6,
            pady=3,
            cursor="hand2",
            command=self.import_settings_file
        )
        self.import_settings_btn.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(2, 0))

        self.save_defaults_btn = tk.Button(
            save_card,
            text="Lưu cấu hình mặc định",
            bg="#1e293b",
            fg="#fbbf24",
            activebackground="#334155",
            activeforeground="#fde68a",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=6,
            pady=3,
            cursor="hand2",
            command=self.save_current_as_defaults
        )
        self.save_defaults_btn.pack(fill=tk.X, pady=(2, 2))

        self.save_status_lbl = tk.Label(
            save_card,
            text="✓ Tự động lưu: ĐÃ BẬT (Sẵn sàng)",
            bg="#121722",
            fg="#10b981",
            font=("Consolas", 7, "bold"),
            anchor="center"
        )
        self.save_status_lbl.pack(fill=tk.X, pady=(2, 0))

        # Kiểm tra thông số nhập (chỉ giao diện, không đổi luật giao dịch): ô sai tô đỏ, ô cần lưu ý tô cam, lý do hiện ngay dưới đây
        self.param_issue_lbl = tk.Label(
            save_card, text="", bg="#121722", fg="#ff6b6b", font=("Segoe UI", 7, "bold"),
            justify=tk.LEFT, anchor="w", wraplength=410
        )
        self._install_param_validation()
        self._apply_params_lock()  # khởi động ở trạng thái KHÓA

        # BẢNG THÔNG TIN PHIÊN & TÓM TẮT AI NẰM Ở GIỮA MENU TRÁI (CO GIÃN TỰ NHIÊN)
        info_card = tk.Frame(menu_body, bg="#131822", padx=10, pady=8, highlightthickness=1, highlightbackground="#263147")
        info_card.pack(fill=tk.BOTH, expand=True, pady=(4, 4))

        info_top_row = tk.Frame(info_card, bg="#131822")
        info_top_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            info_top_row, text="THÔNG TIN PHIÊN",
            bg="#131822", fg=GOLD_ACCENT, font=("Segoe UI", 9, "bold"), anchor="w"
        ).pack(side=tk.LEFT)
        tk.Button(
            info_top_row, text="📂 Mở Log", bg="#232d3f", fg=CYAN_LIVE,
            activebackground=GOLD_ACCENT, activeforeground="#000000",
            font=("Segoe UI", 7, "bold"), relief=tk.FLAT, padx=6, pady=1, cursor="hand2",
            command=self.open_log_folder
        ).pack(side=tk.RIGHT)

        self.quick_info_lbl = tk.Label(
            info_card,
            text=(
                "• Mã giao dịch: XAUUSDm (M5)\n"
                "• Giá Live: Đang tải...\n"
                "• Lệnh đang mở: 0 lệnh\n"
                "• Lãi/Lỗ nổi: 0.00 USD"
            ),
            bg="#131822", fg=TEXT_MAIN, font=("Consolas", 8), justify=tk.LEFT, anchor="nw"
        )
        self.quick_info_lbl.pack(fill=tk.BOTH, expand=True)
        self._menu_bind_wheel(menu_scroll_outer)  # con lăn chuột ở bất kỳ đâu trong vùng cuộn -> cuộn menu

        # Dòng tiêu đề bên cột phải (18/12/2026: bỏ bot tự động -> không còn tiến trình AI / công tắc AUTO)
        sig_box = tk.Frame(right_panel, bg=PANEL_BG, padx=12, pady=6)
        sig_box.pack(fill=tk.X, pady=(0, 4))
        self.live_sig_box = sig_box
        sig_left = tk.Frame(sig_box, bg=PANEL_BG)
        sig_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.signal_title_lbl = tk.Label(
            sig_left, text="QUẢN LÝ LỆNH TAY & COPY KÈO TELEGRAM",
            bg=PANEL_BG, fg=GOLD_ACCENT, font=("Segoe UI", 11, "bold"), anchor="w"
        )
        self.signal_title_lbl.pack(fill=tk.X)
        self.signal_detail_lbl = tk.Label(
            sig_left,
            text="Rê chuột: Crosshair | Lăn chuột: Co giãn nến | Kéo chuột: Di chuyển | Chuột phải / Nháy đúp: Reset.",
            bg=PANEL_BG, fg=TEXT_MAIN, font=("Consolas", 8), justify=tk.LEFT, anchor="nw"
        )
        self.signal_detail_lbl.pack(fill=tk.X, pady=(2, 0))

        # Menu chuột phải trên biểu đồ kiểu TradingView
        self.chart_context_menu = tk.Menu(
            self.root, tearoff=0, bg="#19202c", fg=TEXT_MAIN,
            activebackground=GOLD_ACCENT, activeforeground="#000000",
            font=("Segoe UI", 9, "bold")
        )
        self.chart_context_menu.add_command(label="🔄 Reset biểu đồ (Auto-Fit)", command=self.reset_chart_view)
        self.chart_context_menu.add_separator()
        self.chart_context_menu.add_command(label="➕ Mở rộng nến (Phóng to ngang)", command=lambda: self.adjust_chart_horizontal_scale(0.75))
        self.chart_context_menu.add_command(label="➖ Thu hẹp nến (Xem nhiều nến hơn)", command=lambda: self.adjust_chart_horizontal_scale(1.35))

        # BỘ CHIA KHUNG KÉO GIÃN LINH HOẠT GIỮA BIỂU ĐỒ VÀ BẢNG LỆNH (VERTICAL PANEDWINDOW)
        self.right_paned = tk.PanedWindow(
            right_panel,
            orient=tk.VERTICAL,
            bg="#222c3c",
            bd=0,
            sashwidth=6,
            sashpad=1,
            sashrelief=tk.RAISED,
            sashcursor="size_ns",
            opaqueresize=False
        )
        self.right_paned.pack(fill=tk.BOTH, expand=True)

        # Biểu đồ Nến tương tác trực tiếp bằng chuột + Thanh công cụ chọn nhanh Khung M1/M5/M15/H1
        # Khung chứa: biểu đồ live HOẶC màn hình Backtest riêng (khi mở tab Backtest); đổi qua lại không đụng bot live
        self.chart_holder = tk.Frame(self.right_paned, bg=PANEL_BG)
        chart_frame = tk.Frame(self.chart_holder, bg=PANEL_BG)
        chart_frame.pack(fill=tk.BOTH, expand=True)
        self.live_chart_frame = chart_frame

        chart_toolbar = tk.Frame(chart_frame, bg="#131822", padx=10, pady=4, highlightthickness=1, highlightbackground="#232d3f")
        chart_toolbar.pack(fill=tk.X)

        tk.Label(
            chart_toolbar, text="XEM BIỂU ĐỒ:", bg="#131822", fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT, padx=(0, 6))

        # Chọn mã biểu đồ (18/12/2026: thay tab XAUUSD / BTCUSD cũ của bot tự động)
        self.chart_sym_btns = {}
        for pk_opt, txt in (("XAUUSD", "Vàng"), ("BTCUSD", "BTC")):
            b = tk.Button(
                chart_toolbar, text=txt,
                bg="#222c3c", fg=TEXT_MAIN,
                activebackground=GOLD_ACCENT, activeforeground="#000000",
                font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=10, pady=1, cursor="hand2",
                command=lambda p=pk_opt: self._switch_chart_symbol(p)
            )
            b.pack(side=tk.LEFT, padx=2)
            self.chart_sym_btns[pk_opt] = b
        tk.Frame(chart_toolbar, bg="#2a3447", width=1, height=16).pack(side=tk.LEFT, padx=6)

        self.tf_quick_btns = {}
        for tf_opt in ("M1", "M5", "M15", "H1"):
            b = tk.Button(
                chart_toolbar, text=tf_opt,
                bg="#222c3c", fg=TEXT_MAIN,
                activebackground=GOLD_ACCENT, activeforeground="#000000",
                font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=10, pady=1, cursor="hand2",
                command=lambda t=tf_opt: self.switch_chart_timeframe_quick(t)
            )
            b.pack(side=tk.LEFT, padx=2)
            self.tf_quick_btns[tf_opt] = b

        tk.Label(
            chart_toolbar, text="(TAY = lệnh bạn tự vào, SIGNAL = lệnh copy kèo; lệnh đã đóng xem ở tab Lịch sử)",
            bg="#131822", fg="#64748b", font=("Segoe UI", 7, "italic")
        ).pack(side=tk.LEFT, padx=(8, 0))

        self.ohlc_hover_lbl = tk.Label(
            chart_toolbar, text="Rê chuột lên nến để xem giá OHLC & Thời gian",
            bg="#131822", fg=CYAN_LIVE, font=("Consolas", 8, "bold"), anchor="e"
        )
        self.ohlc_hover_lbl.pack(side=tk.RIGHT, padx=(6, 0))

        self.fig = Figure(figsize=(9, 4.4), dpi=100, facecolor=PANEL_BG)
        self.ax = self.fig.add_subplot(111)
        self._style_axes()

        self.canvas = FigureCanvasTkAgg(self.fig, master=chart_frame)
        self.canvas_widget = self.canvas.get_tk_widget()
        self.canvas_widget.pack(fill=tk.BOTH, expand=True)

        self.canvas.mpl_connect("scroll_event", self._on_mouse_scroll)
        self.canvas.mpl_connect("button_press_event", self._on_mouse_press)
        self.canvas.mpl_connect("button_release_event", self._on_mouse_release)
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_motion)
        self.canvas.mpl_connect("resize_event", lambda e: setattr(self, "_chart_bg_bbox", None))

        # KHU VỰC DƯỚI CÙNG (18/12/2026, bỏ bot tự động): LỆNH TAY | COPY KÈO | LỊCH SỬ | NHẬT KÝ
        self.bottom_notebook = ttk.Notebook(self.right_paned)

        self.manual_tab = tk.Frame(self.bottom_notebook, bg=PANEL_BG)
        self.bottom_notebook.add(self.manual_tab, text="LỆNH TAY")
        try:
            self._build_manual_tab_ui(self.manual_tab)
        except Exception as _e:
            self._write_file_log(f"[LỆNH TAY] Không dựng được tab: {_e}", is_error=True)

        self.sigcopy_tab = tk.Frame(self.bottom_notebook, bg=PANEL_BG)
        self.bottom_notebook.add(self.sigcopy_tab, text="COPY KÈO")
        try:
            self._build_sigcopy_tab_ui(self.sigcopy_tab)
        except Exception as _e:
            self._write_file_log(f"[COPY KÈO] Không dựng được tab: {_e}", is_error=True)

        history_tab = tk.Frame(self.bottom_notebook, bg=PANEL_BG)
        self.bottom_notebook.add(history_tab, text="LỊCH SỬ & XUẤT EXCEL")
        self._build_history_tab_ui(history_tab)

        log_tab = tk.Frame(self.bottom_notebook, bg=PANEL_BG)
        self.bottom_notebook.add(log_tab, text="NHẬT KÝ")
        self._build_log_tab_ui(log_tab)

        # Số LOGIC của tab (code dùng số này): 2 Lịch sử, 4 Lệnh tay, 5 Copy kèo, 6 Nhật ký (0, 1, 3 đã bỏ 18/12/2026)
        self.history_tab = history_tab
        self._tab_logical_order = [None, None, history_tab, None, self.manual_tab, self.sigcopy_tab, log_tab]
        self.bottom_notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Đưa Khung Biểu Đồ và Bảng Lệnh Đa Tab vào PanedWindow kéo giãn linh hoạt
        self.right_paned.add(self.chart_holder, minsize=180, stretch="always")
        self.right_paned.add(self.bottom_notebook, minsize=120, stretch="always")

        self.right_paned.bind("<ButtonRelease-1>", self._on_sash_released, add="+")
        self.right_paned.bind("<Double-Button-1>", self._on_paned_double_click, add="+")
        self.root.after(150, self._init_right_paned_sash)
        self.root.after(300, self._apply_panels_visibility)

    def _build_log_tab_ui(self, log_tab: tk.Frame):
        """Tab NHẬT KÝ (18/12/2026, thay khung nhật ký trong tab XAUUSD/BTCUSD cũ của bot tự động)."""
        hdr = tk.Frame(log_tab, bg="#131822", padx=4, pady=2)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="NHẬT KÝ HỆ THỐNG", bg="#131822", fg=CYAN_LIVE,
                 font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(2, 0))
        tk.Button(
            hdr, text="Thư mục Log", bg="#232d3f", fg=TEXT_MAIN,
            activebackground=GOLD_ACCENT, activeforeground="#000000",
            font=("Segoe UI", 7, "bold"), relief=tk.FLAT, padx=5, pady=1, cursor="hand2",
            command=self.open_log_folder
        ).pack(side=tk.RIGHT, padx=(2, 0))
        tk.Button(
            hdr, text="Log lỗi", bg="#5c232d", fg="#ffffff",
            activebackground=RED_DOWN, activeforeground="#ffffff",
            font=("Segoe UI", 7, "bold"), relief=tk.FLAT, padx=5, pady=1, cursor="hand2",
            command=self.open_error_log_file
        ).pack(side=tk.RIGHT)
        log_txt = tk.Text(log_tab, bg="#0f141d", fg="#b7bdc6", font=("Consolas", 8), relief=tk.FLAT)
        log_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 3))
        self.log_text_by_profile = {"LOG": log_txt}
        self.log_text = log_txt

    def _switch_chart_symbol(self, pk: str):
        """Nút Vàng / BTC trên thanh công cụ biểu đồ (18/12/2026): đổi mã biểu đồ + bộ cài đặt tab rồi vẽ lại."""
        try:
            self._switch_active_profile(pk)
            for k, b in getattr(self, "chart_sym_btns", {}).items():
                b.config(bg=GOLD_ACCENT if k == pk else "#222c3c", fg="#000000" if k == pk else TEXT_MAIN)
            self.user_zoomed = False
            self.saved_xlim = None
            self.saved_ylim = None
            self._last_drawn_chart_key = None
            self._refresh_realtime_chart(force_full_redraw=True)
        except Exception as e:
            self.log_error("SWITCH_CHART_SYMBOL", e, show_in_ui=False)

    def _deselect_all_orders_and_reset(self, event=None):
        """Phím ESC: thôi soi lệnh đã đóng và đưa biểu đồ về trạng thái ban đầu."""
        self._selected_deal_ticket_focus = None
        self.reset_chart_view()

    def _build_history_tab_ui(self, hist_tab: tk.Frame):
        """Dựng giao diện Lịch Sử Giao Dịch: Lọc theo Hôm nay / Khoảng ngày qua Lịch Pop-up & Xuất Excel."""
        today_iso = datetime.now(tz=VN_TZ).strftime("%Y-%m-%d")
        self.hist_start_var = tk.StringVar(value=today_iso)
        self.hist_end_var = tk.StringVar(value=today_iso)
        self.hist_symbol_var = tk.StringVar(value="Tất cả")
        self._cached_hist_deals = []

        hist_top_bar = tk.Frame(hist_tab, bg=PANEL_BG, pady=4, padx=6)
        hist_top_bar.pack(fill=tk.X)

        # Cụm bên trái: Lọc ngày bắt đầu, ngày kết thúc và xem lịch sử
        left_ctrl = tk.Frame(hist_top_bar, bg=PANEL_BG)
        left_ctrl.pack(side=tk.LEFT, fill=tk.Y)

        # Khoảng ngày: 1 nút "Từ -> Đến", bấm mở Lịch Lãi/Lỗ (mỗi ngày ghi lãi xanh / lỗ đỏ, bấm 2 ngày để chọn khoảng)
        self.hist_range_btn = tk.Button(
            left_ctrl, text="", bg="#131822", fg=TEXT_MAIN, activebackground="#232d3f", activeforeground=GOLD_ACCENT,
            font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=2, cursor="hand2",
            highlightthickness=1, highlightbackground="#2b3648", command=self._open_pnl_calendar
        )
        self.hist_range_btn.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(left_ctrl, text="Mã:", bg=PANEL_BG, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 2))
        sym_cb = ttk.Combobox(left_ctrl, textvariable=self.hist_symbol_var, values=["Tất cả", "XAUUSD", "BTCUSD", "USOIL"], width=8, state="readonly")
        sym_cb.pack(side=tk.LEFT, padx=(0, 4))


        tk.Button(
            left_ctrl, text="⟳ Làm mới", bg="#232d3f", fg=CYAN_LIVE, activebackground=CYAN_LIVE, activeforeground="#000000",
            font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=8, pady=2, cursor="hand2",
            command=self._refresh_history_tab
        ).pack(side=tk.LEFT, padx=(0, 6))

        # Cụm bên phải: Nút chọn nhanh (Hôm Nay, Hôm Qua, 7 Ngày, 30 Ngày) & Nút Xuất Excel
        right_ctrl = tk.Frame(hist_top_bar, bg=PANEL_BG)
        right_ctrl.pack(side=tk.RIGHT, fill=tk.Y)

        tk.Button(
            right_ctrl, text="⛶ Mở Rộng", bg="#1f293d", fg=TEXT_MAIN,
            activebackground=GOLD_ACCENT, activeforeground="#000000",
            font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=6, pady=2, cursor="hand2",
            command=self.toggle_bottom_panel_expand
        ).pack(side=tk.RIGHT, padx=(4, 0))

        tk.Button(
            right_ctrl, text="📊 XUẤT EXCEL", bg="#107c41", fg="#ffffff",
            font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=10, pady=2, cursor="hand2",
            command=self.export_history_to_excel
        ).pack(side=tk.RIGHT, padx=4)

        # Cụm nút chọn nhanh ĐÃ ẨN (người dùng yêu cầu 19/11/2026): chọn ngày bằng nút khoảng ngày/lịch.
        # Vẫn tạo nút (không pack) để phần tô sáng nút đang chọn không lỗi.
        quick_seg = tk.Frame(right_ctrl, bg="#2b3648", padx=1, pady=1)
        self._hist_quick_btns = {}
        for q_key, q_txt, q_fn in (
            ("today", "Hôm nay", self._set_history_today),
            ("yesterday", "Hôm qua", self._set_history_yesterday),
            ("7d", "7 ngày", self._set_history_7days),
            ("30d", "30 ngày", self._set_history_30days),
            ("month", "Tháng này", self._set_history_this_month),
        ):
            q_btn = tk.Button(
                quick_seg, text=q_txt, bg="#19202c", fg=TEXT_MUTED, activebackground=GOLD_ACCENT, activeforeground="#000000",
                font=("Segoe UI", 8, "bold"), relief=tk.FLAT, bd=0, padx=9, pady=2, cursor="hand2", command=q_fn
            )
            q_btn.pack(side=tk.LEFT, padx=(1 if self._hist_quick_btns else 0, 0))
            self._hist_quick_btns[q_key] = q_btn
        for _v in (self.hist_start_var, self.hist_end_var):
            _v.trace_add("write", lambda *_a: self._update_hist_range_btn())
        self._update_hist_range_btn()

        # Thanh tổng kết số liệu: các ô chỉ số gọn (tiêu đề mờ + số đậm, lãi xanh / lỗ đỏ)
        summary_bar = tk.Frame(hist_tab, bg="#131822", padx=6, pady=3)
        summary_bar.pack(fill=tk.X, padx=6, pady=(0, 3))
        self.hist_kpi_lbls = {}
        for k_key, k_title in (("total", "Lệnh"), ("win", "Thắng ≥1R"), ("be", "Hòa/BE+"), ("loss", "Thua"),
                               ("wr", "Win rate"), ("pnl", "Lãi/Lỗ ròng"), ("pf", "PF")):
            k_card = tk.Frame(summary_bar, bg="#19202c", padx=8, pady=1)
            k_card.pack(side=tk.LEFT, padx=(0, 5))
            tk.Label(k_card, text=k_title, bg="#19202c", fg=TEXT_MUTED, font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(0, 5))
            k_val = tk.Label(k_card, text="---", bg="#19202c", fg=TEXT_MAIN, font=("Consolas", 9, "bold"))
            k_val.pack(side=tk.LEFT)
            self.hist_kpi_lbls[k_key] = k_val
        self.hist_summary_lbl = tk.Label(
            summary_bar, text="Đang tải lịch sử giao dịch...",
            bg="#131822", fg=TEXT_MUTED, font=("Segoe UI", 8, "bold"), anchor="e"
        )
        self.hist_summary_lbl.pack(side=tk.RIGHT)

        # Bảng Treeview lịch sử
        hist_container = tk.Frame(hist_tab, bg=PANEL_BG)
        hist_container.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 4))

        hist_cols = ("ticket", "time", "duration", "symbol", "type", "volume", "open_price", "close_price", "sl", "tp", "profit", "r_ratio", "category", "status")
        hist_headers = {
            "ticket": "Mã Lệnh",
            "time": "Giờ Vào → Ra",
            "duration": "Thời Gian",
            "symbol": "Mã",
            "type": "Loại",
            "volume": "Lot",
            "open_price": "Giá Vào",
            "close_price": "Giá Đóng",
            "sl": "SL",
            "tp": "TP",
            "profit": "Lãi Ròng ($)",
            "r_ratio": "Tỷ Lệ R",
            "category": "Phân Loại",
            "status": "Trạng Thái / Kết Quả"
        }
        hist_widths = {
            "ticket": 85, "time": 105, "duration": 80, "symbol": 70, "type": 50, "volume": 45,
            "open_price": 85, "close_price": 85, "sl": 75, "tp": 75, "profit": 90,
            "r_ratio": 70, "category": 85, "status": 170
        }

        self.hist_tree = ttk.Treeview(hist_container, columns=hist_cols, show="headings", height=5)
        hist_sb = ttk.Scrollbar(hist_container, orient="vertical", command=self.hist_tree.yview)
        self.hist_tree.configure(yscrollcommand=hist_sb.set)
        hist_sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.hist_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for c in hist_cols:
            self.hist_tree.heading(c, text=hist_headers[c])
            self.hist_tree.column(c, width=hist_widths[c], anchor=tk.CENTER)

        self.hist_tree.tag_configure("tag_win", foreground=GREEN_UP)
        self.hist_tree.tag_configure("tag_loss", foreground=RED_DOWN)
        self.hist_tree.tag_configure("tag_be", foreground=GOLD_ACCENT)

        self.hist_tree.bind("<Button-1>", lambda e: "break" if self.hist_tree.identify_region(e.x, e.y) == "heading" else None)
        self.hist_tree.bind("<Double-1>", self._on_hist_tree_double_click)

    def _get_selected_tickets_for_profile(self, profile_key: str = None) -> set:
        """Lệnh đã đóng đang soi trên biểu đồ (nháy đúp ở tab Lịch sử); trống nếu không soi lệnh nào."""
        t = getattr(self, "_selected_deal_ticket_focus", None)
        return {int(t)} if t else set()

    def _on_hist_tree_double_click(self, event=None):
        """Nháy đúp một lệnh ở tab Lịch sử: đổi biểu đồ sang mã của lệnh và soi nến khớp lệnh."""
        try:
            sel = self.hist_tree.selection()
            if not sel:
                return
            vals = self.hist_tree.item(sel[0], "values")
            if not vals:
                return
            ticket = int(str(vals[0]).replace("#", "").strip())
            sym = str(vals[3]).strip()
            target_pk = "BTCUSD" if "BTC" in sym.upper() else "XAUUSD"
            self._switch_active_profile(target_pk)
            self._selected_deal_ticket_focus = ticket
            self.saved_ylim = None
            self._refresh_realtime_chart(force_full_redraw=True)
            self.show_toast(f"Đang xem lại nến khớp lệnh #{ticket} trên biểu đồ {target_pk} (Esc để thôi)")
        except Exception as e:
            self.log_error("HIST_TREE_DOUBLE_CLICK", e, show_in_ui=False)

    # Chiều cao mặc định bảng lệnh dưới biểu đồ (02/12/2026: 240 -> 190 cho biểu đồ cao hơn, người dùng yêu cầu)
    BOTTOM_PANEL_DEFAULT_H = 190

    def _init_right_paned_sash(self):
        """Đặt vị trí ban đầu cho thanh kéo giãn giữa Biểu đồ và Bảng lệnh."""
        if not hasattr(self, "right_paned") or self.right_paned is None or not self.right_paned.winfo_exists():
            return
        try:
            self.root.update_idletasks()
            total_h = self.right_paned.winfo_height()
            if total_h > 350:
                saved_h = getattr(self, "_saved_bottom_panel_h", self.BOTTOM_PANEL_DEFAULT_H)
                if not isinstance(saved_h, (int, float)) or saved_h < 120 or saved_h > total_h - 180:
                    saved_h = self.BOTTOM_PANEL_DEFAULT_H
                target_sash_y = max(180, total_h - int(saved_h))
                self.right_paned.sash_place(0, 0, target_sash_y)
        except Exception:
            pass

    def _on_sash_released(self, event=None):
        """Lưu lại chiều cao bảng lệnh khi người dùng thả chuột kéo thanh splitter.
        opaqueresize=False: thanh ngăn chỉ dời SAU khi lớp PanedWindow xử lý lần thả chuột (chạy sau hàm này) -> đọc
        chiều cao ngay thì ra chiều cao CŨ (lỗi: mở lại app luôn về mặc định, 02/12/2026). Đợi 80ms rồi mới đọc."""
        if event is not None:
            try:
                self.root.after(80, self._on_sash_released)
            except Exception:
                pass
            return
        if not hasattr(self, "bottom_notebook") or self.bottom_notebook is None or not self.bottom_notebook.winfo_exists():
            return
        if not self.bottom_notebook.winfo_manager():
            return  # bảng dưới đang tự ẩn: không lưu chiều cao
        try:
            h = self.bottom_notebook.winfo_height()
            if h >= 120:
                self._saved_bottom_panel_h = h
                self.save_user_settings()
        except Exception:
            pass

    # ===== Hiện / ẩn khung tín hiệu + bảng dưới bằng ô tick ở đầu menu (06/12/2026, chỉ giao diện) =====
    def _panels_on_toggle(self):
        self._apply_panels_visibility()
        try:
            self.save_user_settings()
        except Exception:
            pass
        try:
            if self.__dict__.get("_pa_list") is not None:
                with self._pa_lock():
                    self._pa_save()
        except Exception:
            pass

    def _panels_sig_box(self):
        """Khung tín hiệu live; None khi đang mở màn hình Backtest (khung này do Backtest ẩn/hiện)."""
        ws = getattr(self, "bt_ws_frame", None)
        try:
            if ws is not None and ws.winfo_exists() and ws.winfo_manager():
                return None
        except Exception:
            return None
        return getattr(self, "live_sig_box", None)

    def _panels_shown(self) -> bool:
        var = getattr(self, "show_panels_var", None)
        try:
            return True if var is None else bool(var.get())
        except Exception:
            return True

    def _apply_panels_visibility(self):
        """Tick = hiện khung tín hiệu + bảng dưới; bỏ tick = ẩn cả hai cho biểu đồ chiếm hết chỗ."""
        try:
            show = self._panels_shown()
            sb = self._panels_sig_box()
            nb = getattr(self, "bottom_notebook", None)
            if show:
                if sb is not None and not sb.winfo_manager():
                    sb.pack(fill=tk.X, pady=(0, 4), before=self.right_paned)
                if nb is not None and not nb.winfo_manager():
                    self.right_paned.add(nb, minsize=120, stretch="always")
                    self.root.after_idle(self._init_right_paned_sash)  # về đúng chiều cao bảng đã lưu
            else:
                if sb is not None and sb.winfo_manager():
                    sb.pack_forget()
                if nb is not None and nb.winfo_manager():
                    self.right_paned.forget(nb)
        except Exception:
            pass

    def _on_paned_double_click(self, event):
        """Bắt sự kiện nhấp đúp vào thanh phân cách để mở rộng / thu gọn nhanh."""
        if not hasattr(self, "right_paned") or self.right_paned is None or not self.right_paned.winfo_exists():
            return
        try:
            ident = self.right_paned.identify(event.x, event.y)
            if ident and len(ident) > 1 and ident[1] == "sash":
                self.toggle_bottom_panel_expand()
        except Exception:
            pass

    def toggle_bottom_panel_expand(self):
        """Chuyển đổi nhanh giữa chiều cao chuẩn (~240px) và chiều cao mở rộng (~480px) của Bảng lệnh."""
        if not hasattr(self, "right_paned") or self.right_paned is None or not self.right_paned.winfo_exists():
            return
        try:
            total_h = self.right_paned.winfo_height()
            if total_h <= 300:
                return
            cur_nb_h = self.bottom_notebook.winfo_height()
            if cur_nb_h < 320:
                target_nb_h = min(total_h - 180, max(460, int(total_h * 0.58)))
            else:
                target_nb_h = self.BOTTOM_PANEL_DEFAULT_H
            target_sash_y = max(180, total_h - target_nb_h)
            self.right_paned.sash_place(0, 0, target_sash_y)
            self._saved_bottom_panel_h = target_nb_h
            self.save_user_settings()
        except Exception as e:
            self.log_error("TOGGLE_PANEL_EXPAND", e)

    def _set_history_today(self):
        t_str = datetime.now(tz=VN_TZ).strftime("%Y-%m-%d")
        self.hist_start_var.set(t_str)
        self.hist_end_var.set(t_str)
        self._refresh_history_tab()

    def _set_history_yesterday(self):
        y_str = (datetime.now(tz=VN_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")
        self.hist_start_var.set(y_str)
        self.hist_end_var.set(y_str)
        self._refresh_history_tab()

    def _set_history_7days(self):
        now_dt = datetime.now(tz=VN_TZ)
        self.hist_start_var.set((now_dt - timedelta(days=7)).strftime("%Y-%m-%d"))
        self.hist_end_var.set(now_dt.strftime("%Y-%m-%d"))
        self._refresh_history_tab()

    def _set_history_30days(self):
        now_dt = datetime.now(tz=VN_TZ)
        self.hist_start_var.set((now_dt - timedelta(days=30)).strftime("%Y-%m-%d"))
        self.hist_end_var.set(now_dt.strftime("%Y-%m-%d"))
        self._refresh_history_tab()

    def _set_history_this_month(self):
        now_dt = datetime.now(tz=VN_TZ)
        self.hist_start_var.set(now_dt.replace(day=1).strftime("%Y-%m-%d"))
        self.hist_end_var.set(now_dt.strftime("%Y-%m-%d"))
        self._refresh_history_tab()

    def _hist_quick_ranges(self) -> dict:
        """Khoảng ngày của các nút chọn nhanh (giống các hàm _set_history_*)."""
        now_dt = datetime.now(tz=VN_TZ)
        t = now_dt.strftime("%Y-%m-%d")
        y = (now_dt - timedelta(days=1)).strftime("%Y-%m-%d")
        return {
            "today": (t, t), "yesterday": (y, y),
            "7d": ((now_dt - timedelta(days=7)).strftime("%Y-%m-%d"), t),
            "30d": ((now_dt - timedelta(days=30)).strftime("%Y-%m-%d"), t),
            "month": (now_dt.replace(day=1).strftime("%Y-%m-%d"), t),
        }

    def _update_hist_range_btn(self):
        """Ghi khoảng ngày lên nút lịch và tô vàng nút chọn nhanh đang khớp (chỉ giao diện)."""
        try:
            s_iso, e_iso = self.hist_start_var.get().strip(), self.hist_end_var.get().strip()
            try:
                s_txt = datetime.strptime(s_iso, "%Y-%m-%d").strftime("%d/%m/%Y")
                e_txt = datetime.strptime(e_iso, "%Y-%m-%d").strftime("%d/%m/%Y")
                txt = f"📅  {s_txt}" if s_iso == e_iso else f"📅  {s_txt}  →  {e_txt}"
            except ValueError:
                txt = f"📅  {s_iso} → {e_iso}"
            if hasattr(self, "hist_range_btn"):
                self.hist_range_btn.config(text=txt + "  ▾")
            active = next((k for k, rg in self._hist_quick_ranges().items() if rg == (s_iso, e_iso)), None)
            for k, b in getattr(self, "_hist_quick_btns", {}).items():
                b.config(bg=(GOLD_ACCENT if k == active else "#19202c"), fg=("#000000" if k == active else TEXT_MUTED))
        except Exception:
            pass

    def _hist_filter_args(self):
        """(symbol, profile_key, magic_scope) theo ô Mã của tab Lịch Sử (18/12/2026: luôn mọi lệnh tay + copy kèo)."""
        sym_choice = self.hist_symbol_var.get().strip()
        if sym_choice == "USOIL":
            return self._manual_mgr_symbol("USOIL") or "USOILm", None, "ALL"
        if sym_choice in ("XAUUSD", "BTCUSD"):
            sym = str((getattr(self, "profile_settings", {}).get(sym_choice) or {}).get("symbol", "")).strip()
            return sym or DEFAULT_PROFILE_SETTINGS[sym_choice]["symbol"], None, "ALL"
        return None, None, "ALL"

    def _hist_fetch_daily_pnl(self, start_iso: str, end_iso: str) -> dict:
        """Lãi/lỗ theo ngày cho Lịch (cùng bộ lọc với bảng; không ghi bộ đệm dùng chung của luật giao dịch)."""
        sym_filter, pk_hist, magic_scope = self._hist_filter_args()
        deals = self._get_closed_deals_by_range(
            symbol=sym_filter, start_date_str=start_iso, end_date_str=end_iso, use_cache=False,
            profile_key=pk_hist, magic_scope=magic_scope, store_cache=False,
        )
        return daily_pnl(deals)

    def _open_pnl_calendar(self):
        """Mở Lịch Lãi/Lỗ: chọn khoảng ngày (bấm 2 ngày) rồi Áp dụng -> nạp lại bảng Lịch Sử."""
        def _apply(s_iso, e_iso):
            self.hist_start_var.set(s_iso)
            self.hist_end_var.set(e_iso)
            self._refresh_history_tab()
        try:
            PnlCalendarDialog(self.root, self.hist_start_var.get(), self.hist_end_var.get(),
                              fetch_daily=self._hist_fetch_daily_pnl, on_apply=_apply,
                              today=datetime.now(tz=VN_TZ).date())
        except Exception as e:
            self.log_error("PNL_CALENDAR", e, show_in_ui=False)

    def _refresh_history_tab(self):
        """Truy vấn MT5 và nạp danh sách lệnh đóng theo khung thời gian đã chọn vào bảng Lịch Sử."""
        if not hasattr(self, "hist_tree") or not self.hist_tree.winfo_exists():
            return
        start_s = self.hist_start_var.get().strip()
        end_s = self.hist_end_var.get().strip()
        sym_choice = self.hist_symbol_var.get().strip()

        sym_filter, pk_hist, magic_scope = self._hist_filter_args()

        deals = self._get_closed_deals_by_range(
            symbol=sym_filter,
            start_date_str=start_s,
            end_date_str=end_s,
            use_cache=False,
            profile_key=pk_hist,
            magic_scope=magic_scope,
        )
        self._cached_hist_deals = deals

        for item in self.hist_tree.get_children():
            self.hist_tree.delete(item)

        total_deals = len(deals)
        wins = sum(1 for d in deals if d.get("category") == "WIN")
        losses = sum(1 for d in deals if d.get("category") == "LOSS")
        bes = sum(1 for d in deals if d.get("category") == "BE+")
        net_sum = sum(d.get("net_pnl", 0.0) for d in deals)
        gross_profit = sum(d.get("net_pnl", 0.0) for d in deals if d.get("net_pnl", 0.0) > 0)
        gross_loss = abs(sum(d.get("net_pnl", 0.0) for d in deals if d.get("net_pnl", 0.0) < 0))
        pf = (gross_profit / gross_loss) if gross_loss > 0 else (99.9 if gross_profit > 0 else 0.0)

        valid_trades = wins + losses
        win_rate = (wins / valid_trades * 100.0) if valid_trades > 0 else 0.0
        wr_str = f"{win_rate:.1f}%" if valid_trades > 0 else "---"

        kpi = getattr(self, "hist_kpi_lbls", {})
        if kpi:
            pnl_col = GREEN_UP if net_sum > 0 else (RED_DOWN if net_sum < 0 else TEXT_MAIN)
            for k_key, k_txt, k_col in (
                ("total", str(total_deals), TEXT_MAIN), ("win", str(wins), GREEN_UP), ("be", str(bes), GOLD_ACCENT),
                ("loss", str(losses), RED_DOWN), ("wr", wr_str, TEXT_MAIN), ("pnl", f"{net_sum:+,.2f} $", pnl_col),
                ("pf", (f"{pf:.2f}" if total_deals else "---"), TEXT_MAIN),
            ):
                if k_key in kpi:
                    kpi[k_key].config(text=k_txt, fg=k_col if total_deals else TEXT_MUTED)
            self.hist_summary_lbl.config(text=("" if total_deals else "Không có lệnh đóng trong khoảng này"), fg=TEXT_MUTED)
        else:
            self.hist_summary_lbl.config(
                text=f"Tổng: {total_deals} lệnh | Win Rate: {wr_str} | Tổng Lãi/Lỗ: {net_sum:+.2f}$ | PF: {pf:.2f}",
                fg=(GREEN_UP if net_sum >= 0 else RED_DOWN) if total_deals > 0 else GOLD_ACCENT)

        for d in deals:
            cat = d.get("category", "BE+")
            tag = "tag_win" if cat == "WIN" else ("tag_loss" if cat == "LOSS" else "tag_be")
            self.hist_tree.insert(
                "", tk.END,
                values=(
                    str(d["ticket"]),
                    d["time_display"],
                    d.get("duration", "---"),
                    d["symbol"],
                    d["type"],
                    f"{d['volume']:.2f}",
                    f"{d['open_price']:.2f}" if d["open_price"] > 0 else "---",
                    f"{d['close_price']:.2f}",
                    f"{d.get('sl', 0.0):.2f}" if d.get('sl', 0.0) > 0 else "---",
                    f"{d.get('tp', 0.0):.2f}" if d.get('tp', 0.0) > 0 else "---",
                    f"{d['net_pnl']:+.2f} $",
                    d.get("r_ratio_str", "---"),
                    cat,
                    d["status"]
                ),
                tags=(tag,)
            )

    def export_history_to_excel(self):
        """Xuất danh sách lệnh trong khung thời gian đang chọn ra file Excel (.xlsx / .csv)."""
        deals = getattr(self, "_cached_hist_deals", [])
        if not deals:
            messagebox.showwarning("Thông Báo", "Không có dữ liệu lệnh nào trong khung thời gian đã chọn để xuất file!")
            return

        start_s = self.hist_start_var.get().strip().replace("-", "")
        end_s = self.hist_end_var.get().strip().replace("-", "")
        default_fn = f"Lich_Su_Trading_AI_PRO_{start_s}_{end_s}.xlsx"

        file_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Lưu File Báo Cáo Lịch Sử Giao Dịch",
            initialfile=default_fn,
            filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv"), ("Tất cả tập tin", "*.*")]
        )
        if not file_path:
            return

        rows = []
        for idx, d in enumerate(deals, start=1):
            rows.append({
                "STT": idx,
                "Mã Lệnh (Ticket)": d["ticket"],
                "Ngày": d.get("date", "---"),
                "Giờ Vào": d.get("open_time", "---"),
                "Giờ Đóng": d.get("close_time", "---"),
                "Thời Gian Giữ": d.get("duration", "---"),
                "Cặp Giao Dịch": d["symbol"],
                "Loại Lệnh": d["type"],
                "Khối Lượng (Lot)": d["volume"],
                "Giá Vào (Entry)": d["open_price"],
                "Giá Đóng (Close)": d["close_price"],
                "Cắt Lỗ (SL)": d.get("sl", 0.0),
                "Chốt Lời (TP)": d.get("tp", 0.0),
                "Lãi Ròng Net ($)": round(d["net_pnl"], 2),
                "Tỷ Lệ R": d.get("r_ratio_str", "---"),
                "Phân Loại": d.get("category", "---"),
                "Trạng Thái / Kết Quả": d.get("status", "---"),
            })

        try:
            df_exp = pd.DataFrame(rows)
            if file_path.lower().endswith(".csv"):
                df_exp.to_csv(file_path, index=False, encoding="utf-8-sig")
            else:
                try:
                    df_exp.to_excel(file_path, index=False, engine="openpyxl")
                except Exception:
                    if not file_path.lower().endswith(".csv"):
                        file_path = file_path.rsplit(".", 1)[0] + ".csv"
                    df_exp.to_csv(file_path, index=False, encoding="utf-8-sig")

            self.log(f"📊 Đã xuất file báo cáo lịch sử thành công ({len(deals)} lệnh): {file_path}")
            messagebox.showinfo(
                "Xuất File Thành Công",
                f"Đã xuất thành công {len(deals)} lệnh vào file:\n{file_path}\n\nBạn có thể mở trực tiếp bằng Microsoft Excel!"
            )
        except Exception as e:
            self.log_error("EXPORT_EXCEL", e)
            messagebox.showerror("Lỗi Xuất File", f"Không thể lưu file báo cáo:\n{e}")

    # =========================================================================
    # TỰ ĐỘNG LƯU & KHÔI PHỤC CÀI ĐẶT NGƯỜI DÙNG THEO TỪNG TAB (XAUUSD / BTCUSD)
    # =========================================================================
    @staticmethod
    def _format_duration(duration_seconds: int) -> str:
        """Định dạng thời gian giữ lệnh thành chuỗi hiển thị trực quan (VD: 45s, 12p 30s, 1h 15p)."""
        if duration_seconds < 0:
            duration_seconds = 0
        if duration_seconds < 60:
            return f"{duration_seconds}s"
        m = duration_seconds // 60
        s = duration_seconds % 60
        if m < 60:
            return f"{m}p {s:02d}s"
        h = m // 60
        rem_m = m % 60
        return f"{h}h {rem_m:02d}p"

    def _get_settings_vars_map(self) -> dict:
        # 18/12/2026: bỏ bot tự động -> hồ sơ tab chỉ còn mã biểu đồ, MT5, hiển thị và Telegram
        return {
            "symbol": self.symbol_var,
            "tf": self.tf_var,
            "mt5_path": self.mt5_path_var,
            "realtime_chart": self.realtime_chart_var,
            "chart_view_bars": self.chart_view_bars_var,
            "telegram_enabled": self.telegram_enabled_var,
            "telegram_bot_token": self.telegram_bot_token_var,
            "telegram_chat_id": self.telegram_chat_id_var,
            "telegram_admin_ids": self.telegram_admin_ids_var,
        }

    def show_toast(self, message: str, is_error: bool = False, duration_ms: int = 2000):
        """Hiển thị thông báo Toast tinh gọn ở góc trên bên phải cửa sổ Bot, tự động ẩn sau 2 giây (không chặn giao diện, Thread-Safe)."""
        if threading.current_thread() is not threading.main_thread():
            self._ui_after(0, lambda: self.show_toast(message, is_error, duration_ms))
            return
        try:
            if getattr(self, "_active_toast", None) is not None:
                try:
                    self._active_toast.destroy()
                except Exception:
                    pass
                self._active_toast = None

            toast = tk.Toplevel(self.root)
            self._active_toast = toast
            toast.overrideredirect(True)
            toast.attributes("-topmost", True)

            bg_color = "#1e293b"  # Slate tối thanh lịch, chuyên nghiệp, không màu mè
            border_color = "#ef4444" if is_error else "#10b981"
            fg_color = "#fca5a5" if is_error else "#6ee7b7"

            frame = tk.Frame(
                toast,
                bg=bg_color,
                padx=14,
                pady=8,
                highlightthickness=1,
                highlightbackground=border_color
            )
            frame.pack(fill=tk.BOTH, expand=True)

            icon_str = "⚠️" if is_error else "✓"
            tk.Label(
                frame,
                text=f"{icon_str}  {message}",
                bg=bg_color,
                fg=fg_color,
                font=("Segoe UI", 9, "bold"),
                anchor="w"
            ).pack(side=tk.LEFT)

            toast.update_idletasks()
            rx = self.root.winfo_rootx()
            ry = self.root.winfo_rooty()
            rw = self.root.winfo_width()
            tw = toast.winfo_width()

            pos_x = rx + rw - tw - 25
            pos_y = ry + 45
            toast.geometry(f"+{max(0, pos_x)}+{max(0, pos_y)}")

            self.root.after(duration_ms, lambda t=toast: self._dismiss_toast(t))
        except Exception as e:
            self.log_error("SHOW_TOAST", e, show_in_ui=False)

    def _dismiss_toast(self, toast):
        try:
            if toast and toast.winfo_exists():
                toast.destroy()
            if getattr(self, "_active_toast", None) == toast:
                self._active_toast = None
        except Exception:
            pass

    def apply_live_settings_and_rescan(self, profile_key: str = None, source_label: str = ""):
        """Áp dụng cài đặt vừa đổi (18/12/2026: không còn AI để quét lại): chép ô vào hồ sơ tab rồi vẽ lại biểu đồ."""
        try:
            pk = profile_key or self.active_profile_key
            if pk == self.active_profile_key:
                self._sync_self_to_active_ctx()
            self._last_drawn_chart_key = None
            if source_label:
                self._write_file_log(f"[CÀI ĐẶT] Đã áp dụng cài đặt [{pk}] ({source_label})")
        except Exception as e:
            self.log_error("APPLY_SETTINGS", e, show_in_ui=False)

    def manual_save_user_settings(self):
        """Người dùng nhấn nút Lưu cài đặt: Ghi ra file, áp dụng ngay vào luồng Live + gọi lại Backend AI mà không cần restart app."""
        # Có ô nhập sai / mâu thuẫn (tô đỏ): không lưu & áp dụng, yêu cầu nhập lại (chỉ giao diện)
        try:
            errs = self._validate_menu_settings()
        except Exception:
            errs = []
        if errs:
            if hasattr(self, "save_status_lbl"):
                self.save_status_lbl.config(text=f"⛔ Chưa lưu: {len(errs)} ô nhập sai (tô đỏ)", fg="#ef4444")
            self.log(f"[CÀI ĐẶT] ⛔ Chưa lưu: {len(errs)} thông số chưa hợp lệ -> " + " | ".join(errs[:5]))
            try:
                messagebox.showwarning(
                    "Thông số chưa hợp lệ",
                    "Chưa lưu cài đặt. Vui lòng nhập lại các ô tô đỏ:\n\n" + "\n".join(f"• {m}" for m in errs[:8])
                    + (f"\n• ... và {len(errs) - 8} lỗi khác" if len(errs) > 8 else ""),
                    parent=self.root,
                )
            except Exception:
                pass
            return
        saved_ok = self.save_user_settings(show_feedback=True)
        now_str = datetime.now().strftime("%H:%M:%S")
        if saved_ok:
            self.apply_live_settings_and_rescan(profile_key=self.active_profile_key, source_label="Nút Lưu Cài Đặt")
            self.show_toast(f"Đã lưu & Áp dụng ngay cài đặt [{self.active_profile_key}]!", is_error=False, duration_ms=2200)
        else:
            self.log(f"[CÀI ĐẶT] ⚠️ Không thể lưu cài đặt ({now_str}).")
            self.show_toast("Không thể lưu file cài đặt!", is_error=True, duration_ms=3000)

    # Thông số riêng từng máy: KHÔNG chép khi Xuất / Nhập file cấu hình (người dùng yêu cầu 19/11, tránh đè dữ liệu máy khác):
    # đường dẫn MT5 (Mục 1) và toàn bộ Mục 2 Telegram (mỗi máy giữ bot / nhóm Telegram riêng)
    MACHINE_LOCAL_KEYS = ("mt5_path", "telegram_enabled", "telegram_bot_token", "telegram_chat_id", "telegram_admin_ids")
    # Trạng thái riêng từng máy (tab đang mở, chiều cao bảng dưới, bot đang chạy tự động để bật lại sau cập nhật): cũng không chép
    MACHINE_LOCAL_STATE_KEYS = ("last_active_tab", "bottom_panel_height", "auto_running_profiles", "show_panels")
    # Cấu hình mặc định do người dùng đặt (nút "Lưu cấu hình mặc định"): file riêng, KHÔNG gồm khóa riêng máy và token
    USER_DEFAULTS_FILE_NAME = "user_defaults.json"
    USER_DEFAULTS_EXCLUDED = frozenset(MACHINE_LOCAL_KEYS)

    @classmethod
    def _strip_machine_local(cls, data: dict) -> dict:
        """Bản sao cấu hình đã bỏ thông số / trạng thái riêng từng máy (ở cấp ngoài và trong từng profiles)."""
        drop = set(cls.MACHINE_LOCAL_KEYS) | set(cls.MACHINE_LOCAL_STATE_KEYS)
        out = {k: v for k, v in data.items() if k not in drop}
        profs = data.get("profiles")
        if isinstance(profs, dict):
            out["profiles"] = {pk: ({k: v for k, v in p.items() if k not in cls.MACHINE_LOCAL_KEYS} if isinstance(p, dict) else p)
                               for pk, p in profs.items()}
        return out

    @classmethod
    def _merge_machine_local(cls, imported: dict, local: dict) -> dict:
        """Cấu hình nhập từ file, nhưng thông số / trạng thái riêng máy lấy theo máy này (local = cài đặt đang lưu của máy này).
        Máy này chưa có giá trị thì bỏ khóa (nạp sẽ dùng mặc định), không bao giờ lấy giá trị của máy khác."""
        out = cls._strip_machine_local(imported)
        local = local if isinstance(local, dict) else {}
        for k in cls.MACHINE_LOCAL_KEYS + cls.MACHINE_LOCAL_STATE_KEYS:
            if k in local:
                out[k] = local[k]
        lprofs = local.get("profiles") if isinstance(local.get("profiles"), dict) else {}
        oprofs = out.get("profiles") if isinstance(out.get("profiles"), dict) else {}
        for pk, p in oprofs.items():
            lp = lprofs.get(pk)
            if isinstance(p, dict) and isinstance(lp, dict):
                for k in cls.MACHINE_LOCAL_KEYS:
                    if k in lp:
                        p[k] = lp[k]
        return out

    # Xuất / Nhập cấu hình THEO TAB (người dùng yêu cầu 21/11/2026): file chỉ chứa thông số của 1 tab, nhập đúng tab mới áp dụng,
    # chỉ đổi tab đó. Dạng file {"profiles": {tab: {...}}} như trước nên tools/live_replay.py --config và nút nạp file Backtest vẫn đọc được.
    PROFILE_FILE_TAGS = {"XAUUSD": "XAU", "BTCUSD": "BTC"}
    PROFILE_TAB_NAMES = {"XAUUSD": "Vàng (XAUUSD)", "BTCUSD": "BTC (BTCUSD)"}
    # Không xuất; khi nhập giữ của máy này: thông số riêng máy
    PROFILE_IO_EXCLUDED = MACHINE_LOCAL_KEYS

    @classmethod
    def _settings_file_profile(cls, data, active_pk: str):
        """(tab, thông số) của file cấu hình. File 1 tab (bản mới) -> tab trong file; file cũ có cả 2 tab -> phần của tab đang mở;
        file rất cũ 1 hồ sơ phẳng -> đoán theo symbol. Không nhận ra -> ValueError."""
        if not isinstance(data, dict):
            raise ValueError("Định dạng file không hợp lệ (không phải đối tượng JSON).")
        profs = data.get("profiles")
        if isinstance(profs, dict):
            tabs = [pk for pk in cls.PROFILE_FILE_TAGS if isinstance(profs.get(pk), dict)]
            if len(tabs) == 1:
                return tabs[0], dict(profs[tabs[0]])
            if active_pk in tabs:
                return active_pk, dict(profs[active_pk])
            raise ValueError("File không có thông số của tab Vàng hay BTC.")
        sym = str(data.get("symbol", "")).upper()
        if "BTC" in sym:
            return "BTCUSD", dict(data)
        if "XAU" in sym or "GOLD" in sym:
            return "XAUUSD", dict(data)
        raise ValueError("Không nhận ra file cấu hình này thuộc tab Vàng hay BTC.")

    def export_settings_file(self):
        """Xuất cấu hình CHỈ của tab đang mở ra file XAU_settings_<giờ>.json / BTC_settings_<giờ>.json.
        Không gồm thông số riêng máy (đường dẫn MT5, Telegram)."""
        try:
            self.save_user_settings(show_feedback=False)
            pk = self.active_profile_key
            tab_name = self.PROFILE_TAB_NAMES.get(pk, pk)
            default_name = f"{self.PROFILE_FILE_TAGS.get(pk, pk)}_settings_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            file_path = filedialog.asksaveasfilename(
                parent=self.root,
                title=f"Xuất File Cấu Hình tab {tab_name}",
                defaultextension=".json",
                initialfile=default_name,
                filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")]
            )
            if not file_path:
                return
            prof = None
            if os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict) and isinstance(saved.get("profiles"), dict) and isinstance(saved["profiles"].get(pk), dict):
                    prof = saved["profiles"][pk]
            if prof is None:
                prof = dict(self.profile_settings.get(pk) or {})
            data = {
                "kind": "kronos_tab_settings",
                "profile": pk,
                "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "profiles": {pk: {k: v for k, v in prof.items() if k not in self.PROFILE_IO_EXCLUDED}},
            }
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            self.log(f"[CẤU HÌNH] Đã xuất cấu hình tab {tab_name} (chỉ tab này): {os.path.basename(file_path)}")
            self.show_toast(f"Đã xuất cấu hình tab {tab_name}: {os.path.basename(file_path)}", is_error=False, duration_ms=2500)
        except Exception as e:
            self.log_error("EXPORT_SETTINGS", e)
            self.show_toast(f"Lỗi xuất file: {e}", is_error=True, duration_ms=3000)

    def import_settings_file(self):
        """Nhập file cấu hình vào ĐÚNG tab đang mở. File của tab khác -> báo lỗi "Sai cấu hình", không thay đổi gì.
        Chỉ thay thông số tab đang mở; tab kia, thông số riêng máy (MT5, Telegram) giữ nguyên.
        File cũ có cả 2 tab: chỉ lấy phần của tab đang mở."""
        try:
            pk = self.active_profile_key
            tab_name = self.PROFILE_TAB_NAMES.get(pk, pk)
            file_path = filedialog.askopenfilename(
                parent=self.root,
                title=f"Chọn File Cấu Hình cho tab {tab_name}",
                filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")]
            )
            if not file_path:
                return

            with open(file_path, "r", encoding="utf-8") as f:
                imported_data = json.load(f)
            file_pk, settings = self._settings_file_profile(imported_data, pk)
            if file_pk != pk:
                f_name = self.PROFILE_TAB_NAMES.get(file_pk, file_pk)
                msg = (f"Sai cấu hình: file '{os.path.basename(file_path)}' là cấu hình tab {f_name}, nhưng bạn đang mở tab {tab_name}.\n"
                       f"Hãy chuyển sang tab {f_name} rồi nhập lại. Chưa có thông số nào bị thay đổi.")
                self.log(f"[CẤU HÌNH] {msg}")
                self.show_toast(f"Sai cấu hình: file của tab {f_name}, đang mở tab {tab_name}", is_error=True, duration_ms=4000)
                try:
                    messagebox.showerror("Sai cấu hình", msg, parent=self.root)
                except Exception:
                    pass
                return

            # Lưu trạng thái hiện tại rồi CHỈ thay phần của tab đang mở; tab kia và khóa riêng máy giữ nguyên
            self.save_user_settings(show_feedback=False)
            local_data = {}
            if os.path.exists(SETTINGS_FILE):
                try:
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        local_data = json.load(f)
                except Exception:
                    local_data = {}
            if not isinstance(local_data, dict):
                local_data = {}
            profs = local_data.get("profiles") if isinstance(local_data.get("profiles"), dict) else {}
            cur = profs.get(pk) if isinstance(profs.get(pk), dict) else dict(self.profile_settings.get(pk) or {})
            new_p = {k: v for k, v in settings.items() if k not in self.PROFILE_IO_EXCLUDED}
            for k in self.PROFILE_IO_EXCLUDED:
                if k in cur:
                    new_p[k] = cur[k]
            for tab in self.PROFILE_FILE_TAGS:
                if tab != pk and tab not in profs and isinstance(self.profile_settings.get(tab), dict):
                    profs[tab] = dict(self.profile_settings[tab])
            profs[pk] = new_p
            local_data["profiles"] = profs

            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(local_data, f, ensure_ascii=False, indent=2)

            self.load_user_settings()
            self.apply_live_settings_and_rescan(profile_key=pk, source_label="Nhập File Cấu Hình")
            now_str = datetime.now().strftime("%H:%M:%S")
            if hasattr(self, "save_status_lbl"):
                self.save_status_lbl.config(
                    text=f"✓ Đã nạp tab {self.PROFILE_FILE_TAGS.get(pk, pk)} từ file lúc {now_str}",
                    fg="#10b981"
                )
            self.log(f"[CẤU HÌNH] Đã nhập cấu hình tab {tab_name} từ: {os.path.basename(file_path)} (tab kia giữ nguyên)")
            self.show_toast(f"Đã nhập & áp dụng cấu hình tab {tab_name}!", is_error=False, duration_ms=2500)
        except Exception as e:
            self.log_error("IMPORT_SETTINGS", e)
            self.show_toast(f"Lỗi nhập file: {e}", is_error=True, duration_ms=3000)

    def save_user_settings(self, *args, show_feedback: bool = False) -> bool:
        """Lưu toàn bộ cài đặt của cả 2 Tab (XAUUSD & BTCUSD) và ghi nhớ Tab đang mở (last_active_tab)."""
        if self._loading_settings:
            return False
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            cur_data = {k: v.get() for k, v in self._get_settings_vars_map().items()}
            self.profile_settings[self.active_profile_key] = dict(cur_data)

            # Đường dẫn MT5 dùng chung cho cả 2 tab
            for pk in ("XAUUSD", "BTCUSD"):
                if pk in self.profile_settings:
                    self.profile_settings[pk]["mt5_path"] = str(self.mt5_path_var.get()).strip()

            payload = dict(self.profile_settings.get(self.active_profile_key, cur_data))
            payload["last_active_tab"] = self.active_profile_key
            payload["bottom_panel_height"] = int(getattr(self, "_saved_bottom_panel_h", self.BOTTOM_PANEL_DEFAULT_H))
            if hasattr(self, "show_panels_var"):
                payload["show_panels"] = bool(self.show_panels_var.get())
            payload["manual_mgr"] = self._manual_mgr_settings_dict()
            if hasattr(self, "manual_notify_var"):
                payload["manual_notify"] = str(self.manual_notify_var.get())
            payload["signal_copy"] = self._sigcopy_settings_dict()
            payload["profiles"] = {
                "XAUUSD": dict(self.profile_settings["XAUUSD"]),
                "BTCUSD": dict(self.profile_settings["BTCUSD"]),
            }
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)

            now_str = datetime.now().strftime("%H:%M:%S")
            if hasattr(self, "save_status_lbl"):
                self.save_status_lbl.config(
                    text=f"✓ Đã lưu ({self.active_profile_key}) lúc {now_str}",
                    fg="#10b981"
                )
            return True
        except Exception as e:
            now_str = datetime.now().strftime("%H:%M:%S")
            if hasattr(self, "save_status_lbl"):
                self.save_status_lbl.config(
                    text=f"⚠️ Lỗi lưu file: {e} ({now_str})",
                    fg="#ef4444"
                )
            return False

    def load_user_settings(self):
        if not os.path.exists(SETTINGS_FILE):
            self.active_profile_key = "XAUUSD"
            self._sync_active_ctx_to_self()
            return
        try:
            self._loading_settings = True
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._manual_mgr_apply_saved(data)
            self._sigcopy_apply_saved(data)

            if isinstance(data.get("profiles"), dict):
                for pk in ("XAUUSD", "BTCUSD"):
                    saved_p = data["profiles"].get(pk, {})
                    if isinstance(saved_p, dict):
                        merged = dict(DEFAULT_PROFILE_SETTINGS[pk])
                        for k, val in saved_p.items():
                            if k in merged:
                                merged[k] = val
                        self.profile_settings[pk] = merged

            # Trích xuất và đồng bộ Telegram Token, Chat ID & trạng thái cho cả 2 Tab nếu có lưu
            tg_token_saved = ""
            tg_chat_id_saved = ""
            tg_enabled_saved = False
            for pk in ("XAUUSD", "BTCUSD"):
                t_tok = str(self.profile_settings.get(pk, {}).get("telegram_bot_token", "")).strip()
                t_cid = str(self.profile_settings.get(pk, {}).get("telegram_chat_id", "")).strip()
                t_en = bool(self.profile_settings.get(pk, {}).get("telegram_enabled", False))
                if t_tok:
                    tg_token_saved = t_tok
                if t_cid:
                    tg_chat_id_saved = t_cid
                if t_en:
                    tg_enabled_saved = True
            if tg_token_saved or tg_chat_id_saved:
                for pk in ("XAUUSD", "BTCUSD"):
                    if pk in self.profile_settings:
                        if tg_token_saved:
                            self.profile_settings[pk]["telegram_bot_token"] = tg_token_saved
                        if tg_chat_id_saved:
                            self.profile_settings[pk]["telegram_chat_id"] = tg_chat_id_saved
                        self.profile_settings[pk]["telegram_enabled"] = tg_enabled_saved

            # Khôi phục chính xác Tab người dùng đang mở trước khi tắt App (XAUUSD hoặc BTCUSD)
            last_tab = data.get("last_active_tab", "XAUUSD") if isinstance(data, dict) else "XAUUSD"
            if last_tab not in ("XAUUSD", "BTCUSD"):
                last_tab = "XAUUSD"
            self.active_profile_key = last_tab
            self._sync_active_ctx_to_self()

            if hasattr(self, "chart_view_tf_by_profile"):
                for pk in ("XAUUSD", "BTCUSD"):
                    self.chart_view_tf_by_profile[pk] = str(self.profile_settings.get(pk, {}).get("tf", "M5")).strip()
            if hasattr(self, "tf_quick_btns"):
                self._highlight_active_tf_btn(self.chart_view_tf_by_profile.get(last_tab, "M5"))

            for k, b in getattr(self, "chart_sym_btns", {}).items():
                try:
                    b.config(bg=GOLD_ACCENT if k == last_tab else "#222c3c", fg="#000000" if k == last_tab else TEXT_MAIN)
                except Exception:
                    pass

            if isinstance(data, dict) and "show_panels" in data and hasattr(self, "show_panels_var"):
                try:
                    self.show_panels_var.set(bool(data["show_panels"]))
                    self._apply_panels_visibility()
                except Exception:
                    pass

            if isinstance(data, dict) and "bottom_panel_height" in data:
                try:
                    self._saved_bottom_panel_h = int(data["bottom_panel_height"])
                    if self._saved_bottom_panel_h == 240:
                        # 240 = mặc định cũ (lỗi lưu cũ luôn ghi lại 240) -> dùng mặc định mới
                        self._saved_bottom_panel_h = self.BOTTOM_PANEL_DEFAULT_H
                except Exception:
                    self._saved_bottom_panel_h = self.BOTTOM_PANEL_DEFAULT_H

            self.log(f"Đã khôi phục cài đặt (biểu đồ {last_tab}).")
        except Exception as e:
            self.log(f"⚠️ Lỗi đọc file cài đặt user_settings.json: {e}")
        finally:
            self._loading_settings = False
            self.save_user_settings()

    # Danh sách khóa cấu hình theo từng Mục của menu (nút Khôi phục mặc định + bảng thông số Backtest dùng chung)
    SETTINGS_SECTION_MAP = {
        1: ("Mục 1: Cài đặt cơ bản", ["symbol", "mt5_path", "chart_view_bars"]),
        2: ("Mục 2: Thông báo & Điều khiển Telegram", ["telegram_enabled", "telegram_bot_token", "telegram_chat_id", "telegram_admin_ids"]),
    }

    def _get_effective_defaults(self, pk: str) -> dict:
        """Mặc định đang dùng cho nút 'Khôi phục mặc định': mặc định gốc trong code, được ghi đè bởi cấu hình mặc định
        người dùng đã lưu (user_defaults.json, nút 'Lưu cấu hình mặc định'). Lỗi đọc file -> dùng mặc định gốc."""
        base = dict(DEFAULT_PROFILE_SETTINGS.get(pk, DEFAULT_PROFILE_SETTINGS["XAUUSD"]))
        try:
            with open(os.path.join(SETTINGS_DIR, self.USER_DEFAULTS_FILE_NAME), "r", encoding="utf-8") as f:
                data = json.load(f)
            ud = data.get(pk) if isinstance(data, dict) else None
            if isinstance(ud, dict):
                for k, v in ud.items():
                    if k in base and k not in self.USER_DEFAULTS_EXCLUDED:
                        base[k] = v
        except Exception:
            pass
        return base

    def save_current_as_defaults(self):
        """Nút 'Lưu cấu hình mặc định': lấy thông số ĐANG HIỂN THỊ của tab hiện tại làm mặc định mới
        (các nút 'Khôi phục mặc định' sẽ trả về cấu hình này thay vì giá trị cứng trong code). Không đổi bot đang chạy."""
        if getattr(self, "_params_locked", False):
            self.show_toast("Đang khóa: bấm ổ khóa để mở trước khi lưu mặc định", is_error=True, duration_ms=2500)
            return
        try:
            errs = self._validate_menu_settings()
        except Exception:
            errs = []
        if errs:
            self.show_toast(f"Chưa lưu mặc định: còn {len(errs)} ô nhập sai (tô đỏ)", is_error=True, duration_ms=3000)
            return
        pk = self.active_profile_key
        try:
            if not messagebox.askyesno(
                "Lưu cấu hình mặc định",
                f"Lấy thông số hiện tại của tab {pk} làm CẤU HÌNH MẶC ĐỊNH?\n\n"
                "Các nút 'Khôi phục mặc định' sẽ trả về cấu hình này (không gồm đường dẫn MT5 và Telegram).",
                parent=self.root,
            ):
                return
        except Exception:
            return
        smap = self._get_settings_vars_map()
        cur = {}
        for k in DEFAULT_PROFILE_SETTINGS.get(pk, DEFAULT_PROFILE_SETTINGS["XAUUSD"]):
            if k in smap and k not in self.USER_DEFAULTS_EXCLUDED:
                try:
                    cur[k] = smap[k].get()
                except Exception:
                    pass
        path = os.path.join(SETTINGS_DIR, self.USER_DEFAULTS_FILE_NAME)
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            data = {}
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    data = {}
            except Exception:
                data = {}
            data[pk] = cur
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            self.log(f"[CÀI ĐẶT] ⚠️ Không lưu được cấu hình mặc định: {e}")
            self.show_toast("Không thể lưu cấu hình mặc định!", is_error=True, duration_ms=3000)
            return
        self.log(f"[CÀI ĐẶT] Đã lưu thông số hiện tại làm cấu hình mặc định cho tab {pk} ({len(cur)} thông số).")
        self.show_toast(f"Đã lưu cấu hình mặc định [{pk}]", is_error=False, duration_ms=2200)

    def toggle_params_lock(self):
        """Ổ khóa ở tiêu đề menu: khóa -> thông số mờ, không sửa được; mở khóa -> sửa như bình thường (chỉ giao diện)."""
        self._params_locked = not getattr(self, "_params_locked", True)
        self._apply_params_lock()
        try:
            self.show_toast("Đã MỞ KHÓA: có thể chỉnh thông số" if not self._params_locked else "Đã KHÓA thông số",
                            is_error=False, duration_ms=1500)
        except Exception:
            pass

    def _apply_params_lock(self):
        """Khóa/mở khóa mọi ô thông số của menu (làm mờ khi khóa). Giá trị không đổi; đặt giá trị bằng code vẫn hoạt động."""
        locked = bool(getattr(self, "_params_locked", False))
        dim = "#5b6475"

        def _labels(w):
            out = []
            for c in w.winfo_children():
                if isinstance(c, tk.Label):
                    out.append(c)
                out.extend(_labels(c))
            return out

        seen = set()
        for _k, pair in list(self.__dict__.get("_param_rows", {}).items()):
            try:
                row, w = pair
                if id(w) in seen:
                    continue
                seen.add(id(w))
                if isinstance(w, ttk.Combobox):
                    w.config(state=("disabled" if locked else "readonly"))
                elif isinstance(w, tk.Entry):
                    w.config(state=(tk.DISABLED if locked else tk.NORMAL),
                             disabledbackground="#1a1f2b", disabledforeground="#8b95a8")
                else:
                    # Ô tích: chữ giữ màu thường để vẫn đọc được, chỉ không bấm được
                    w.config(state=(tk.DISABLED if locked else tk.NORMAL), disabledforeground=str(w.cget("fg")))
            except Exception:
                pass
        # Nút khôi phục mặc định + nút Lưu cấu hình mặc định: khóa theo ổ khóa
        try:
            btns = [getattr(self, n, None) for n in (
                "save_defaults_btn", "save_settings_btn", "export_settings_btn", "import_settings_btn", "mt5_connect_btn")]
            try:
                self.realtime_chk.config(state=(tk.DISABLED if locked else tk.NORMAL))
            except Exception:
                pass

            def _find_btns(w):
                for c in w.winfo_children():
                    if isinstance(c, tk.Button) and "Khôi phục" in str(c.cget("text")):
                        btns.append(c)
                    _find_btns(c)

            for sec in getattr(self, "accordion_sections", []):
                _find_btns(sec.content)
            for bt in btns:
                if bt is not None:
                    bt.config(state=(tk.DISABLED if locked else tk.NORMAL), disabledforeground="#8b95a8")
        except Exception:
            pass
        # Thông số con: mở khóa xong phải trả về đúng trạng thái theo cha (cha tắt -> con vẫn mờ)
        for fn in list(self.__dict__.get("_param_syncs", [])):
            try:
                fn()
            except Exception:
                pass
        try:
            # Chỉ hình ổ khóa, không chữ, không tô nền: quai đóng (khóa) / quai bật lên (đã mở)
            self._draw_params_lock_icon(locked)
        except Exception:
            pass

    def _draw_params_lock_icon(self, locked: bool):
        """Vẽ ổ khóa trắng 22x22 lên Canvas params_lock_btn; tag 'locked' hoặc 'unlocked' cho test."""
        c = self.params_lock_btn
        c.delete("all")
        tag = "locked" if locked else "unlocked"
        fg = "#ffffff"
        ox, oy = 1, 1
        c.create_rectangle(ox + 3, oy + 9, ox + 17, oy + 20, fill=fg, outline=fg, tags=tag)
        c.create_oval(ox + 8.6, oy + 12, ox + 11.4, oy + 14.8, fill=PANEL_BG, outline=PANEL_BG, tags=tag)
        c.create_rectangle(ox + 9.4, oy + 14, ox + 10.6, oy + 17.5, fill=PANEL_BG, outline=PANEL_BG, tags=tag)
        if locked:
            c.create_arc(ox + 6, oy + 2, ox + 14, oy + 14, start=0, extent=180, style="arc", outline=fg, width=2, tags=tag)
            c.create_line(ox + 6, oy + 8, ox + 6, oy + 9, fill=fg, width=2, tags=tag)
            c.create_line(ox + 14, oy + 8, ox + 14, oy + 9, fill=fg, width=2, tags=tag)
        else:
            c.create_arc(ox + 6, oy - 1, ox + 14, oy + 11, start=0, extent=180, style="arc", outline=fg, width=2, tags=tag)
            c.create_line(ox + 6, oy + 5, ox + 6, oy + 9, fill=fg, width=2, tags=tag)
            c.create_line(ox + 14, oy + 5, ox + 14, oy + 6, fill=fg, width=2, tags=tag)

    def reset_section_settings(self, section_num: int):
        """Khôi phục các thông số của một mục cụ thể về giá trị mặc định tối ưu theo Tab đang chọn."""
        if getattr(self, "_params_locked", False):
            self.show_toast("Đang khóa: bấm ổ khóa để mở trước khi khôi phục mặc định", is_error=True, duration_ms=2500)
            return
        section_map = self.SETTINGS_SECTION_MAP
        if section_num not in section_map:
            return

        sec_title, keys = section_map[section_num]
        pk = self.active_profile_key
        defaults = self._get_effective_defaults(pk)
        smap = self._get_settings_vars_map()
        cur_tg_token = str(getattr(self, "telegram_bot_token_var", tk.StringVar()).get()).strip()
        cur_tg_chat = str(getattr(self, "telegram_chat_id_var", tk.StringVar()).get()).strip()

        self._loading_settings = True
        try:
            for k in keys:
                if k == "telegram_bot_token" and cur_tg_token:
                    continue  # Không xóa Telegram bot token khi reset
                if k == "telegram_chat_id" and cur_tg_chat:
                    continue  # Không xóa Telegram chat ID khi reset
                if k == "telegram_admin_ids" and str(getattr(self, "telegram_admin_ids_var", tk.StringVar()).get()).strip():
                    continue  # Không xóa ID người điều khiển khi reset
                if k in smap and k in defaults:
                    smap[k].set(defaults[k])
                    if pk in self.profile_settings:
                        self.profile_settings[pk][k] = defaults[k]
        finally:
            self._loading_settings = False

        self.save_user_settings()
        self.apply_live_settings_and_rescan(profile_key=pk, source_label=f"Khôi phục {sec_title}")
        self.log(f"[CÀI ĐẶT] Đã khôi phục thông số mặc định tối ưu cho {sec_title} ({pk}).")

    def reset_all_settings(self):
        """Khôi phục toàn bộ thông số của Tab đang chọn về cấu hình mặc định tối ưu."""
        pk = self.active_profile_key
        if getattr(self, "_params_locked", False):
            self.show_toast("Đang khóa: bấm ổ khóa để mở trước khi khôi phục mặc định", is_error=True, duration_ms=2500)
            return
        if not messagebox.askyesno(
            "Xác nhận khôi phục",
            f"Bạn có chắc chắn muốn khôi phục TẤT CẢ thông số cài đặt của tab {pk} về giá trị mặc định tối ưu?"
        ):
            return

        defaults = self._get_effective_defaults(pk)
        smap = self._get_settings_vars_map()
        cur_tg_token = str(getattr(self, "telegram_bot_token_var", tk.StringVar()).get()).strip()
        cur_tg_chat = str(getattr(self, "telegram_chat_id_var", tk.StringVar()).get()).strip()

        self._loading_settings = True
        try:
            for k, val in defaults.items():
                if k == "telegram_bot_token" and cur_tg_token:
                    continue  # Không xóa Telegram bot token khi reset
                if k == "telegram_chat_id" and cur_tg_chat:
                    continue  # Không xóa Telegram chat ID khi reset
                if k == "telegram_admin_ids" and str(getattr(self, "telegram_admin_ids_var", tk.StringVar()).get()).strip():
                    continue  # Không xóa ID người điều khiển khi reset
                if k in smap:
                    smap[k].set(val)
                    if pk in self.profile_settings:
                        self.profile_settings[pk][k] = val
        finally:
            self._loading_settings = False

        self.save_user_settings()
        self.apply_live_settings_and_rescan(profile_key=pk, source_label="Khôi phục toàn bộ mặc định")
        self.log(f"[CÀI ĐẶT] Đã khôi phục TOÀN BỘ thông số mặc định tối ưu cho tab {pk}.")

    # =========================================================================
    # ── HỆ THỐNG THÔNG BÁO & ĐIỀU KHIỂN TELEGRAM TỪ XA QUA ĐIỆN THOẠI ────────
    # =========================================================================
    def _telegram_api_call(self, token: str, method: str, data: dict = None, timeout: int = 15) -> Optional[dict]:
        """Gọi Telegram Bot API trực tiếp qua urllib chuẩn, 0 phụ thuộc thư viện ngoài, tối ưu VPS."""
        clean_token = (token or "").strip()
        if not clean_token:
            return None
        # Chốt cứng tab COPY KÈO: không bao giờ gửi/sửa/xóa tin trong nhóm bắn kèo (chỉ cho các lệnh đọc get*)
        try:
            sg = str((self.__dict__.get("_sigcopy_snap") or {}).get("group_id", "")).strip()
            if sg and isinstance(data, dict) and str(data.get("chat_id", "")).strip() == sg and not str(method).startswith("get"):
                self._tg_diag("sigcopy_block", "Đã CHẶN 1 tin định gửi vào nhóm bắn kèo (bot không nói gì trong nhóm đó). "
                                               "Kiểm tra ô 'ID nhóm chat' Mục 2 không được trùng ID nhóm bắn kèo.", 300.0)
                return None
        except Exception:
            pass
        url = f"https://api.telegram.org/bot{clean_token}/{method}"
        headers = {
            "User-Agent": "Trading-AI-PRO-Bot",
            "Content-Type": "application/json",
        }
        # Tin Telegram chỉ chữ thuần (người dùng yêu cầu 19/11/2026): bỏ icon ở chữ tin + nút bấm, giữ chấm 🟢/🔴
        try:
            data = self._tg_strip_icons_payload(data) if data else data
        except Exception:
            pass
        req_body = json.dumps(data).encode("utf-8") if data else None
        ctx = None
        try:
            import ssl
            ctx = ssl._create_unverified_context()
        except Exception:
            pass
        self._tg_tls_set("", "")
        try:
            return json.loads(self._tg_http_post(url, req_body, headers, ctx, timeout).decode("utf-8"))
        except Exception as e:
            self._tg_note_error(method, e, clean_token)
            return None

    # Ô Telegram Mục 2 mà luồng nền cần (khóa _tg_cfg -> tên biến Tk)
    _TG_CFG_VARS = {"enabled": "telegram_enabled_var", "bot_token": "telegram_bot_token_var",
                    "chat_id": "telegram_chat_id_var", "admin_ids": "telegram_admin_ids_var"}

    def _tg_cfg(self, key: str):
        """Ô Telegram Mục 2: 'enabled' -> bool; 'bot_token' / 'chat_id' / 'admin_ids' -> chữ đã bỏ khoảng trắng 2 đầu.
        Luồng giao diện đọc thẳng ô; luồng nền đọc bản chụp _tg_cfg_snap (_tg_cfg_pump chụp mỗi giây) vì luồng nền đọc ô Tk
        phải chờ luồng giao diện rảnh -> nghe lệnh / gửi tin Telegram chậm (29/12/2026). Chưa có bản chụp thì đọc thẳng ô."""
        if threading.current_thread() is not threading.main_thread():
            snap = self.__dict__.get("_tg_cfg_snap")
            if isinstance(snap, dict) and key in snap:
                return snap[key]
        try:
            var = getattr(self, self._TG_CFG_VARS[key], None)
            val = var.get() if var is not None else ""
        except Exception:
            val = ""
        return bool(val) if key == "enabled" else str(val or "").strip()

    def _tg_cfg_pump(self):
        """Luồng giao diện: chụp ô Telegram Mục 2 mỗi giây cho luồng nền (_tg_cfg)."""
        if getattr(self, "_app_closing", False):
            return
        try:
            self._tg_cfg_snap = {k: self._tg_cfg(k) for k in self._TG_CFG_VARS}
        except Exception:
            pass
        try:
            self.root.after(1000, self._tg_cfg_pump)
        except Exception:
            pass

    def _tg_bg(self, fn, *args):
        """Chạy việc lâu (soạn báo cáo) ở luồng riêng để luồng nghe lệnh Telegram nghe tiếp ngay (29/12/2026)."""
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _tg_send_report(self, token: str, chat_id: str):
        """Soạn + gửi Báo cáo (nút Báo cáo, /stats). Chạy ở luồng riêng qua _tg_bg."""
        try:
            self._telegram_send_with_keyboard(token, chat_id, self._generate_telegram_stats_report())
        except Exception as e:
            self._tg_diag("report_exc", f"Lỗi soạn/gửi báo cáo: {type(e).__name__}: {str(e)[:120]}", 60.0)

    # Chỉ dùng lại kết nối Telegram vừa dùng trong khoảng này (giây)
    _TG_KEEPALIVE_S = 50.0

    def _tg_http_drop(self, tls):
        conn = getattr(tls, "conn", None)
        tls.conn = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _tg_http_post(self, url: str, body, headers: dict, ctx, timeout: float) -> bytes:
        """Gửi 1 yêu cầu tới Telegram, GIỮ kết nối để lần sau dùng lại (khỏi kết nối + bắt tay TLS mỗi lần; 29/12/2026).
        Mỗi luồng 1 kết nối riêng. Lỗi đổi về đúng kiểu như urllib để _tg_note_error phân loại như cũ:
        URLError = lỗi trước khi gửi xong (chưa gửi đi); lỗi lúc chờ trả lời giữ nguyên (TimeoutError = đã gửi, Telegram chậm);
        HTTPError = Telegram trả mã lỗi."""
        import http.client
        import io
        import select
        from urllib.parse import urlsplit
        u = urlsplit(url)
        path = u.path + (("?" + u.query) if u.query else "")
        tls = self.__dict__.setdefault("_tg_http_tls", threading.local())
        for attempt in (0, 1):
            conn = getattr(tls, "conn", None)
            reused = False
            if (conn is not None and conn.sock is not None and getattr(tls, "host", "") == u.netloc
                    and time.monotonic() - float(getattr(tls, "used", 0.0)) < self._TG_KEEPALIVE_S):
                try:
                    # Đọc được ngay (thường là EOF) = Telegram đã đóng kết nối -> không dùng lại
                    reused = not select.select([conn.sock], [], [], 0)[0]
                except Exception:
                    reused = False
            if not reused:
                self._tg_http_drop(tls)
                conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=ctx)
                tls.conn, tls.host = conn, u.netloc
            conn.timeout = timeout
            try:
                if conn.sock is not None:
                    conn.sock.settimeout(timeout)
                conn.request("POST" if body is not None else "GET", path, body=body, headers=headers)
            except Exception as e:
                self._tg_http_drop(tls)
                if reused and attempt == 0:
                    continue  # kết nối cũ hỏng khi gửi: thử lại 1 lần bằng kết nối mới
                raise urllib.error.URLError(e)
            try:
                resp = conn.getresponse()
                data = resp.read()
            except Exception:
                self._tg_http_drop(tls)
                raise
            if resp.will_close:
                self._tg_http_drop(tls)
            else:
                tls.used = time.monotonic()
            if not (200 <= int(resp.status) < 300):
                raise urllib.error.HTTPError(url, int(resp.status), str(resp.reason), resp.headers, io.BytesIO(data))
            return data
        raise urllib.error.URLError("không kết nối được máy chủ Telegram")

    # Icon/emoji bị bỏ khỏi tin Telegram; giữ lại 🟢 (U+1F7E2) và 🔴 (U+1F534). Không đụng →, ≤, ≥, •, ·, ─.
    _TG_ICON_RE = re.compile(
        "(?:(?![\U0001F7E2\U0001F534])[\U0001F000-\U0001FAFF☀-➿⬀-⯿⌚⌛⌨⏏"
        "⏩-⏺▪▫▶◀◻-◾ℹ〰〽㊗㊙️‍⃣])+ ?"
    )

    @classmethod
    def _tg_plain_text(cls, text):
        """Bỏ icon khỏi chữ gửi Telegram (giữ 🟢/🔴). Nếu bỏ xong rỗng thì trả nguyên văn."""
        if not isinstance(text, str) or not text:
            return text
        out = cls._TG_ICON_RE.sub("", text)
        out = "\n".join(ln.rstrip() for ln in out.split("\n")).strip()
        return out or text

    def _tg_strip_icons_payload(self, data: dict) -> dict:
        """Bản sao payload Telegram với 'text'/'caption' và chữ trên nút inline đã bỏ icon."""
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for k in ("text", "caption"):
            if isinstance(out.get(k), str):
                out[k] = self._tg_plain_text(out[k])
        rm = out.get("reply_markup")
        if isinstance(rm, dict) and isinstance(rm.get("inline_keyboard"), list):
            rm = dict(rm)
            rm["inline_keyboard"] = [
                [dict(b, text=self._tg_plain_text(b.get("text"))) if isinstance(b, dict) else b for b in row]
                if isinstance(row, list) else row
                for row in rm["inline_keyboard"]
            ]
            out["reply_markup"] = rm
        return out

    def _tg_admin_id_list(self) -> list:
        """ID tài khoản Telegram cá nhân được BẬT/TẮT bot (ô 'ID người điều khiển', cách nhau dấu phẩy/khoảng trắng), giữ thứ tự."""
        raw = self._tg_cfg("admin_ids")
        out = []
        for x in re.split(r"[\s,;]+", raw.strip()):
            if re.fullmatch(r"-?\d+", x or "") and x not in out:
                out.append(x)
        return out

    def _tg_admin_ids(self) -> set:
        return set(self._tg_admin_id_list())

    def _tg_target_chat_id(self) -> str:
        """Nơi bot gửi tin: 'ID nhóm chat' nếu có; để trống thì gửi riêng cho ID người điều khiển ĐẦU TIÊN; không có cả hai -> ''."""
        cid = self._tg_cfg("chat_id")
        if cid:
            return cid
        admins = self._tg_admin_id_list()
        return admins[0] if admins else ""

    def _tg_sender_allowed(self, chat_id: str, from_id: str, msg_chat: str) -> bool:
        """Nhận tin/nút: từ đúng chat đã cài (riêng hoặc nhóm), hoặc chat riêng của người điều khiển."""
        if msg_chat and msg_chat == chat_id:
            return True
        admin_ok = bool(from_id) and from_id in self._tg_admin_ids()
        if admin_ok and msg_chat == from_id:
            return True
        # Ô 'ID nhóm chat' TRỐNG (người dùng yêu cầu 01/12/2026: bot nằm trong nhóm người khác, không được nói trong nhóm):
        # người điều khiển gõ lệnh trong nhóm vẫn nhận, bot trả lời vào chat riêng (chat_id = ID người điều khiển)
        if admin_ok and str(msg_chat).startswith("-"):
            grp = self._tg_cfg("chat_id")
            return not grp
        return False

    def _tg_can_control(self, chat_id: str, from_id: str) -> bool:
        """Quyền BẬT/TẮT bot (người dùng yêu cầu 19/11/2026: chỉ chủ bot):
        - Có điền 'ID người điều khiển': chỉ các ID đó.
        - Chưa điền: Chat ID là chat riêng (số dương) thì như cũ (chính chủ chat đó); Chat ID là nhóm (số âm) thì KHÔNG ai."""
        admins = self._tg_admin_ids()
        if admins:
            return bool(from_id) and from_id in admins
        return not str(chat_id).startswith("-") and (not from_id or from_id == chat_id)

    def _tg_deny_control_text(self, chat_id: str) -> str:
        if self._tg_admin_ids():
            return "Chỉ chủ bot được ra lệnh cho bot."
        return "Chưa điền 'ID người điều khiển' (Mục 2) nên trong nhóm không ai được ra lệnh cho bot."

    def _tg_note_error(self, method: str, e: Exception, token: str = ""):
        """Ghi lý do lỗi khi gọi Telegram (chỉ chẩn đoán). Mỗi (lệnh API, lý do) tối đa 1 dòng/120s.
        Không bao giờ ghi token; lý do cuối cùng lưu ở self._tg_last_error để thông báo lỗi kèm theo."""
        try:
            kind = "other"
            if isinstance(e, urllib.error.HTTPError):
                kind = "http"
                desc = ""
                try:
                    desc = str(json.loads(e.read().decode("utf-8", "replace")).get("description") or "")
                except Exception:
                    pass
                hint = {401: "sai token", 403: "bot bị chặn hoặc bị xóa khỏi nhóm", 400: "sai Chat ID hoặc nội dung",
                        409: "máy khác đang nghe cùng token", 429: "gửi quá nhiều, Telegram bắt chờ"}.get(int(e.code), "")
                reason = f"HTTP {e.code}" + (f" ({hint})" if hint else "") + (f": {desc}" if desc else "")
            elif isinstance(e, urllib.error.URLError):
                # urllib bọc trong URLError mọi lỗi xảy ra TRƯỚC khi gửi xong yêu cầu (dò địa chỉ, kết nối, bắt tay TLS,
                # gửi dữ liệu) -> Telegram CHƯA nhận được tin, gửi lại không bị trùng
                kind = "not_sent"
                r = getattr(e, "reason", e)
                if isinstance(r, TimeoutError) or "timed out" in str(r).lower():
                    reason = "chưa gửi đi được: hết thời gian chờ kết nối tới Telegram (mạng chậm hoặc bị chặn)"
                else:
                    reason = f"không kết nối được máy chủ Telegram ({str(r)[:120]}), tin chưa gửi đi"
            elif isinstance(e, TimeoutError) or "timed out" in str(e).lower():
                # Đã gửi xong yêu cầu, hết giờ khi CHỜ TRẢ LỜI: Telegram có thể đã nhận và xử lý chậm (tin tới muộn)
                kind = "sent_slow"
                reason = "hết thời gian chờ Telegram trả lời (máy chủ Telegram chậm)"
                if str(method) in ("sendMessage", "sendPhoto"):
                    reason += ": tin đã gửi đi, có thể vẫn tới muộn, đừng bấm gửi lại"
            else:
                reason = f"{type(e).__name__}: {str(e)[:120]}"
            tok = (token or "").strip()
            if tok:
                reason = reason.replace(tok, "***")
            self._tg_tls_set(kind, reason)
            self._tg_last_error = reason
            now = time.monotonic()
            last = self.__dict__.setdefault("_tg_err_log_ts", {})
            key = (str(method), reason)
            if now - float(last.get(key, -1e9)) >= 120.0:
                last[key] = now
                self.log(f"⚠️ [Telegram] Lỗi gọi {method}: {reason}")
        except Exception:
            pass

    def _tg_tls_set(self, kind: str, reason: str):
        """Lưu loại lỗi Telegram gần nhất RIÊNG cho luồng đang gọi (luồng nghe lệnh và luồng gửi tin không đè nhau).
        kind: "" (thành công) / not_sent (chưa gửi đi, gửi lại an toàn) / sent_slow (đã gửi, chờ trả lời quá giờ) / http / other."""
        try:
            tls = self.__dict__.setdefault("_tg_tls", threading.local())
            tls.kind, tls.reason = kind, reason
        except Exception:
            pass

    def _tg_tls_get(self, name: str = "kind") -> str:
        try:
            return str(getattr(self.__dict__.setdefault("_tg_tls", threading.local()), name, "") or "")
        except Exception:
            return ""

    def _get_telegram_inline_keyboard(self) -> dict:
        """
        Tạo bàn phím nút bấm trực tiếp gắn dưới tin nhắn (Inline Keyboard).
        Người dùng chạm vào nút là tác động trực tiếp lên công tắc phần mềm mà KHÔNG gửi tin nhắn rác vào hộp chat.
        18/12/2026: bỏ bot tự động -> chỉ còn nút Báo cáo (+ hàng nút copy kèo khi bật).
        """
        rows = [[{"text": "Báo cáo", "callback_data": "tg_stats"}]]
        # Copy kèo đang BẬT: thêm hàng nút quản lý lệnh copy (người dùng yêu cầu 01/12/2026)
        if (self.__dict__.get("_sigcopy_snap") or {}).get("enabled"):
            rows.append([{"text": t, "callback_data": d} for t, d in self.SIGCOPY_BUTTONS[:3]])
            rows.append([{"text": t, "callback_data": d} for t, d in self.SIGCOPY_BUTTONS[3:]])
        return {"inline_keyboard": rows}

    def _telegram_send_with_keyboard(self, token: str, chat_id: str, text: str, reply_markup: dict = None, timeout: int = 15):
        """Gửi tin kèm nút bấm rồi gỡ nút ở tin có nút trước đó: nút chỉ nằm dưới tin MỚI NHẤT (khung chat gọn).
        Trả về kết quả sendMessage như _telegram_api_call."""
        res = self._telegram_api_call(token, "sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "reply_markup": reply_markup or self._get_telegram_inline_keyboard(),
        }, timeout=timeout)
        return self._tg_track_kb_message(token, chat_id, res)

    def _tg_track_kb_message(self, token: str, chat_id: str, res):
        """Ghi nhận tin vừa gửi có nút; gỡ nút ở tin có nút trước đó (nút chỉ nằm dưới tin mới nhất). Trả lại res."""
        try:
            new_id = int(res["result"]["message_id"]) if isinstance(res, dict) and res.get("ok") else None
        except Exception:
            new_id = None
        lock = getattr(self, "_tg_kb_lock", None)
        if new_id is None or lock is None:
            return res
        with lock:
            old_id = getattr(self, "_tg_last_kb_msg_id", None)
            old_chat = chat_id
            if old_id is None and not self.__dict__.get("_tg_kb_state_loaded"):
                # Lần gửi đầu sau khi mở app: lấy tin có nút của lần chạy trước (nếu có) để gỡ nút
                self._tg_kb_state_loaded = True
                st = self._tg_kb_state_load()
                if st:
                    old_chat, old_id = st
            self._tg_last_kb_msg_id = new_id
            self._tg_kb_state_save(chat_id, new_id)
            stale = list(self.__dict__.get("_tg_kb_stale") or [])
            self._tg_kb_stale = []
        targets = ([(old_chat, old_id)] if old_id and old_id != new_id else []) + [x for x in stale if x[1] != new_id]
        for t_chat, t_id in targets:
            try:
                r = self._telegram_api_call(token, "editMessageReplyMarkup", {
                    "chat_id": t_chat, "message_id": t_id, "reply_markup": {"inline_keyboard": []},
                }, timeout=10)
                if not (isinstance(r, dict) and r.get("ok")) and self._tg_tls_get("kind") in ("not_sent", "sent_slow"):
                    with lock:  # lỗi kết nối: thử gỡ lại ở lần gửi tin có nút sau (giữ tối đa 5 tin)
                        self._tg_kb_stale = (list(self.__dict__.get("_tg_kb_stale") or []) + [(t_chat, t_id)])[-5:]
            except Exception:
                pass
        return res

    def _tg_mark_kb_stale(self, chat_id, msg_id):
        """Đưa 1 tin còn nút vào danh sách chờ gỡ nút (gỡ ở lần gửi tin có nút kế tiếp). Bỏ qua nếu đó là tin đang giữ nút."""
        try:
            mid = int(msg_id)
            lock = getattr(self, "_tg_kb_lock", None)
            if lock is None:
                return
            with lock:
                if mid == getattr(self, "_tg_last_kb_msg_id", None):
                    return
                st = list(self.__dict__.get("_tg_kb_stale") or [])
                if (str(chat_id), mid) not in st:
                    st.append((str(chat_id), mid))
                self._tg_kb_stale = st[-5:]
        except Exception:
            pass

    def _tg_kb_state_load(self):
        """(chat_id, mã tin) đang có nút của lần chạy trước, hoặc None. Không có đường dẫn (test/app chưa khởi tạo) -> None."""
        p = self.__dict__.get("_tg_kb_state_file")
        if not p:
            return None
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            return str(d["chat_id"]), int(d["kb_msg_id"])
        except Exception:
            return None

    def _tg_kb_state_save(self, chat_id, msg_id):
        p = self.__dict__.get("_tg_kb_state_file")
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"chat_id": str(chat_id), "kb_msg_id": int(msg_id)}, f)
        except Exception:
            pass

    def _telegram_dispatcher_loop(self):
        """Luồng ngầm gửi tin nhắn từ hàng đợi ra Telegram hoàn toàn bất đồng bộ (0 giật lag UI / 0 nghẽn MT5)."""
        while not getattr(self, "_app_closing", False):
            try:
                item = self._telegram_queue.get(timeout=2.0)
            except queue.Empty:
                continue

            if item is None or getattr(self, "_app_closing", False):
                break

            msg_text, reply_markup = item
            # Tin CHƯA tới Telegram (lỗi kết nối) -> tự gửi lại sau 5s, 15s, 30s, 60s..., tối đa 10 phút.
            # Đã gửi nhưng Telegram trả lời chậm -> KHÔNG gửi lại (tin sẽ tới muộn, gửi lại bị trùng).
            t0 = time.monotonic()
            n = 0
            while not getattr(self, "_app_closing", False):
                token = self._tg_cfg("bot_token")
                chat_id = self._tg_target_chat_id()  # ID nhóm chat, trống -> gửi riêng ID người điều khiển
                if not (token and chat_id):
                    break
                try:
                    res = self._telegram_send_with_keyboard(token, chat_id, msg_text, reply_markup=reply_markup, timeout=12)
                except Exception:
                    break  # không để luồng gửi tin chết vì 1 tin lỗi
                if (isinstance(res, dict) and res.get("ok")) or self._tg_tls_get("kind") != "not_sent":
                    break
                wait = (5, 15, 30, 60)[min(n, 3)]
                if time.monotonic() - t0 + wait > 600:
                    self._tg_diag("resend_drop", "Bỏ 1 tin thông báo: 10 phút vẫn chưa kết nối được tới Telegram.", 60.0)
                    break
                n += 1
                self._tg_diag("resend", f"Tin thông báo chưa gửi đi được (lỗi kết nối) -> tự gửi lại sau {wait}s (lần {n}).", 60.0)
                end = time.monotonic() + wait
                while time.monotonic() < end and not getattr(self, "_app_closing", False):
                    time.sleep(0.5)

    def _tg_diag(self, key: str, msg: str, every: float = 120.0):
        """Log chẩn đoán Telegram, mỗi loại (key) tối đa 1 dòng / `every` giây; không bao giờ ném lỗi, không in token."""
        try:
            now = time.time()
            last = getattr(self, "_tg_diag_last", None)
            if last is None:
                last = self._tg_diag_last = {}
            if now - last.get(key, 0.0) < every:
                return
            last[key] = now
            self.log(f"[Telegram] {msg}")
        except Exception:
            pass

    def _tg_start_polling(self):
        """Tạo luồng nghe Telegram MỚI (thế hệ mới); luồng cũ nếu còn kẹt sẽ tự thoát khi hết kẹt."""
        self._tg_poll_gen = int(getattr(self, "_tg_poll_gen", 0)) + 1
        self._tg_poll_beat = time.time()
        threading.Thread(target=self._telegram_polling_worker, args=(self._tg_poll_gen,), daemon=True).start()

    def _tg_poll_watchdog_loop(self):
        """Canh luồng nghe Telegram: nếu quá 120s không có nhịp (luồng kẹt/chết) thì tự tạo luồng mới, khỏi phải khởi động lại app."""
        while not getattr(self, "_app_closing", False):
            time.sleep(20)
            try:
                idle = time.time() - float(getattr(self, "_tg_poll_beat", time.time()))
                if idle > 120.0:
                    self._tg_diag("watchdog", f"Luồng nghe lệnh không phản hồi {idle:.0f}s -> tự khởi động lại luồng nghe (không cần restart app).", 60.0)
                    self._tg_start_polling()
            except Exception:
                pass

    def _telegram_polling_worker(self, gen=None):
        """Luồng ngầm lắng nghe lệnh điều khiển từ xa từ điện thoại người dùng qua Telegram (Long-Polling)."""
        if gen is None:
            gen = getattr(self, "_tg_poll_gen", 0)
        offset = getattr(self, "_tg_poll_offset", None)  # giữ vị trí đọc khi luồng được tạo lại (không mất/lặp tin)
        cleaned_webhook_token = getattr(self, "_tg_poll_token", None)
        while not getattr(self, "_app_closing", False) and gen == getattr(self, "_tg_poll_gen", gen):
            try:
                self._tg_poll_beat = time.time()
                if not self._tg_cfg("enabled"):
                    time.sleep(3)
                    continue

                token = self._tg_cfg("bot_token")
                chat_id = self._tg_target_chat_id()  # ID nhóm chat, trống -> gửi riêng ID người điều khiển
                if not token or not chat_id:
                    time.sleep(3)
                    continue

                # Khi khởi động hoặc đổi token: Luôn xóa bỏ triệt để webhook cũ/bên thứ 3
                # để giải phóng xung đột getUpdates và chặn đứng các bot lạ tự ý phản hồi
                if cleaned_webhook_token != token:
                    del_res = self._telegram_api_call(token, "deleteWebhook", {"drop_pending_updates": True}, timeout=15)
                    if del_res and del_res.get("ok"):
                        self.log("[Telegram] Đã gỡ bỏ webhook cũ và kích hoạt chế độ lắng nghe độc quyền cho Trading AI PRO.")
                    cleaned_webhook_token = token
                    self._tg_poll_token = token
                    offset = None
                    self._tg_poll_offset = None
                    # Tên bot: chỉ làm theo lệnh /lệnh@tên_bot gửi ĐÚNG bot này (nhóm có nhiều bot)
                    try:
                        me = self._telegram_api_call(token, "getMe", None, timeout=15)
                        self._tg_bot_username = str(((me or {}).get("result") or {}).get("username") or "").strip().lower()
                    except Exception:
                        self._tg_bot_username = ""

                payload = {"timeout": 15}
                if offset is not None:
                    payload["offset"] = offset

                res = self._telegram_api_call(token, "getUpdates", payload, timeout=25)
                if not res or not res.get("ok"):
                    self._tg_diag("poll_fail", "Nghe lệnh thất bại (lỗi mạng, token sai hoặc máy khác đang nghe cùng token -> 409). Thử lại sau 3s.", 300.0)
                    time.sleep(3)
                    continue

                updates = res.get("result", [])
                for upd in updates:
                    if gen != getattr(self, "_tg_poll_gen", gen):
                        break  # đã có luồng nghe mới thay thế -> luồng cũ dừng, tránh xử lý trùng
                    offset = max(offset or 0, upd.get("update_id", 0) + 1)
                    self._tg_poll_offset = offset
                    self._tg_poll_beat = time.time()

                    # 1. Bắt tương tác từ nút bấm trực tiếp (Inline Keyboard Callback Query)
                    cq = upd.get("callback_query")
                    if cq and isinstance(cq, dict):
                        # Nút dưới tin trong nhóm: chat của tin = nhóm, người bấm = tài khoản cá nhân -> xét quyền theo người bấm
                        cq_from = str((cq.get("from") or {}).get("id", ""))
                        cq_chat = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
                        if self._tg_sender_allowed(chat_id, cq_from, cq_chat or cq_from):
                            self._handle_telegram_callback(cq, chat_id, token)
                        continue

                    # 2. Bắt tin nhắn văn bản (Lệnh gõ tay /start, /stats, /menu...)
                    msg = upd.get("message") or upd.get("channel_post")
                    if not msg or not isinstance(msg, dict):
                        continue

                    sender = str(msg.get("chat", {}).get("id", ""))
                    from_id = str((msg.get("from") or {}).get("id", ""))
                    # Tab COPY KÈO: tin trong nhóm bắn kèo -> chỉ đọc, KHÔNG BAO GIỜ trả lời vào nhóm đó
                    if self._sigcopy_route(msg, sender, from_id, chat_id, token):
                        continue
                    # Lá chắn an ninh: Chỉ chấp nhận tin từ đúng Chat ID đã đăng ký, hoặc chat riêng của người điều khiển
                    if not self._tg_sender_allowed(chat_id, from_id, sender):
                        self._tg_diag("drop_sender", f"Bỏ qua tin từ chat ...{sender[-4:]} (người gửi ...{from_id[-4:]}): không khớp ID nhóm đã cài và không phải chat riêng của người điều khiển. Nhóm có thể đã đổi ID (nâng cấp siêu nhóm)?", 300.0)
                        continue

                    # Tab COPY KÈO: người điều khiển chép/chuyển tiếp tin kèo vào chat riêng với bot -> vào lệnh như tin nhóm
                    if self._sigcopy_private(msg, sender, from_id, chat_id, token):
                        continue
                    text = str(msg.get("text", "")).strip()
                    if text:
                        self._tg_diag("recv", f"Nhận tin {'trong nhóm' if sender.startswith('-') else 'chat riêng'}: '{text[:30]}'", 2.0)
                        self._handle_telegram_command(text, chat_id, token, from_id=from_id, in_group=sender.startswith("-"))

            except Exception as e_tg:
                self._tg_diag("poll_exc", f"Lỗi khi xử lý tin/lệnh (tin đó có thể mất): {type(e_tg).__name__}: {str(e_tg)[:120]}", 60.0)
                time.sleep(3)

    def _handle_telegram_callback(self, cq: dict, chat_id: str, token: str):
        """Xử lý sự kiện khi người dùng bấm trực tiếp vào nút Inline Keyboard trên điện thoại."""
        cq_id = str(cq.get("id", ""))
        data = str(cq.get("data", "")).strip()
        msg_obj = cq.get("message") or {}
        msg_id = msg_obj.get("message_id")
        cq_from = str((cq.get("from") or {}).get("id", ""))
        if data in dict((d, t) for t, d in self.SIGCOPY_BUTTONS) or data in self._SIGCOPY_CONFIRM:
            # Admin nhóm Telegram của bạn cũng bấm được 3 nút này (người dùng chọn 01/12/2026); việc khác vẫn chỉ ID Mục 2
            snap = self.__dict__.get("_sigcopy_snap") or {}
            # Ô 'Cho MỌI thành viên nhóm bấm' (người dùng yêu cầu 01/12/2026): ai trong nhóm Mục 2 bấm cũng được
            cq_chat = str((msg_obj.get("chat") or {}).get("id", ""))
            in_grp = str(chat_id).startswith("-")
            grp_member = bool(snap.get("all_buttons")) and in_grp and cq_chat == str(chat_id)
            is_ctrl = self._tg_can_control(chat_id, cq_from)
            is_admin = (not is_ctrl and in_grp and bool(cq_from) and (bool(snap.get("admin_buttons")) or grp_member)
                        and cq_from in self._tg_group_admin_ids(token, str(chat_id)))
            grp_admin = is_admin and bool(snap.get("admin_buttons"))
            if not (grp_member or is_ctrl or grp_admin):
                self._telegram_api_call(token, "answerCallbackQuery", {
                    "callback_query_id": cq_id, "text": "Chỉ chủ bot hoặc admin nhóm được quản lý lệnh copy kèo.", "show_alert": True})
                return
            if msg_id:
                self._tg_mark_kb_stale(chat_id, msg_id)
            # Tin báo kết quả ghi rõ AI bấm (người dùng yêu cầu 02/12/2026)
            fr = cq.get("from") or {}
            name = (" ".join(str(fr.get(k, "") or "") for k in ("first_name", "last_name")).strip()
                    or (("@" + str(fr["username"])) if fr.get("username") else f"ID ...{cq_from[-4:]}"))
            # Chủ bot bấm: không ghi tên; người khác bấm: ghi "Tên (Admin)" (người dùng yêu cầu 02/12/2026)
            self._sigcopy_button(data, cq_id, chat_id, token, who="" if is_ctrl else f"{name} (Admin)")
            return

        # Bấm nút xem ở một tin cũ còn nút (vd tin gửi từ bản trước, bot chưa ghi nhớ): gỡ nút tin đó khi gửi tin trả lời có nút mới
        if data in ("tg_stats", "tg_ai") and msg_id:
            self._tg_mark_kb_stale(chat_id, msg_id)

        if data == "tg_stats":
            self._telegram_api_call(token, "answerCallbackQuery", {
                "callback_query_id": cq_id,
                "text": "📊 Đang cập nhật báo cáo...",
                "show_alert": False
            })
            self._tg_bg(self._tg_send_report, token, chat_id)

        elif data in ("tg_ai", "tg_toggle_xau", "tg_toggle_btc", "tg_stop_all", "tg_start_all"):
            # Nút của bot tự động trên tin cũ (đã bỏ 18/12/2026)
            self._telegram_api_call(token, "answerCallbackQuery", {
                "callback_query_id": cq_id,
                "text": "Bot tự động đã bỏ: app chỉ còn quản lý lệnh tay và copy kèo.",
                "show_alert": False
            })

    def _handle_telegram_command(self, text: str, chat_id: str, token: str, from_id: str = None, in_group: bool = False):
        """Xử lý lệnh từ điện thoại gửi về qua tin nhắn văn bản.
        from_id: ID người gửi (None = gọi cũ, coi như chủ chat riêng). in_group: tin trong nhóm."""
        norm_txt = text.lower().strip()
        # A31: chỉ khớp NGUYÊN tin nhắn; bỏ hậu tố @tên_bot của dạng /lệnh@bot (Telegram trong nhóm/chat)
        if norm_txt.startswith("/"):
            norm_txt, _, target_bot = norm_txt.partition("@")
            norm_txt = norm_txt.strip()
            own_bot = str(getattr(self, "_tg_bot_username", "") or "").lower()
            if target_bot.strip() and own_bot and target_bot.strip() != own_bot:
                return  # lệnh gửi cho bot KHÁC trong nhóm
        now_str = datetime.now(tz=VN_TZ).strftime("%H:%M:%S")
        from_id = chat_id if from_id is None else str(from_id)
        control_cmds = self.SIGCOPY_CMD_ON + self.SIGCOPY_CMD_OFF + self.SIGCOPY_CMD_CANCEL
        is_protect = bool(re.match(r"^(/giu|giữ|/bo_giu|bỏ giữ|/quanly|/quan_ly)(\s|$)", norm_txt))
        # Gửi riêng số lệnh: '881302323', '#881302323' hoặc '/881302323' = giữ lệnh đó (người dùng yêu cầu 02/12/2026)
        is_bare_id = bool(re.match(r"^[#/]?\d{5,}$", norm_txt))
        if is_bare_id and not self._tg_can_control(chat_id, from_id):
            return  # người khác gõ số (vd trong nhóm): im lặng, không báo lỗi
        is_protect = is_protect or is_bare_id
        # 'set sl10 / set be3 / set tp5': cài quản lý lệnh tay Vàng (người dùng yêu cầu 04/12/2026)
        is_mm_set = bool(re.match(r"^/?set(\s|$|sl|be|tp)", norm_txt))
        # 'cb xau 4000' / 'cb xau off' / 'cb': cảnh báo giá (người dùng yêu cầu 06/12/2026)
        is_pa = bool(re.match(r"^/?cb(\s|$)", norm_txt))
        # '<ID> chot 50 <mức giá>' / '<ID> huy chot 50' / 'chot 50': hẹn chốt 50% theo giá cho mọi lệnh (15/12/2026)
        is_p50 = bool(
            re.match(r"^[#/]?\d{5,}\s+(?:chot|chốt)\s*50%?(?:\s|$)", norm_txt)
            or re.match(r"^[#/]?\d{5,}\s+(?:huy|hủy)\s+(?:chot|chốt)\s*50%?(?:\s|$)", norm_txt)
            or re.match(r"^/?(?:chot|chốt)\s*50%?$", norm_txt)
        )
        if (norm_txt in control_cmds or is_protect or is_mm_set or is_pa or is_p50) \
                and not self._tg_can_control(chat_id, from_id):
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text": self._tg_deny_control_text(chat_id)})
            return

        if norm_txt in ("/start", "/help", "/menu"):
            welcome = (
                "🎛️ [TRADING AI PRO] BẢNG ĐIỀU KHIỂN TỪ XA\n"
                "────────────────────────\n"
                "Hệ thống đang kết nối trực tuyến. Xem thống kê lệnh tay / copy kèo qua các nút bấm bên dưới:"
            )
            # Gỡ bỏ phím Reply Keyboard cũ ở đáy màn hình (Telegram bắt gửi kèm 1 tin) rồi XÓA ngay tin đó
            # (người dùng không muốn thấy tin "Đã kích hoạt chế độ phím bấm", 01/12/2026)
            rm = self._telegram_api_call(token, "sendMessage", {
                "chat_id": chat_id,
                "text": ".",
                "reply_markup": {"remove_keyboard": True}
            })
            try:
                rm_id = ((rm or {}).get("result") or {}).get("message_id")
                if rm_id:
                    self._telegram_api_call(token, "deleteMessage", {"chat_id": chat_id, "message_id": rm_id})
            except Exception:
                pass
            self._telegram_send_with_keyboard(token, chat_id, welcome)

        elif norm_txt in ("thống kê", "/stats", "/status"):
            self._tg_bg(self._tg_send_report, token, chat_id)

        elif norm_txt in self.SIGCOPY_CMD_CANCEL:
            n_rm = self._sigcopy_cancel_all()
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text":
                                    f"COPY KÈO: đã hủy {n_rm} lệnh chờ ({now_str}). Lệnh đã khớp giữ nguyên."})

        elif norm_txt in self.SIGCOPY_CMD_ON + self.SIGCOPY_CMD_OFF + self.SIGCOPY_CMD_STATUS:
            # Bật/tắt COPY KÈO từ xa (người dùng yêu cầu 01/12/2026). Đổi ô Tk trên luồng giao diện qua _ui_after.
            snap = self.__dict__.get("_sigcopy_snap") or {}
            if norm_txt in self.SIGCOPY_CMD_STATUS:
                on = bool(snap.get("enabled"))
                head = f"COPY KÈO đang {'BẬT' if on else 'TẮT'}"
            else:
                on = norm_txt in self.SIGCOPY_CMD_ON
                self._ui_after(0, self._sigcopy_set_enabled, on)
                head = f"Đã {'BẬT' if on else 'TẮT'} COPY KÈO ({now_str})"
            lines = [head]
            if on:
                lines.append(f"Nhóm bắn kèo: {snap.get('group_id') or 'CHƯA ĐIỀN (bot chưa nghe nhóm nào)'}")
                lines.append(f"Mỗi kèo {snap.get('n', 1)} lệnh x {float(snap.get('lot', 0.01)):g} lot, "
                             f"lệch tối đa {float(snap.get('max_dev', 2.0)):g} giá")
            lines.append("Lệnh: /copy_on (bật), /copy_off (tắt), /copy (xem trạng thái), /copy_cancel (hủy mọi lệnh chờ), /giu <số lệnh> hoặc chỉ gửi số lệnh / #số lệnh (bot không đụng lệnh đó), /bo_giu <số lệnh>, /quanly <số lệnh> (bot nhận quản lý lệnh tay đó, kể cả lệnh có SL/TP từ đầu)")
            lines.append("Khi copy kèo BẬT, dưới tin bot có nút: Dời BE, Chốt 50% (lệnh copy kèo), Đóng hết (lệnh copy kèo + lệnh tay + mọi lệnh chờ của chúng), Đóng/Hủy BUY, Đóng/Hủy SELL (như Đóng hết nhưng chỉ 1 chiều)")
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text": "\n".join(lines)})

        elif is_protect:
            # Giữ lệnh gồng lãi: bot không đụng (người dùng yêu cầu 02/12/2026)
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text":
                                    self._cm_protect_command(norm_txt) or "Gõ /giu <số lệnh>, ví dụ /giu 881302323"})

        elif is_mm_set:
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text": self._mm_set_command(norm_txt)})

        elif is_pa:
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text": self._pa_command(norm_txt.lstrip("/"), raw=text)})

        elif is_p50:
            self._telegram_api_call(token, "sendMessage", {"chat_id": chat_id, "text": self._p50_command(norm_txt)})

        elif not in_group:
            # Tin nhắn thường (không phải đúng một lệnh): KHÔNG kích hoạt gì, chỉ gợi ý lệnh hợp lệ (trong nhóm thì im lặng, tránh spam)
            self._telegram_api_call(token, "sendMessage", {
                "chat_id": chat_id,
                "text": "ℹ️ Lệnh hợp lệ (gõ đúng nguyên lệnh):\n- /menu: bảng điều khiển\n- /stats hoặc 'thống kê': thống kê\n- /copy_on, /copy_off: bật / tắt copy kèo\n- /copy: xem trạng thái copy kèo\n- /copy_cancel: hủy mọi lệnh chờ copy kèo\n- /giu <số lệnh>: bot không đụng lệnh đó\n- /bo_giu <số lệnh>: bỏ giữ lệnh\n- /quanly <số lệnh>: bot nhận quản lý lệnh tay đó\n- <ID> chot 50 <giá> / chot 50: hẹn chốt 50% theo giá cho mọi lệnh tay & kèo\n- set sl10 / set be3 / set tp5 / set tr2 / set gop on / set rieng on / set bao dong / set on / set off: lệnh tay Vàng\n- set btc ... / set dau ...: lệnh tay BTC / Dầu (gõ 'set' để xem)\n- cb xau 4000 / cb xau off / cb: cảnh báo giá (xau, btc, dau/usoi/oil, eth, gu/gbp, nas100/ustec, usd/cad, xag/bac, euro/eu, dxy)",
            })
        elif in_group:
            self._tg_diag("ignore_group", f"Tin trong nhóm không phải lệnh hợp lệ nên bot im lặng: '{text[:30]}' (gõ đúng nguyên lệnh: /menu /stats /copy).", 60.0)



    def _cm_today_stats(self, symbol: str) -> dict:
        """Thống kê hôm nay (giờ VN, cách tính ngày giống thống kê bot) của lệnh copy kèo và lệnh tay mã symbol
        (người dùng yêu cầu 02/12/2026). Trả {"copy": (lãi, thắng, thua, hòa), "manual": (...)}; lỗi -> {}."""
        if not (MT5_AVAILABLE and symbol):
            return {}
        try:
            vn_now = datetime.now(tz=VN_TZ)
            start = vn_now.replace(hour=0, minute=0, second=0, microsecond=0)
            q_from = datetime.fromtimestamp(int(start.timestamp()) - 7200)
            q_to = datetime.fromtimestamp(int(vn_now.timestamp()) + 7200)
            with self._mt5_lock:
                deals = mt5.history_deals_get(q_from, q_to)
            if deals is None:
                return {}
            magic_by_pos = {d.position_id: d.magic for d in deals if d.entry == mt5.DEAL_ENTRY_IN}
            pnl_by_pos = {}
            for d in deals:
                if d.entry == mt5.DEAL_ENTRY_IN or d.symbol != symbol:
                    continue
                if datetime.fromtimestamp(int(d.time), tz=VN_TZ).date() != vn_now.date():
                    continue
                mg = magic_by_pos.get(d.position_id)
                if mg is None:
                    mg = self._resolve_position_magic(d.position_id, {})
                kind = "manual" if mg == 0 else ("copy" if mg == self.SIGCOPY_MAGIC else None)
                if kind:
                    k = (kind, d.position_id)
                    pnl_by_pos[k] = pnl_by_pos.get(k, 0.0) + float(d.profit + d.swap + d.commission + getattr(d, "fee", 0.0))
            out = {"copy": [0.0, 0, 0, 0], "manual": [0.0, 0, 0, 0]}
            for (kind, _pid), v in pnl_by_pos.items():
                o = out[kind]
                o[0] += v
                o[1 if v > 0.05 else (2 if v < -0.05 else 3)] += 1
            return {k: tuple(v) for k, v in out.items()}
        except Exception:
            return {}

    def _generate_telegram_stats_report(self) -> str:
        """Báo cáo Telegram: tài khoản + thống kê hôm nay của lệnh copy kèo / lệnh tay (Vàng, BTC, Dầu) + lệnh đang mở/chờ."""
        now_dt = datetime.now(tz=VN_TZ)
        time_str = now_dt.strftime("%H:%M:%S")
        date_str = now_dt.strftime("%d/%m/%Y")

        acc_id = "Chưa kết nối"
        balance = 0.0
        equity = 0.0
        open_positions = []
        if MT5_AVAILABLE:
            try:
                with self._mt5_lock:
                    ai = mt5.account_info()
                    if ai:
                        acc_id = str(ai.login)
                        balance = float(ai.balance)
                        equity = float(ai.equity)
                    open_positions = list(mt5.positions_get() or [])
            except Exception:
                pass

        sym_xau = str(self._get_profile_cfg("XAUUSD").get("symbol", "XAUUSD")).strip()
        sym_btc = str(self._get_profile_cfg("BTCUSD").get("symbol", "BTCUSD")).strip()

        floating_profit = sum(float(p.profit) for p in open_positions) if open_positions else 0.0
        cm = self._cm_today_stats(sym_xau)  # lệnh copy kèo + lệnh tay mã Vàng (02/12/2026)
        cm_btc = self._cm_today_stats(sym_btc) if sym_btc and sym_btc != sym_xau else {}
        # Lệnh tay Dầu (người dùng yêu cầu 02/12/2026): chỉ có lệnh tay, không có bot
        try:
            sym_oil = self._manual_mgr_symbol("USOIL")
        except Exception:
            sym_oil = ""
        cm_oil = self._cm_today_stats(sym_oil) if sym_oil and sym_oil not in (sym_xau, sym_btc) else {}
        total_pnl = (floating_profit + sum(v[0] for v in cm.values())
                     + (cm_btc["manual"][0] if "manual" in cm_btc else 0.0)
                     + (cm_oil["manual"][0] if "manual" in cm_oil else 0.0))

        lines = [
            "📊 [TRADING AI PRO] BÁO CÁO LỆNH TAY & COPY KÈO",
            f"⏰ Thời gian: {time_str} ({date_str})",
            "────────────────────────",
            f"💳 Tài khoản MT5: {acc_id}",
            f"💰 Số dư (Balance): {balance:,.2f} USD",
            f"📈 Vốn (Equity): {equity:,.2f} USD",
            f"💵 Tổng Lãi/Lỗ hôm nay: {total_pnl:+,.2f} USD",
        ]
        for kind, title in (("copy", "COPY KÈO"), ("manual", "LỆNH TAY")):
            if kind in cm:
                v_pnl, v_w, v_l, v_be = cm[kind]
                lines += ["", f"{title} ({sym_xau}):", f"   • Lãi ngày (lệnh đã đóng): {v_pnl:+,.2f} USD",
                          f"   • {v_w + v_l + v_be} lệnh: {v_w}W - {v_l}L - {v_be} hòa"]
        if "manual" in cm_btc:
            v_pnl, v_w, v_l, v_be = cm_btc["manual"]
            lines += ["", f"LỆNH TAY BTC ({sym_btc}):", f"   • Lãi ngày (lệnh đã đóng): {v_pnl:+,.2f} USD",
                      f"   • {v_w + v_l + v_be} lệnh: {v_w}W - {v_l}L - {v_be} hòa"]
        if "manual" in cm_oil:
            v_pnl, v_w, v_l, v_be = cm_oil["manual"]
            lines += ["", f"LỆNH TAY DẦU ({sym_oil}):", f"   • Lãi ngày (lệnh đã đóng): {v_pnl:+,.2f} USD",
                      f"   • {v_w + v_l + v_be} lệnh: {v_w}W - {v_l}L - {v_be} hòa"]
        lines += [
            "────────────────────────",
            f"⚡ Lệnh đang mở: {len(open_positions)} vị thế (Lãi thả nổi: {floating_profit:+,.2f}$)",
        ]
        # Ghi rõ ID + loại lệnh (bot / copy / tay / GIỮ) và cả lệnh chờ (người dùng yêu cầu 02/12/2026)
        try:
            prot = self._cm_protected()
        except Exception:
            prot = set()

        def _kind(o):
            mg = getattr(o, "magic", None)
            k = "tay" if mg == 0 else ("copy" if mg == self.SIGCOPY_MAGIC else "khác")
            return k + (", GIỮ" if o.ticket in prot else "")
        if open_positions:
            for p in open_positions[:10]:
                t_str = "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL"
                lines.append(f"   • #{p.ticket}: {t_str} {p.symbol} {p.volume:.2f}L [{_kind(p)}] (P/L: {p.profit:+,.2f}$)")
            if len(open_positions) > 10:
                lines.append(f"   ... và còn {len(open_positions) - 10} lệnh khác.")
        pend = []
        if MT5_AVAILABLE and getattr(mt5, "orders_get", None) is not None:
            for sym_ in dict.fromkeys(x for x in (sym_xau, sym_btc, sym_oil) if x):
                try:
                    with self._mt5_lock:
                        pend.extend(list(mt5.orders_get(symbol=sym_) or []))
                except Exception:
                    pass
        if pend:
            names = {2: "BUY LIMIT", 3: "SELL LIMIT", 4: "BUY STOP", 5: "SELL STOP", 6: "BUY STOP LIMIT", 7: "SELL STOP LIMIT"}
            lines.append(f"⏳ Lệnh chờ: {len(pend)} lệnh")
            for o in pend[:10]:
                vol = float(getattr(o, "volume_current", 0.0) or getattr(o, "volume_initial", 0.0) or 0.0)
                _dg = 3 if o.symbol == sym_oil else 2
                lines.append(f"   • #{o.ticket}: {names.get(int(getattr(o, 'type', -1)), 'CHỜ')} {o.symbol} {vol:.2f}L "
                             f"ở {float(o.price_open):.{_dg}f} [{_kind(o)}]")
            if len(pend) > 10:
                lines.append(f"   ... và còn {len(pend) - 10} lệnh chờ khác.")

        return "\n".join(lines)

    def test_telegram_connection(self):
        """Gửi tin nhắn thử nghiệm kiểm tra tính hợp lệ của Bot Token & Chat ID."""
        token = str(getattr(self, "telegram_bot_token_var", tk.StringVar()).get()).strip()
        chat_id = self._tg_target_chat_id()  # ID nhóm chat, trống -> gửi riêng ID người điều khiển
        if not token or not chat_id:
            self.show_toast("Vui lòng nhập Bot Token và ID nhóm chat (hoặc ID người điều khiển)!", is_error=True, duration_ms=3000)
            return

        def _worker():
            # 1. Tự động dọn sạch webhook bên thứ 3 (nếu có)
            self._telegram_api_call(token, "deleteWebhook", {"drop_pending_updates": True}, timeout=15)

            # 2. Xóa bỏ phím reply keyboard cũ ở đáy màn hình
            self._telegram_api_call(token, "sendMessage", {
                "chat_id": chat_id,
                "text": "🔄 Đang dọn sạch bàn phím cũ và khởi tạo nút bấm trực tiếp...",
                "reply_markup": {"remove_keyboard": True}
            }, timeout=10)

            # 3. Gửi thông báo kết nối thành công kèm nút bấm Inline Keyboard
            now_str = datetime.now(tz=VN_TZ).strftime("%H:%M:%S (%d/%m/%Y)")
            msg = (
                "✅ [TRADING AI PRO] KẾT NỐI THÀNH CÔNG\n"
                f"⏰ Thời gian: {now_str}\n"
                "────────────────────────\n"
                "• Hệ thống MT5 đã liên kết thành công với Telegram của bạn.\n"
                "• Chế độ nút bấm trực tiếp (Inline Buttons) đã được kích hoạt.\n"
                "• Bấm nút bên dưới để điều khiển bật/tắt bot hoặc xem thống kê:"
            )
            res = self._telegram_send_with_keyboard(token, chat_id, msg, timeout=10)
            if res and res.get("ok"):
                self.root.after(0, lambda: self.show_toast("Đã gửi tin nhắn thử thành công đến Telegram!", is_error=False, duration_ms=3500))
                self.log("✅ [Telegram] Đã gửi tin nhắn thử nghiệm thành công tới Telegram!")
            else:
                err_desc = res.get("description", "Không rõ nguyên nhân") if isinstance(res, dict) else (self._tg_tls_get("reason") or getattr(self, "_tg_last_error", "") or "Lỗi kết nối mạng hoặc sai Token/Chat ID")
                self.root.after(0, lambda: self.show_toast(f"Lỗi gửi Telegram: {err_desc}", is_error=True, duration_ms=4500))
                self.log(f"❌ [Telegram] Lỗi gửi tin nhắn thử: {err_desc}")

        threading.Thread(target=_worker, daemon=True).start()

    def _bind_auto_save_settings(self):
        for var in self._get_settings_vars_map().values():
            var.trace_add("write", self.save_user_settings)
        self.root.bind_all("<Button-1>", self._on_global_click_commit_entry, add="+")
        self.root.bind_all("<Button-1>", self._on_global_click_outside_menu, add="+")
        self.root.bind_all("<Button-3>", self._on_global_click_outside_menu, add="+")

    def _bind_buffered_entry(self, ent, var, scale=None):
        """Ô nhập cài đặt chỉ ghi vào biến thật khi rời ô (bấm chuột ra ngoài) hoặc bấm Enter (người dùng yêu cầu 10/12/2026):
        đang xóa/gõ dở thì bot vẫn dùng giá trị cũ. Biến thật đổi từ code (nạp cấu hình, khôi phục, Telegram) mà ô không
        đang được gõ -> hiện giá trị mới lên ô. Trả hàm ghi (commit).
        scale (hàm trả cỡ 1 pip theo giá, 11/12/2026): ô hiện và nhận số PIP, biến thật (bot đọc, lưu file) vẫn là GIÁ."""
        def _disp(real):
            if scale is None:
                return str(real)
            try:
                return self._num_txt(float(str(real).strip().replace(",", ".")) / scale())
            except Exception:
                return str(real)

        def _real(txt):
            if scale is None:
                return txt
            try:
                return self._num_txt(float(str(txt).strip().replace(",", ".")) * scale())
            except Exception:
                return txt  # chữ sai: ghi nguyên để kiểm tra ô báo lỗi như cũ
        buf = tk.StringVar(value=_disp(var.get()))
        ent.configure(textvariable=buf)

        def _commit(*_a):
            try:
                if _disp(var.get()) != buf.get():
                    var.set(_real(buf.get()))
            except Exception:
                pass

        def _pull(*_a):
            try:
                if buf.get() != _disp(var.get()) and ent.focus_get() is not ent:
                    buf.set(_disp(var.get()))
            except Exception:
                pass
        var.trace_add("write", _pull)
        if scale is not None:
            self.__dict__.setdefault("_pip_refresh", []).append(_pull)
        ent._kr_commit = _commit
        ent._kr_buf = buf
        return _commit

    def _on_global_click_commit_entry(self, event):
        """Bấm chuột ra chỗ khác (kể cả biểu đồ, nền trống không nhận focus) khi đang gõ ô cài đặt -> ghi ô đó rồi rời ô."""
        try:
            f = self.root.focus_get()
            w = getattr(event, "widget", None)
            if f is None or w is f or not callable(getattr(f, "_kr_commit", None)):
                return
            f._kr_commit()
            if hasattr(w, "focus_set"):
                w.focus_set()
            else:
                self.root.focus_set()
        except Exception:
            pass

    def _on_global_click_outside_menu(self, event):
        """Khi Menu đang sổ ra, nếu click chuột ở bất kỳ chỗ nào bên ngoài Menu thì tự động thu Menu vào."""
        if not self.left_menu_visible or self._drawer_anim_job is not None:
            return
        w = getattr(event, "widget", None)
        if w is self.menu_toggle_btn or w is self.drawer_close_btn:
            return
        w_str = str(w).lower()
        if "popdown" in w_str or "combobox" in w_str:
            return
        curr = w
        while curr is not None:
            if curr is self.left_panel:
                return
            curr = getattr(curr, "master", None)
        try:
            lx = self.left_panel.winfo_rootx()
            ly = self.left_panel.winfo_rooty()
            lw = self.left_panel.winfo_width()
            lh = self.left_panel.winfo_height()
            if lx <= event.x_root <= lx + lw and ly <= event.y_root <= ly + lh:
                return
        except Exception:
            pass
        self.toggle_left_menu()

    def _highlight_active_tf_btn(self, active_tf: str):
        if not hasattr(self, "tf_quick_btns"):
            return
        for tf_k, btn in self.tf_quick_btns.items():
            if tf_k == active_tf:
                btn.config(bg=GOLD_ACCENT, fg="#000000")
            else:
                btn.config(bg="#222c3c", fg=TEXT_MAIN)

    def switch_chart_timeframe_quick(self, tf_opt: str):
        """Đổi nhanh khung thời gian hiển thị nến trên biểu đồ (chỉ để xem)."""
        pk = self.active_profile_key
        if not hasattr(self, "chart_view_tf_by_profile"):
            self.chart_view_tf_by_profile = {}
        self.chart_view_tf_by_profile[pk] = tf_opt
        self.user_zoomed = False
        self.saved_xlim = None
        self.saved_ylim = None
        if pk in self.profile_ctx:
            self.profile_ctx[pk]["user_zoomed"] = False
            self.profile_ctx[pk]["saved_xlim"] = None
            self.profile_ctx[pk]["saved_ylim"] = None
        self._highlight_active_tf_btn(tf_opt)
        symbol = str(self._get_profile_cfg(pk).get("symbol", pk)).strip()
        try:
            df_view = self.fetch_mt5_candles(symbol, tf_opt, 450, include_forming=True)
            if df_view is not None:
                self._draw_candlestick_chart(df_hist=df_view, symbol=symbol, tf=tf_opt, has_forming_candle=True)
        except Exception as e:
            self.log(f"⚠️ [{pk}] Chưa tải được nến khung [{tf_opt}] do MT5 đang mất kết nối: {e}")
        self.log(f"[{pk}] Đang xem biểu đồ khung [{tf_opt}].")

    def toggle_left_menu(self):
        """Trượt mượt mà (Slide-Over Animation) cột Menu bên trái mà không làm giật hay vẽ lại biểu đồ."""
        if self._drawer_anim_job is not None:
            try:
                self.root.after_cancel(self._drawer_anim_job)
            except Exception:
                pass
            self._drawer_anim_job = None

        self.left_menu_visible = not self.left_menu_visible
        if self.left_menu_visible:
            self.left_panel.lift()
            self.menu_toggle_btn.config(bg="#32415c", fg="#ffffff")
            target_x = 0
        else:
            self.menu_toggle_btn.config(bg="#252f42", fg="#ffffff")
            target_x = -self.drawer_width - 5
            self.save_user_settings()
            self.apply_live_settings_and_rescan(profile_key=self.active_profile_key, source_label="Đóng Menu Cài Đặt")

        self._animate_drawer_step(target_x)

    def _animate_drawer_step(self, target_x: int):
        diff = target_x - self.drawer_x
        if abs(diff) <= 4:
            self.drawer_x = target_x
            self.left_panel.place(x=self.drawer_x, y=0, relheight=1.0, width=self.drawer_width)
            self._drawer_anim_job = None
            return
        # Nội suy mượt kiểu Ease-Out (nhanh lúc đầu, êm dần lúc cuối)
        step = int(diff * 0.42)
        if step == 0:
            step = 4 if diff > 0 else -4
        self.drawer_x += step
        self.left_panel.place(x=self.drawer_x, y=0, relheight=1.0, width=self.drawer_width)
        self._drawer_anim_job = self.root.after(12, self._animate_drawer_step, target_x)

    def _register_active_instance_lock(self):
        """Ghi nhận PID và Handle cửa sổ của phiên đang chạy để chống mở trùng hoặc chạy ngầm 2 App."""
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            info = {
                "pid": os.getpid(),
                "hwnd": int(hwnd),
                "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            with open(INSTANCE_LOCK_FILE, "w", encoding="utf-8") as f:
                json.dump(info, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _release_active_instance_lock(self):
        """Giải phóng file khóa phiên chạy khi đóng ứng dụng."""
        try:
            if os.path.exists(INSTANCE_LOCK_FILE):
                with open(INSTANCE_LOCK_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("pid") == os.getpid():
                    os.remove(INSTANCE_LOCK_FILE)
        except Exception:
            pass

    def _on_close_window(self):
        self._app_closing = True
        # Chốt an toàn: dù bước dọn dẹp nào bị treo (vd. MT5 không phản hồi), tiến trình vẫn tự thoát sau 8s, không chạy ngầm
        try:
            _wd = threading.Timer(8.0, os._exit, args=(0,))
            _wd.daemon = True
            _wd.start()
        except Exception:
            pass
        try:
            self.root.withdraw()
        except Exception:
            pass
        try:
            self.save_user_settings()
        except Exception:
            pass
        try:
            if self.__dict__.get("_pa_list") is not None:
                with self._pa_lock():
                    self._pa_save()
        except Exception:
            pass
        try:
            if MT5_AVAILABLE and self._mt5_lock.acquire(timeout=3.0):  # không chờ mãi nếu luồng khác đang kẹt trong lệnh MT5
                try:
                    mt5.shutdown()
                finally:
                    self._mt5_lock.release()
        except Exception:
            pass
        self._write_file_log("Đã đóng ứng dụng an toàn và giải phóng toàn bộ tiến trình chạy ngầm.")
        self._release_active_instance_lock()
        self._cleanup_workspace_junk()
        try:
            self.root.destroy()
        except Exception:
            pass
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(0)

    def _tab_logical_idx(self) -> int:
        """Số LOGIC của tab đang mở (2 Lịch sử, 4 Lệnh tay, 5 Copy kèo, 6 Nhật ký), không phụ thuộc vị trí hiển thị. Không thấy -> -1."""
        try:
            sel = str(self.bottom_notebook.select())
            order = getattr(self, "_tab_logical_order", None)
            if not order:
                return self.bottom_notebook.index(sel)
            for i, w in enumerate(order):
                if w is not None and str(w) == sel:
                    return i
        except Exception:
            pass
        return -1

    def _on_tab_changed(self, event):
        selected_idx = self._tab_logical_idx()
        if selected_idx == 2:
            # LỊCH SỬ GIAO DỊCH & XUẤT EXCEL
            self._refresh_history_tab()
        elif selected_idx == 4:
            # LỆNH TAY -> vẽ bảng ngay nếu khóa MT5 đang rảnh, không thì chờ nhịp 1 giây
            if self._mt5_lock.acquire(blocking=False):
                try:
                    self._manual_mgr_tick()
                finally:
                    self._mt5_lock.release()
        elif selected_idx == 5:
            # COPY KÈO -> vẽ bảng ngay nếu khóa MT5 đang rảnh
            if self._mt5_lock.acquire(blocking=False):
                try:
                    self._sigcopy_tick()
                finally:
                    self._mt5_lock.release()

    # =========================================================================
    # TƯƠNG TÁC BIỂU ĐỒ KIỂU TRADINGVIEW (ZOOM / PAN / X-SCALE / Y-SCALE / CROSSHAIR)
    # =========================================================================
    def reset_chart_view(self):
        self.user_zoomed = False
        self.saved_xlim = None
        self.saved_ylim = None
        self._selected_deal_ticket_focus = None
        self._active_viewing_closed_deal = None
        self._chart_visible_bars = 110
        self._last_drawn_chart_key = None
        self._refresh_realtime_chart(force_full_redraw=True)

    def _on_chart_view_bars_changed(self):
        """Ô 'Số nến hiển thị trên biểu đồ' (Mục 1) đổi: lưu bản chụp cho luồng vẽ, vẽ lại sau khi ngừng gõ (luồng giao diện)."""
        try:
            v = int(float(str(self.chart_view_bars_var.get()).strip()))
        except (ValueError, TypeError, AttributeError):
            return
        if not 20 <= v <= 400 or v == getattr(self, "_chart_default_vis", 110):
            return
        self._chart_default_vis = v
        if getattr(self, "_loading_settings", False):
            return
        try:
            job = getattr(self, "_chart_vis_job", None)
            if job is not None:
                self.root.after_cancel(job)
            self._chart_vis_job = self.root.after(600, self._chart_view_bars_redraw)
        except Exception:
            pass

    def _chart_view_bars_redraw(self):
        self._chart_vis_job = None
        try:
            if not self.user_zoomed:
                self.reset_chart_view()
        except Exception:
            pass

    def adjust_chart_horizontal_scale(self, factor: float):
        """Thu hẹp (factor > 1) hoặc giãn rộng (factor < 1) số nến hiển thị trên biểu đồ theo chiều ngang."""
        cur_xlim = self.ax.get_xlim()
        right_edge = cur_xlim[1]
        cur_span = max(cur_xlim[1] - cur_xlim[0], 12.0)
        total_x = max(self._chart_total_x, 80)
        new_span = float(np.clip(cur_span * factor, 18.0, total_x + 15.0))
        new_left = max(-2.5, right_edge - new_span)
        self.saved_xlim = (new_left, right_edge)
        self._chart_visible_bars = int(round(new_span))
        # Tự động căn lại trục giá Y vừa khít với vùng nến đang nhìn thấy
        auto_ylim = self._compute_visible_ylim(self.saved_xlim[0], self.saved_xlim[1])
        if auto_ylim is not None:
            self.saved_ylim = auto_ylim
            self.ax.set_ylim(self.saved_ylim)
        else:
            self.saved_ylim = self.ax.get_ylim()
        self.user_zoomed = True
        self.ax.set_xlim(self.saved_xlim)
        self._sync_xlim_dependents(self.saved_xlim)
        self._request_canvas_redraw()

    def _compute_visible_ylim(self, x0: float, x1: float):
        """
        Tính giới hạn trục giá Y (ylim) tự động ôm sát toàn bộ nến, râu nến và giá Live nằm trong vùng hiển thị [x0, x1].
        Đảm bảo giá và râu nến không bao giờ bị đâm xuyên qua trục Y hoặc bị mất khỏi màn hình khi thị trường biến động mạnh.
        """
        hist = self._chart_hist_df
        if hist is None or len(hist) == 0:
            return None
        n_hist = len(hist)
        i_start = max(0, min(n_hist - 1, int(math.floor(x0))))
        i_end = max(i_start, min(n_hist - 1, int(math.ceil(x1))))
        sub = hist.iloc[i_start:i_end + 1]
        if len(sub) == 0:
            return None

        lows = [float(sub["low"].min())]
        highs = [float(sub["high"].max())]

        # CHỈ ôm giá đóng cửa Live và nến cuối cùng khi vùng nhìn đang hiển thị phần đuôi live (x1 >= n_hist - 5)
        if x1 >= n_hist - 5:
            last_row = hist.iloc[-1]
            live_p = float(last_row["close"])
            lows.append(live_p)
            highs.append(live_p)
            lows.append(float(last_row["low"]))
            highs.append(float(last_row["high"]))

        # Nếu đang soi nến của lệnh đã đóng, luôn ôm trọn các mức giá Entry/Exit/SL/TP của lệnh đó
        sel_cd = getattr(self, "_active_viewing_closed_deal", None)
        if sel_cd is not None:
            for k_p in ("open_price", "close_price", "sl", "tp"):
                v_p = float(sel_cd.get(k_p) or 0.0)
                if v_p > 0:
                    lows.append(v_p)
                    highs.append(v_p)

        y_min = min(lows)
        y_max = max(highs)
        raw_span = max(y_max - y_min, 0.5)

        # Chừa lề 4% (tối thiểu 0.3 giá) ở đỉnh và đáy: nến cao hơn trên khung (người dùng yêu cầu 02/12/2026; trước 10%, tối thiểu 0.8)
        pad = max(raw_span * 0.04, 0.3)
        target_y0 = y_min - pad
        target_y1 = y_max + pad

        return (target_y0, target_y1)

    def _stable_ylim(self, need):
        """Chống biểu đồ nhảy (người dùng báo 02/12/2026): trước đây mỗi lần vẽ lại (mỗi giây) trục giá tính lại theo
        nến -> râu nến mới, nến cũ trôi khỏi khung, đường vùng canh bật/tắt đều làm cả biểu đồ co giãn. Nay giữ nguyên
        khung giá cũ nếu nó vẫn chứa đủ vùng cần thấy và không rộng quá 1.3 lần; khi phải đổi thì chừa thêm 3% mỗi phía để lần sau
        ít phải đổi. Chỉ đổi cách hiển thị."""
        try:
            n0, n1 = float(need[0]), float(need[1])
            span_n = max(n1 - n0, 1e-6)
            old = getattr(self, "_stable_ylim_last", None)
            pk_ = getattr(self, "active_profile_key", None)
            key = (pk_, (getattr(self, "chart_view_tf_by_profile", None) or {}).get(pk_))
            if old is not None and old[0] == key:
                o0, o1 = old[1]
                if o0 <= n0 and o1 >= n1 and (o1 - o0) <= span_n * 1.3:
                    return (o0, o1)
            extra = span_n * 0.03
            res = (n0 - extra, n1 + extra)
            self._stable_ylim_last = (key, res)
            return res
        except Exception:
            return need

    def _sync_xlim_dependents(self, xlim):
        """Cập nhật mật độ nhãn thời gian trục X và vị trí nhãn Entry/SL/TP khi thu phóng hoặc kéo biểu đồ."""
        all_times = self._chart_all_times
        if all_times:
            i0 = max(0, int(math.floor(xlim[0])))
            i1 = min(len(all_times) - 1, int(math.ceil(xlim[1])))
            vis_count = max(1, i1 - i0 + 1)
            step = max(1, vis_count // 10)
            tick_indices = list(range(i0, i1 + 1, step))
            self.ax.set_xticks(tick_indices)
            self.ax.set_xticklabels([all_times[k] for k in tick_indices], color=TEXT_MAIN)

        if self._pos_text_artists:
            span = max(xlim[1] - xlim[0], 10.0)
            base_x = xlim[0] + span * 0.018
            col_step = span * 0.18
            for txt_artist, col_idx in self._pos_text_artists:
                try:
                    _, y_pos = txt_artist.get_position()
                    txt_artist.set_position((base_x + col_idx * col_step, y_pos))
                except Exception:
                    pass

    def _get_candle_countdown_str(self, candle_ts, tf_str: str, symbol: str = None) -> str:
        """Tính chuỗi thời gian đếm ngược (phút:giây) cho đến khi đóng cây nến hiện tại (chuẩn TradingView)."""
        if candle_ts is None:
            return "00:00"
        try:
            if hasattr(candle_ts, "timestamp"):
                c_ts = int(candle_ts.timestamp())
            elif isinstance(candle_ts, (int, float)):
                c_ts = int(candle_ts)
            else:
                c_ts = int(pd.to_datetime(candle_ts).timestamp())
        except Exception:
            return "00:00"

        tf_map = {
            "M1": 60,
            "M5": 300,
            "M15": 900,
            "M30": 1800,
            "H1": 3600,
            "H4": 14400,
            "D1": 86400,
        }
        dur = tf_map.get(str(tf_str).upper().strip(), 60)

        # Lấy mốc thời gian hiện tại (ưu tiên broker server time từ tick nếu có)
        now_ts = int(time.time())
        if MT5_AVAILABLE and symbol:
            try:
                with self._mt5_lock:
                    tick = mt5.symbol_info_tick(symbol)
                if tick and getattr(tick, "time", 0) > 0:
                    if abs(now_ts - tick.time) < 600:
                        now_ts = int(tick.time)
            except Exception:
                pass

        elapsed = max(0, now_ts - c_ts)
        if elapsed <= dur:
            rem = dur - elapsed
        else:
            rem = max(0, dur - (elapsed % dur))
            if rem == dur:
                rem = 0

        if rem >= 3600:
            h = rem // 3600
            m = (rem % 3600) // 60
            s = rem % 60
            return f"{h:02d}:{m:02d}:{s:02d}"
        else:
            m = rem // 60
            s = rem % 60
            return f"{m:02d}:{s:02d}"

    def _on_mouse_scroll(self, event):
        """Lăn chuột lên để mở rộng nến (xem rõ chi tiết), lăn chuột xuống để thu hẹp nến (xem bao quát nhiều nến hơn)."""
        if event.inaxes != self.ax:
            return
        scale_factor = 0.80 if event.button == "up" else 1.25
        self.adjust_chart_horizontal_scale(scale_factor)

    def _is_on_price_axis(self, event) -> bool:
        """Kiểm tra xem con trỏ chuột có đang nằm trên vùng Thanh Giá (cột số giá bên phải hoặc bên trái) không."""
        if event.x is None or event.y is None:
            return False
        bbox = self.ax.bbox
        if bbox.width <= 0 or bbox.height <= 0:
            return False
        if not (bbox.y0 - 15 <= event.y <= bbox.y1 + 15):
            return False
        # Bao phủ toàn bộ cột số giá bên phải (từ mép phải đồ thị ra hết lề phải) và cột số giá bên trái
        return (event.x >= bbox.x1 - 18) or (event.x <= bbox.x0 + 18)

    def _is_on_time_axis(self, event) -> bool:
        """Kiểm tra xem con trỏ chuột có đang nằm trên Thanh Thời Gian (trục X phía dưới biểu đồ) không."""
        if event.x is None or event.y is None:
            return False
        bbox = self.ax.bbox
        if bbox.width <= 0 or bbox.height <= 0:
            return False
        if not (bbox.x0 <= event.x <= bbox.x1):
            return False
        return 0 <= event.y <= bbox.y0 + 14

    def _on_mouse_press(self, event):
        # Nếu Menu đang mở mà click chuột vào biểu đồ (ngoài vùng Menu) -> Tự động thu Menu vào
        if self.left_menu_visible and self._drawer_anim_job is None:
            try:
                px = self.root.winfo_pointerx()
                lx = self.left_panel.winfo_rootx()
                lw = self.left_panel.winfo_width()
                if px > lx + lw:
                    self.toggle_left_menu()
            except Exception:
                self.toggle_left_menu()

        # Click chuột phải (Button 3) -> Hiển thị menu "Reset biểu đồ" như TradingView
        if event.button == 3:
            try:
                self.chart_context_menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
            finally:
                self.chart_context_menu.grab_release()
            return

        if event.dblclick:
            self.reset_chart_view()
            return

        if event.button == 1 and event.x is not None and event.y is not None:
            self._drag_start_px = (event.x, event.y)
            self._drag_start_xlim = self.ax.get_xlim()
            self._drag_start_ylim = self.ax.get_ylim()
            if self._is_on_price_axis(event):
                self._drag_mode = "Y_SCALE"
                self.canvas_widget.config(cursor="sb_v_double_arrow")
            elif self._is_on_time_axis(event):
                self._drag_mode = "X_SCALE"
                self.canvas_widget.config(cursor="sb_h_double_arrow")
            elif event.inaxes == self.ax:
                self._drag_mode = "PAN"
                self.canvas_widget.config(cursor="fleur")
            else:
                self._drag_start_px = None
                self._drag_mode = None

    def _on_mouse_release(self, event):
        self._drag_start_px = None
        self._drag_mode = None
        if self._is_on_price_axis(event):
            self.canvas_widget.config(cursor="sb_v_double_arrow")
        elif self._is_on_time_axis(event):
            self.canvas_widget.config(cursor="sb_h_double_arrow")
        else:
            self.canvas_widget.config(cursor="crosshair" if event.inaxes == self.ax else "")

    def _request_canvas_redraw(self, full: bool = True):
        """Gộp các yêu cầu vẽ lại biểu đồ trong khung 16ms (~60 FPS) kèm kỹ thuật Blitting giúp rê chuột Crosshair chỉ mất ~10ms (~100 FPS)."""
        if full:
            self._redraw_full_needed = True
        if self._redraw_pending:
            return
        self._redraw_pending = True
        self.root.after(14, self._flush_canvas_redraw)

    def _flush_canvas_redraw(self):
        self._redraw_pending = False
        full = self._redraw_full_needed or (self._chart_bg_bbox is None)
        self._redraw_full_needed = False
        try:
            cross_arts = (self.cross_vline, self.cross_hline, self.cross_price_annot, self.cross_time_annot)
            if full:
                vis_states = [art.get_visible() if art is not None else False for art in cross_arts]
                for art in cross_arts:
                    if art is not None:
                        art.set_visible(False)
                self.canvas.draw()
                self._chart_bg_bbox = self.canvas.copy_from_bbox(self.fig.bbox)
                any_vis = False
                for art, v in zip(cross_arts, vis_states):
                    if art is not None and v:
                        art.set_visible(True)
                        self.ax.draw_artist(art)
                        any_vis = True
                if any_vis:
                    self.canvas.blit(self.fig.bbox)
            else:
                self.canvas.restore_region(self._chart_bg_bbox)
                for art in cross_arts:
                    if art is not None and art.get_visible():
                        self.ax.draw_artist(art)
                self.canvas.blit(self.fig.bbox)
        except Exception:
            try:
                self.canvas.draw_idle()
            except Exception:
                pass

    def _hide_crosshair(self):
        self._last_hover_xy = None
        changed = False
        for art in (self.cross_vline, self.cross_hline, self.cross_price_annot, self.cross_time_annot):
            if art is not None and art.get_visible():
                art.set_visible(False)
                changed = True
        if changed:
            self._request_canvas_redraw(full=False)

    def _apply_crosshair_xy(self, snap_x: float, ydata: float):
        if self.cross_vline is None or self.cross_hline is None:
            return
        idx = int(round(snap_x))
        self.cross_vline.set_xdata([snap_x, snap_x])
        self.cross_vline.set_visible(True)
        self.cross_hline.set_ydata([ydata, ydata])
        self.cross_hline.set_visible(True)

        if self.cross_price_annot is not None:
            self.cross_price_annot.xy = (1.0, ydata)
            self.cross_price_annot.set_text(f" {ydata:,.2f} ")
            self.cross_price_annot.set_visible(True)

        hist = self._chart_hist_df
        mean_df = self._chart_mean_df
        n_hist = self._chart_n_hist
        pred_gap = int(getattr(self, "_chart_pred_gap", 0))
        pred_start = n_hist + pred_gap

        if hist is not None and 0 <= idx < n_hist:
            r = hist.iloc[idx]
            ts_full = r["timestamps"].strftime("%d/%m %H:%M")
            o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
            chg = c - o
            if self.cross_time_annot is not None:
                self.cross_time_annot.xy = (snap_x, 0.0)
                self.cross_time_annot.set_text(f" {ts_full} ")
                self.cross_time_annot.set_visible(True)
            if hasattr(self, "ohlc_hover_lbl"):
                col = GREEN_UP if chg >= 0 else RED_DOWN
                self.ohlc_hover_lbl.config(
                    text=f"🕒 {ts_full}  |  O: {o:.2f}   H: {h:.2f}   L: {l:.2f}   C: {c:.2f} ({chg:+.2f}$)",
                    fg=col
                )
        else:
            if self.cross_time_annot is not None:
                self.cross_time_annot.set_visible(False)

    def _update_crosshair(self, event):
        """Hiển thị đường gióng chữ thập nét đứt + nhãn giá tối bên phải + thông số OHLC kiểu TradingView."""
        if event.inaxes != self.ax or event.xdata is None or event.ydata is None:
            self._hide_crosshair()
            return
        xdata = float(event.xdata)
        ydata = float(event.ydata)
        idx = int(round(xdata))
        snap_x = float(idx) if (0 <= idx < self._chart_total_x) else xdata
        self._last_hover_xy = (snap_x, ydata)
        self._apply_crosshair_xy(snap_x, ydata)
        self._request_canvas_redraw(full=False)

    def _on_mouse_motion(self, event):
        now_mono = time.monotonic()
        if (now_mono - getattr(self, "_last_mouse_motion_ts", 0.0)) < 0.020:
            return
        self._last_mouse_motion_ts = now_mono

        if self._drag_start_px is None:
            if self._is_on_price_axis(event):
                self.canvas_widget.config(cursor="sb_v_double_arrow")
                self._hide_crosshair()
            elif self._is_on_time_axis(event):
                self.canvas_widget.config(cursor="sb_h_double_arrow")
                self._hide_crosshair()
            elif event.inaxes == self.ax:
                self.canvas_widget.config(cursor="crosshair")
                self._update_crosshair(event)
            else:
                self.canvas_widget.config(cursor="")
                self._hide_crosshair()
            return

        if event.x is None or event.y is None:
            return

        dx_px = event.x - self._drag_start_px[0]
        dy_px = event.y - self._drag_start_px[1]

        bbox = self.ax.bbox
        if bbox.width <= 0 or bbox.height <= 0:
            return

        if self._drag_mode == "Y_SCALE":
            y0, y1 = self._drag_start_ylim
            y_center = (y0 + y1) * 0.5
            y_span = max(y1 - y0, 0.2)
            scale_factor = float(np.clip(1.006 ** (-dy_px), 0.15, 8.0))
            new_half = (y_span * scale_factor) * 0.5
            self.saved_xlim = self._drag_start_xlim
            self.saved_ylim = (y_center - new_half, y_center + new_half)
            self.user_zoomed = True
            self.ax.set_ylim(self.saved_ylim)
            self._request_canvas_redraw()
        elif self._drag_mode == "X_SCALE":
            x0, x1 = self._drag_start_xlim
            x_span = max(x1 - x0, 12.0)
            total_x = max(self._chart_total_x, 80)
            scale_factor = float(np.clip(1.006 ** (-dx_px), 0.2, 6.0))
            new_span = float(np.clip(x_span * scale_factor, 16.0, total_x + 20.0))
            new_left = max(-3.0, x1 - new_span)
            self.saved_xlim = (new_left, x1)
            self.saved_ylim = self._drag_start_ylim
            self.user_zoomed = True
            self.ax.set_xlim(self.saved_xlim)
            self._sync_xlim_dependents(self.saved_xlim)
            self._request_canvas_redraw()
        elif self._drag_mode == "PAN":
            x_span = self._drag_start_xlim[1] - self._drag_start_xlim[0]
            y_span = self._drag_start_ylim[1] - self._drag_start_ylim[0]

            dx_data = -(dx_px / bbox.width) * x_span
            dy_data = -(dy_px / bbox.height) * y_span

            total_x = max(self._chart_total_x, 80)
            new_x0 = float(np.clip(self._drag_start_xlim[0] + dx_data, -10.0, total_x - 5.0))
            new_x1 = new_x0 + x_span
            self.saved_xlim = (new_x0, new_x1)
            self.saved_ylim = (self._drag_start_ylim[0] + dy_data, self._drag_start_ylim[1] + dy_data)
            self.user_zoomed = True

            self.ax.set_xlim(self.saved_xlim)
            self.ax.set_ylim(self.saved_ylim)
            self._sync_xlim_dependents(self.saved_xlim)
            self._request_canvas_redraw()

    def _hide_hover_note(self, event=None):
        """Ẩn ghi chú nổi khi chuột rời khỏi dấu ?."""
        if hasattr(self, "_hover_note_timer") and self._hover_note_timer:
            try:
                self.root.after_cancel(self._hover_note_timer)
            except Exception:
                pass
            self._hover_note_timer = None

        if hasattr(self, "_active_hover_note") and self._active_hover_note:
            try:
                self._active_hover_note.destroy()
            except Exception:
                pass
            self._active_hover_note = None

    def _show_hover_note(self, widget, help_key):
        """Lên lịch hiển thị ghi chú nổi khi rê chuột vào dấu ?."""
        self._hide_hover_note()
        self._hover_note_timer = self.root.after(80, lambda: self._render_hover_note(widget, help_key))

    def _render_hover_note(self, widget, help_key):
        """Hiển thị bảng ghi chú nổi (như Excel/Google Sheets) chỉ với văn bản thuần túy, không dùng icon/ký tự."""
        guide = PARAM_HELP_GUIDE.get(help_key)
        if not guide or not widget.winfo_exists():
            return

        try:
            note = tk.Toplevel(self.root)
            note.wm_overrideredirect(True)
            note.configure(bg="#182232")
            note.attributes("-topmost", True)

            # Khung ghi chú viền mỏng dạng Excel / Google Sheets
            card = tk.Frame(
                note, bg="#182232", padx=10, pady=8,
                highlightthickness=1, highlightbackground="#3b4d66",
                relief=tk.SOLID, bd=1
            )
            card.pack(fill=tk.BOTH, expand=True)

            # Tiêu đề thông số - văn bản thuần túy không icon
            t_lbl = tk.Label(
                card, text=guide.get("title", help_key),
                bg="#182232", fg="#38bdf8",
                font=("Segoe UI", 9, "bold"), anchor="w"
            )
            t_lbl.pack(fill=tk.X, pady=(0, 4))

            # Phần 1: Ý nghĩa thông số
            m_hdr = tk.Label(
                card, text="Ý nghĩa:",
                bg="#182232", fg="#facc15",
                font=("Segoe UI", 8, "bold"), anchor="w"
            )
            m_hdr.pack(fill=tk.X, pady=(2, 1))

            m_txt = tk.Label(
                card, text=guide.get("what_is_it", ""),
                bg="#182232", fg="#e2e8f0",
                font=("Segoe UI", 8), justify="left", anchor="w",
                wraplength=380
            )
            m_txt.pack(fill=tk.X, pady=(0, 6))

            # Phần 2: Cách cài đặt hiệu quả
            s_hdr = tk.Label(
                card, text="Cách cài đặt hiệu quả:",
                bg="#182232", fg="#4ade80",
                font=("Segoe UI", 8, "bold"), anchor="w"
            )
            s_hdr.pack(fill=tk.X, pady=(2, 1))

            s_txt = tk.Label(
                card, text=guide.get("how_to_set", ""),
                bg="#182232", fg="#cbd5e1",
                font=("Segoe UI", 8), justify="left", anchor="w",
                wraplength=380
            )
            s_txt.pack(fill=tk.X)

            # Tự động tính vị trí hiển thị nổi cạnh dấu [?]
            note.update_idletasks()
            nw = note.winfo_reqwidth()
            nh = note.winfo_reqheight()

            bx = widget.winfo_rootx() + widget.winfo_width() + 8
            by = widget.winfo_rooty() - 4

            sw = widget.winfo_screenwidth()
            sh = widget.winfo_screenheight()

            if bx + nw > sw - 12:
                bx = max(10, widget.winfo_rootx() - nw - 8)
            if by + nh > sh - 35:
                by = max(10, sh - nh - 40)

            note.geometry(f"{nw}x{nh}+{bx}+{by}")
            self._active_hover_note = note

            # Đóng ghi chú khi rê chuột ra ngoài hoặc click
            note.bind("<Leave>", lambda e: self._hide_hover_note())
            note.bind("<ButtonPress>", lambda e: self._hide_hover_note())
        except Exception:
            pass

    def _create_help_badge(self, parent, help_key):
        """Tạo biểu tượng chấm hỏi tròn [?] hiển thị ghi chú Excel/Google Sheet thuần văn bản khi rê chuột."""
        c = tk.Canvas(parent, width=16, height=16, bg=PANEL_BG, highlightthickness=0, cursor="hand2")
        circle = c.create_oval(1, 1, 15, 15, fill="#1c2438", outline="#3b82f6", width=1)
        txt = c.create_text(8, 8, text="?", fill="#38bdf8", font=("Segoe UI", 7, "bold"))

        def _on_enter(e):
            c.itemconfig(circle, fill="#2a3a5c", outline="#eab308")
            c.itemconfig(txt, fill="#facc15")
            self._show_hover_note(c, help_key)

        def _on_leave(e):
            c.itemconfig(circle, fill="#1c2438", outline="#3b82f6")
            c.itemconfig(txt, fill="#38bdf8")
            self._hide_hover_note()

        c.bind("<Enter>", _on_enter)
        c.bind("<Leave>", _on_leave)
        c.bind("<Button-1>", lambda e: self._hide_hover_note())
        c.pack(side=tk.LEFT, padx=(4, 0))
        return c

    # ── KIỂM TRA THÔNG SỐ NHẬP (chỉ giao diện: tô màu ô, chặn nút Lưu / Áp dụng; luật ở trading_modules/param_rules.py) ──
    PARAM_ERR_BG = "#7f1d1d"   # ô sai: nền đỏ
    PARAM_WARN_BG = "#78350f"  # ô cần lưu ý: nền cam
    PARAM_OK_BG = "#10141d"    # màu thường của ô nhập

    def _install_param_validation(self):
        """Mọi ô của Menu: gõ / tích / chọn là kiểm tra lại (gộp vào 1 lượt rảnh của Tk, không chạy theo từng phím)."""
        try:
            smap = self._get_settings_vars_map()
        except Exception:
            return  # không bao giờ làm hỏng việc dựng giao diện
        for var in smap.values():
            try:
                var.trace_add("write", lambda *_a: self._schedule_param_validation())
            except Exception:
                pass
        self._schedule_param_validation()

    def _schedule_param_validation(self, slot: str = "menu", fn=None):
        pending = self.__dict__.setdefault("_param_val_pending", set())
        if slot in pending:
            return
        pending.add(slot)

        def _run():
            pending.discard(slot)
            try:
                (fn or self._validate_menu_settings)()
            except Exception:
                pass
        try:
            self.root.after_idle(_run)
        except Exception:
            pending.discard(slot)

    def _paint_param_issues(self, issues, widget_of: dict):
        """Tô ô nhập: lỗi = nền đỏ, cần lưu ý = nền cam, hợp lệ = màu thường. widget_of: khóa -> ô nhập (tk.Entry).
        Kèm dòng báo ngay DƯỚI ô (giá trị đang nhập + mức hợp lệ) để người dùng thấy ngay chỗ sai."""
        rank = {"error": 2, "warn": 1}
        level_of = {}
        items_of = {}
        for it in issues or []:
            for k in it.get("keys", ()):
                if rank.get(it.get("level"), 0) > rank.get(level_of.get(k), 0):
                    level_of[k] = it.get("level")
                items_of.setdefault(k, []).append(it)
        best = {}  # nhiều khóa dùng chung 1 ô (fast_sl_cooldown_mins) -> lấy mức nặng nhất
        for k, w in (widget_of or {}).items():
            if not isinstance(w, tk.Widget):
                continue
            lv = level_of.get(k)
            cur = best.get(id(w))
            if cur is None:
                best[id(w)] = [w, lv, list(items_of.get(k, []))]
                continue
            if rank.get(lv, 0) > rank.get(cur[1], 0):
                cur[1] = lv
            cur[2].extend(it for it in items_of.get(k, []) if it not in cur[2])
        for w, lv, its in best.values():
            try:
                if not isinstance(w, tk.Entry):
                    pass  # ô chọn / ô tích: không tô nền, chỉ hiện dòng báo dưới ô
                elif lv == "error":
                    w.config(bg=self.PARAM_ERR_BG, fg="#ffffff")
                elif lv == "warn":
                    w.config(bg=self.PARAM_WARN_BG, fg="#ffffff")
                else:
                    w.config(bg=self.PARAM_OK_BG, fg=TEXT_MAIN)
            except Exception:
                pass
            self._show_param_field_hint(w, lv, its)

    def _show_param_field_hint(self, w, level, items):
        """Dòng báo ngay dưới ô nhập sai / cần lưu ý (chỉ giao diện); ô hợp lệ thì ẩn. Không bao giờ làm hỏng giao diện."""
        try:
            hints = self.__dict__.setdefault("_param_hint_lbls", {})
            lbl = hints.get(str(w))
            if level not in ("error", "warn"):
                if lbl is not None and lbl.winfo_exists() and lbl.winfo_manager():
                    lbl.pack_forget()
                return
            row = w.master
            if row is None or row.winfo_manager() != "pack":
                return  # ô không nằm trong dòng xếp bằng pack: chỉ tô màu + báo dưới nút Lưu như cũ
            errs = [it for it in items if it.get("level") == "error"]
            shown = (errs or list(items))[:2]
            text = "\n".join(("⛔ " if it.get("level") == "error" else "⚠️ ") + str(it.get("msg", "")) for it in shown)
            if lbl is None or not lbl.winfo_exists():
                lbl = tk.Label(row.master, text="", bg=row.cget("bg"), font=("Segoe UI", 7),
                               justify=tk.LEFT, anchor="w", wraplength=280)
                hints[str(w)] = lbl
            lbl.config(text=text, fg=("#ff6b6b" if errs else "#fbbf24"))
            if not lbl.winfo_manager():
                lbl.pack(fill=tk.X, after=row, padx=row.pack_info().get("padx", 0), pady=(0, 2))
        except Exception:
            pass

    def _show_param_issue_text(self, lbl, issues, max_lines: int = 4):
        """Ghi lý do lên nhãn lbl (lỗi trước, lưu ý sau); không có vấn đề thì ẩn nhãn."""
        if lbl is None:
            return
        try:
            errs = [it for it in (issues or []) if it.get("level") == "error"]
            ordered = errs + [it for it in (issues or []) if it.get("level") != "error"]
            if not ordered:
                if lbl.winfo_manager():
                    lbl.pack_forget()
                return
            lines = [("⛔ " if it.get("level") == "error" else "⚠️ ") + str(it.get("msg", "")) for it in ordered[:max_lines]]
            if len(ordered) > max_lines:
                lines.append(f"... và {len(ordered) - max_lines} mục khác")
            lbl.config(text="\n".join(lines), fg=("#ff6b6b" if errs else "#fbbf24"))
            if not lbl.winfo_manager():
                lbl.pack(fill=tk.X, pady=(3, 0))
        except Exception:
            pass

    def _validate_menu_settings(self) -> list:
        """Kiểm tra thông số đang nhập trên Menu: tô màu ô, ghi lý do dưới nút Lưu. Trả danh sách câu báo LỖI (chặn nút Lưu)."""
        smap = self._get_settings_vars_map()
        cfg = {}
        for k, v in smap.items():
            try:
                cfg[k] = v.get()
            except Exception:
                cfg[k] = ""
        issues = validate_param_values(cfg)
        if threading.current_thread() is threading.main_thread():
            rows = self.__dict__.get("_param_rows", {})
            self._paint_param_issues(issues, {k: rows[str(v)][1] for k, v in smap.items() if str(v) in rows})
            self._show_param_issue_text(getattr(self, "param_issue_lbl", None), issues)
        return [it["msg"] for it in issues if it["level"] == "error"]

    def _add_checkbutton(self, parent, text, var, help_key=None, fg=TEXT_MAIN):
        row = tk.Frame(parent, bg=PANEL_BG)
        row.pack(fill=tk.X, pady=2)
        cb = tk.Checkbutton(
            row, text=text, variable=var, bg=PANEL_BG, fg=fg, selectcolor=BG_DARK,
            activebackground=PANEL_BG, font=("Segoe UI", 8, "bold"), anchor="w",
            command=self.save_user_settings
        )
        cb.pack(side=tk.LEFT)
        if help_key and help_key in PARAM_HELP_GUIDE:
            self._create_help_badge(row, help_key)
        self.__dict__.setdefault("_param_rows", {})[str(var)] = (row, cb)
        self.__dict__.setdefault("_param_meta", {})[str(var)] = {"type": "bool", "label": text, "help_key": help_key}

        # Ô được tích: chữ xanh lá + nền dải nhẹ để nổi bật; bỏ tích: trở về màu thường
        def _sync_cb_style(*_a):
            try:
                on = bool(var.get())
                row_bg = "#123524" if on else PANEL_BG
                # Ô bị khóa do ô cha (không phải ổ khóa) thì xám (17/12/2026)
                dep_off = str(cb.cget("state")) == tk.DISABLED and not getattr(self, "_params_locked", False)
                if dep_off:
                    row_bg = PANEL_BG
                row.config(bg=row_bg)
                cb.config(fg=(GREEN_UP if on else fg), bg=row_bg, activebackground=row_bg,
                          activeforeground=(GREEN_UP if on else fg),
                          disabledforeground=("#5b6475" if dep_off else (GREEN_UP if on else fg)))
            except Exception:
                pass

        try:
            var.trace_add("write", _sync_cb_style)
            _sync_cb_style()
        except Exception:
            pass
        return cb

    def _menu_scroll_refresh(self):
        """Cập nhật vùng cuộn menu trái theo chiều cao thật của các Mục (mở/thu Mục, đổi cỡ cửa sổ)."""
        try:
            c = self.menu_scroll_canvas
            c.configure(scrollregion=c.bbox("all"))
            if c.yview() == (0.0, 1.0):
                c.yview_moveto(0)
        except Exception:
            pass

    def _on_menu_wheel(self, event):
        """Con lăn chuột trong menu trái: cuộn menu. Trả "break" để ô chọn (combobox) không bị đổi giá trị khi lăn chuột."""
        try:
            c = self.menu_scroll_canvas
            if c.yview() != (0.0, 1.0):
                step = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
                c.yview_scroll(step * 2, "units")
        except Exception:
            pass
        return "break"

    def _menu_bind_wheel(self, widget):
        """Gắn con lăn chuột cho widget và mọi widget con (gọi 1 lần sau khi dựng xong menu)."""
        try:
            widget.bind("<MouseWheel>", self._on_menu_wheel, add="+")
            for ch in widget.winfo_children():
                self._menu_bind_wheel(ch)
        except Exception:
            pass

    def _add_labeled_entry(self, parent, label_text, default_val, show=None, entry_width=10, help_key=None,
                           pip_pk=None, pip_label=None, hint=None):
        """pip_pk (hàm trả mã hồ sơ, 11/12/2026): ô hiện/nhận số pip (nhãn pip_label), biến vẫn lưu theo giá;
        nhãn lưu cho bảng Thông số Backtest giữ label_text (đơn vị giá).
        hint (14/12/2026): cấu hình dòng chữ mờ quy đổi ra giá ngay bên dưới ô."""
        wrap = tk.Frame(parent, bg=PANEL_BG)
        wrap.pack(fill=tk.X, pady=2)
        row = tk.Frame(wrap, bg=PANEL_BG)
        row.pack(fill=tk.X)
        lbl_frame = tk.Frame(row, bg=PANEL_BG)
        lbl_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(lbl_frame, text=(pip_label if (pip_pk and pip_label) else label_text), bg=PANEL_BG, fg=TEXT_MAIN, font=("Segoe UI", 8), anchor="w").pack(side=tk.LEFT)
        if help_key and help_key in PARAM_HELP_GUIDE:
            self._create_help_badge(lbl_frame, help_key)

        var = tk.StringVar(value=default_val)
        entry = tk.Entry(
            row, textvariable=var, bg="#10141d", fg=TEXT_MAIN, insertbackground=TEXT_MAIN,
            relief=tk.FLAT, font=("Consolas", 8), show=show, width=entry_width,
            justify="center" if entry_width <= 12 else "left"
        )
        entry.pack(side=tk.RIGHT)
        _scale = (lambda: self._pip_size(pip_pk())) if pip_pk else None
        _commit = self._bind_buffered_entry(entry, var, scale=_scale)
        if pip_pk:
            self._pip_hint(wrap, var, ent=entry, pip_pk=pip_pk)
        elif hint:
            self._attach_price_hint(wrap, var, entry, hint)
        entry.bind("<FocusOut>", lambda e: (_commit(), self.save_user_settings()))
        entry.bind("<Return>", lambda e: (_commit(), self.save_user_settings()))
        self.__dict__.setdefault("_param_rows", {})[str(var)] = (wrap, entry)
        self.__dict__.setdefault("_param_meta", {})[str(var)] = {"type": "entry", "label": label_text, "help_key": help_key}
        return var

    def _style_axes(self):
        self.ax.set_facecolor("#131822")
        self.ax.yaxis.set_ticks_position("both")
        self.ax.tick_params(axis="y", labelright=True, labelleft=True, colors=TEXT_MAIN, labelsize=8)
        self.ax.tick_params(axis="x", colors=TEXT_MAIN, labelsize=8)
        for spine in self.ax.spines.values():
            spine.set_color("#2b3548")
        self.ax.grid(True, linestyle="--", alpha=0.2, color="#4a5568")

    # =========================================================================
    # HỆ THỐNG GHI LOG RA FILE (NHẬT KÝ HOẠT ĐỘNG & KIỂM TRA LỖI APP / MT5)
    # =========================================================================
    def _get_daily_log_path(self) -> str:
        date_str = datetime.now().strftime("%Y-%m-%d")
        return os.path.join(LOG_DIR, f"bot_activity_{date_str}.log")

    def _init_file_logger(self):
        """Khởi tạo thư mục lưu Log trong AppData, tự động dọn log cũ > 14 ngày và bắt mọi lỗi ngầm của Python/Tkinter."""
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            # Dọn dẹp các file log cũ quá 14 ngày hoặc cắt bớt nếu file lỗi vượt quá 5MB
            cutoff_ts = time.time() - 14 * 86400
            for fname in os.listdir(LOG_DIR):
                fpath = os.path.join(LOG_DIR, fname)
                if os.path.isfile(fpath) and fname.startswith("bot_activity_") and fname.endswith(".log"):
                    if os.path.getmtime(fpath) < cutoff_ts:
                        try:
                            os.remove(fpath)
                        except Exception:
                            pass
            if os.path.exists(ERROR_LOG_FILE) and os.path.getsize(ERROR_LOG_FILE) > 5 * 1024 * 1024:
                with open(ERROR_LOG_FILE, "rb") as f:
                    f.seek(-2 * 1024 * 1024, os.SEEK_END)
                    tail_bytes = f.read()
                with open(ERROR_LOG_FILE, "wb") as f:
                    f.write(tail_bytes)
        except Exception:
            pass

        def _tk_exception_handler(exc_type, exc_val, exc_tb):
            tb_str = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
            self._write_file_log(f"[TKINTER_ERROR] {exc_val}\n{tb_str}", is_error=True)

        def _thread_exception_handler(args):
            tb_str = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
            t_name = getattr(args.thread, "name", "BackgroundThread")
            self._write_file_log(f"[THREAD_ERROR - {t_name}] {args.exc_value}\n{tb_str}", is_error=True)

        self.root.report_callback_exception = _tk_exception_handler
        sys.excepthook = _tk_exception_handler
        threading.excepthook = _thread_exception_handler
        self._write_file_log("================================================================================")
        self._write_file_log("🚀 KHỞI ĐỘNG HỆ THỐNG SCALPING ĐA LUỒNG XAUUSD & BTCUSD (MT5 EXNESS)")

    def _write_file_log(self, text: str, is_error: bool = False):
        """Ghi nhật ký hoạt động và lỗi xuống ổ cứng an toàn đa luồng (Thread-Safe)."""
        ts_ms = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        clean_txt = str(text).rstrip("\r\n")
        log_entry = f"[{ts_ms}] {clean_txt}\n"
        try:
            with self._log_file_lock:
                os.makedirs(LOG_DIR, exist_ok=True)
                daily_path = self._get_daily_log_path()
                with open(daily_path, "a", encoding="utf-8") as f:
                    f.write(log_entry)
                if is_error:
                    with open(ERROR_LOG_FILE, "a", encoding="utf-8") as f_err:
                        f_err.write(log_entry)
        except Exception:
            pass

    def log_error(self, context: str, err: Exception = None, extra_info: str = "", show_in_ui: bool = True):
        """Ghi chi tiết lỗi của App hoặc lỗi giao tiếp MT5 (kèm Traceback & mt5.last_error) vào file app_error.log."""
        mt5_err_str = ""
        if MT5_AVAILABLE:
            try:
                with self._mt5_lock:
                    mt5_err_str = f" | MT5 last_error={mt5.last_error()}"
            except Exception:
                pass
        err_msg = f"❌ [LỖI - {context}] {err if err is not None else ''}{ (' | ' + extra_info) if extra_info else ''}{mt5_err_str}"
        tb_str = traceback.format_exc() if err is not None else ""
        full_err_log = f"{err_msg}\n{tb_str}" if (tb_str and "NoneType: None" not in tb_str) else err_msg
        self._write_file_log(full_err_log, is_error=True)
        if show_in_ui:
            ts = datetime.now().strftime("%H:%M:%S")
            self._ui_after(0, self._append_log, f"[{ts}] {err_msg}\n")

    def open_log_folder(self):
        """Mở trực tiếp thư mục chứa các file Log của App trên Windows Explorer."""
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            daily_path = self._get_daily_log_path()
            if not os.path.exists(daily_path):
                self._write_file_log("Mở thư mục kiểm tra Log.")
            if hasattr(os, "startfile"):
                os.startfile(LOG_DIR)
        except Exception as e:
            self.log_error("OPEN_LOG_FOLDER", e)

    def open_error_log_file(self):
        """Mở trực tiếp file Log lỗi (hoặc file Log hoạt động trong ngày nếu chưa có lỗi nào) bằng trình xem văn bản."""
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            target_file = ERROR_LOG_FILE if (os.path.exists(ERROR_LOG_FILE) and os.path.getsize(ERROR_LOG_FILE) > 0) else self._get_daily_log_path()
            if not os.path.exists(target_file):
                self._write_file_log("Khởi tạo file nhật ký kiểm tra.")
            if hasattr(os, "startfile"):
                os.startfile(target_file)
        except Exception as e:
            self.log_error("OPEN_ERROR_LOG", e)

    def log(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        msg_str = str(msg)
        is_err = any(k in msg_str for k in ("❌", "⚠️", "Lỗi", "từ chối", "Không đóng được", "ERROR"))
        self._write_file_log(msg_str, is_error=is_err)
        self._ui_after(0, self._append_log, line)

    def _append_log(self, line: str):
        try:
            log_widgets = list(getattr(self, "log_text_by_profile", {}).values())
            if not log_widgets and hasattr(self, "log_text"):
                log_widgets = [self.log_text]
            for w in log_widgets:
                if w is not None and w.winfo_exists():
                    w.insert("1.0", line)
                    w.delete("150.0", tk.END)
        except Exception:
            pass

    # =========================================================================
    # LUỒNG REAL-TIME 1 GIÂY: CẬP NHẬT GIÁ, ĐẾM NGƯỢC, QUẢN LÝ LỆNH, CHART LIVE
    # =========================================================================
    def _realtime_tick_loop(self):
        if getattr(self, "_app_closing", False):
            return
        # Bảo vệ Luồng Giao Diện Chính (Non-Blocking Lock): luồng nền đang giữ khóa MT5 thì bỏ qua nhịp này
        if not self._mt5_lock.acquire(blocking=False):
            if not getattr(self, "_app_closing", False):
                self.root.after(1000, self._realtime_tick_loop)
            return
        self._mt5_lock.release()
        try:
            with self._mt5_lock:
                mt5_ok = bool(MT5_AVAILABLE and (mt5.terminal_info() is not None or self._mt5_initialize()))
            if mt5_ok:
                active_pk = self.active_profile_key
                symbol = self.symbol_var.get().strip()
                tf_str = getattr(self, "chart_view_tf_by_profile", {}).get(active_pk) or self.tf_var.get().strip() or "M5"
                with self._mt5_lock:
                    mt5.symbol_select(symbol, True)
                    acc = mt5.account_info()
                    tick = mt5.symbol_info_tick(symbol)

                self.heartbeat_toggle = not self.heartbeat_toggle
                dot = "●" if self.heartbeat_toggle else "○"
                now_str = datetime.now().strftime("%H:%M:%S")
                tf_sec_map = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600}
                tf_sec = tf_sec_map.get(tf_str, 300)
                if tick is not None:
                    spread = tick.ask - tick.bid
                    rem_sec = tf_sec - (int(tick.time) % tf_sec)
                    mins, secs = divmod(rem_sec, 60)
                    self.live_clock_lbl.config(
                        text=f"{dot} {now_str} | [{active_pk}] Bid:{tick.bid:.2f} Ask:{tick.ask:.2f} (Spr:{spread:.2f}$) | Nến {tf_str}: {mins:02d}p:{secs:02d}s"
                    )

                if acc is not None:
                    algo_on = self._algo_trading_on(acc)
                    algo_str = "Algo:BẬT" if algo_on else "Algo:TẮT (bật nút Algo Trading trên MT5!)"
                    self.mt5_status_lbl.config(
                        text=f"TK: {acc.login} ({'THẬT' if getattr(acc, 'trade_mode', 0) == 2 else 'DEMO'}) | Dư: {acc.balance:.2f}$ | Eq: {acc.equity:.2f}$ | {algo_str}",
                        fg=GREEN_UP if algo_on else RED_DOWN
                    )

                # Bảng thông tin phiên: mọi lệnh đang mở của mã biểu đồ (tay + copy)
                sym_pos = self._positions_get_checked(symbol=symbol) or []
                self._update_left_quick_info(symbol, tf_str, tick, len(sym_pos),
                                             sum(float(getattr(p, "profit", 0.0) or 0.0) for p in sym_pos))
                self._sync_self_to_active_ctx()

                # Quản lý lệnh vào tay (tab LỆNH TAY, bật/tắt riêng từng mã)
                self._manual_mgr_tick()
                # Copy kèo Telegram (tab COPY KÈO)
                self._sigcopy_tick()
                # Cảnh báo giá Telegram (lệnh 'cb', 06/12/2026)
                self._pa_tick()
                # Hẹn chốt 50% theo mức giá (<ID> chot 50 <giá>, 15/12/2026): mọi lệnh tay & kèo
                self._p50_tick()

                # Vẽ biểu đồ mỗi 1 giây (không vẽ khi đang kéo biểu đồ)
                if self.realtime_chart_var.get() and self._drag_start_px is None:
                    self._refresh_realtime_chart(symbol, tf_str)
        except Exception as e:
            self.log_error("REALTIME_TICK_LOOP", e, show_in_ui=False)
        finally:
            if not getattr(self, "_app_closing", False):
                self.root.after(1000, self._realtime_tick_loop)

    def _get_closed_deals_by_range(self, symbol: str = None, start_date_str: str = None, end_date_str: str = None, use_cache: bool = True, profile_key: str = None, magic_scope: str = "ALL", store_cache: bool = True) -> list:
        """Lấy danh sách các lệnh đã đóng theo khoảng ngày (theo giờ VN GMT+7) kèm phân loại WIN / LOSS / BE+ cho Bot."""
        if not MT5_AVAILABLE:
            return []
        # 18/12/2026 (bỏ bot tự động): không lọc Magic, lấy mọi lệnh (tay, copy kèo) của mã
        target_magic = None
        sym_key = f"{symbol or '__ALL__'}_{target_magic}"
        now_mono = time.monotonic()
        vn_now = datetime.now(tz=VN_TZ)

        if not start_date_str:
            start_date_str = vn_now.strftime("%Y-%m-%d")
        if not end_date_str:
            end_date_str = start_date_str

        try:
            start_d = datetime.strptime(start_date_str.strip(), "%Y-%m-%d").date()
        except Exception:
            start_d = vn_now.date()
        try:
            end_d = datetime.strptime(end_date_str.strip(), "%Y-%m-%d").date()
        except Exception:
            end_d = start_d

        if start_d > end_d:
            start_d, end_d = end_d, start_d

        range_key = f"{sym_key}_{start_d}_{end_d}_{magic_scope}"
        if not hasattr(self, "_cached_closed_deals_map"):
            self._cached_closed_deals_map = {}
        if use_cache:
            cached = self._cached_closed_deals_map.get(range_key)
            if cached is not None and (now_mono - cached[0]) < 15.0:
                return cached[1]

        try:
            start_dt = datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0, tzinfo=VN_TZ)
            end_dt = datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, tzinfo=VN_TZ)

            query_from = datetime.fromtimestamp(int(start_dt.timestamp()) - 7200)
            query_to = datetime.fromtimestamp(int(end_dt.timestamp()) + 7200)

            with self._mt5_lock:
                deals = mt5.history_deals_get(query_from, query_to)
                all_orders = mt5.history_orders_get(query_from, query_to)

            if not deals:
                if store_cache:
                    self._cached_closed_deals_map[range_key] = (now_mono, [])
                return []

            entry_by_pos = {}
            for d in deals:
                if d.entry == mt5.DEAL_ENTRY_IN:
                    entry_by_pos[d.position_id] = d

            # Gom nhóm toàn bộ orders theo position_id trong RAM (O(1) lookup, triệt tiêu hoàn toàn lỗi N+1 IPC gây đơ app)
            first_order_by_pos = {}
            if all_orders:
                for ord_item in all_orders:
                    pid = getattr(ord_item, "position_id", 0)
                    if pid and pid not in first_order_by_pos:
                        first_order_by_pos[pid] = ord_item

            closed_items = []
            closed_deals = [
                d for d in deals
                if d.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_INOUT, getattr(mt5, "DEAL_ENTRY_OUT_BY", 3))
            ]
            closed_deals.sort(key=lambda x: x.time, reverse=True)

            for d in closed_deals:
                if symbol and symbol != "Tất cả" and d.symbol and d.symbol != symbol:
                    continue
                d_vn_dt = datetime.fromtimestamp(int(d.time), tz=VN_TZ)
                deal_date = d_vn_dt.date()
                if not (start_d <= deal_date <= end_d):
                    continue

                ed = entry_by_pos.get(d.position_id)
                orig_type = "BUY" if (ed and ed.type == mt5.DEAL_TYPE_BUY) else ("SELL" if d.type == mt5.DEAL_TYPE_BUY else "BUY")
                open_p = ed.price if ed else 0.0
                close_p = d.price
                open_t = datetime.fromtimestamp(ed.time, tz=VN_TZ).strftime("%H:%M:%S") if ed else "---"
                close_t = d_vn_dt.strftime("%H:%M:%S")
                date_close_str = d_vn_dt.strftime("%Y-%m-%d")
                dur_sec = max(0, int(d.time) - int(ed.time)) if ed else -1
                dur_str = self._format_duration(dur_sec) if ed else "---"
                net_pnl = float(d.profit + d.swap + d.commission + getattr(d, "fee", 0.0))
                cmt = str(d.comment or "").lower()
                is_sl_loss = ("[sl" in cmt or "sl" in cmt) and (net_pnl < -0.05)

                # Tính 1R và phân loại WIN (>= 1R) / BE+ (< 1R) / LOSS (< 0)
                contract_size = 100.0 if (d.symbol and "XAU" in d.symbol) else 1.0
                ord_first = first_order_by_pos.get(d.position_id)
                sl_price = ord_first.sl if ord_first is not None else 0.0
                tp_price = ord_first.tp if ord_first is not None else 0.0
                sl_dist = abs(open_p - sl_price) if (open_p > 0 and sl_price > 0) else 0.0
                one_r = (sl_dist * d.volume * contract_size) if sl_dist > 0 else (8.0 if (d.symbol and "XAU" in d.symbol) else 4.0)

                r_ratio = (net_pnl / one_r) if one_r > 0.001 else 0.0
                r_ratio_str = f"{r_ratio:+.2f}R" if abs(r_ratio) > 0.001 else "0.00R"

                # Lệnh thoát quanh hòa vốn (lỗ rất nhỏ >= -0.1R, ví dụ đã dời BE/TP về hòa rồi đóng lệch do spread)
                # được xếp BE+ (không tính là lệnh thua trong Win Rate)
                is_be_small_loss = (net_pnl < -0.05) and (one_r > 0.001) and (r_ratio >= -0.1)
                # Chạm TP mà vẫn lỗ = TP đã bị kéo xuống dưới Entry (vd Siêu Scalp đảo chiều trượt TP khi âm) -> là lệnh THUA,
                # không xếp WIN/BE+ dù lỗ nhỏ (16/12/2026, người dùng yêu cầu)
                tp_neg = ("[tp" in cmt) and (net_pnl < -0.05)
                if (net_pnl < -0.05 and not is_be_small_loss) or tp_neg:
                    category = "LOSS"
                    if "[sl" in cmt:
                        status = f"ĐÃ CẮT LỖ SL ({close_t})"
                    elif tp_neg:
                        status = f"TP ĐÃ DỜI - ĐÓNG LỖ ({close_t})"
                    else:
                        status = f"ĐÃ ĐÓNG LỖ ({close_t})"
                elif ("[tp" in cmt) or (r_ratio >= 1.0) or (net_pnl >= one_r):
                    category = "WIN"
                    if "[tp" in cmt:
                        # TP đã bị bot dời (Quy tắc 3: AI đảo chiều -> kéo TP về Entry+): giá đóng lệch xa TP gốc
                        if tp_price > 0 and open_p > 0 and abs(close_p - tp_price) > 0.15 * abs(tp_price - open_p):
                            status = f"THOÁT VỀ ENTRY+ - TP ĐÃ DỜI ({close_t})"
                        else:
                            status = f"ĐÃ CHỐT TP ({close_t})"
                    else:
                        status = f"ĐÃ CHỐT LÃI ({close_t})"
                else:
                    category = "BE+"
                    if "[sl" in cmt:
                        status = f"DỜI SL HÒA VỐN ({close_t})"
                    elif abs(net_pnl) <= 0.05:
                        status = f"HÒA VỐN ({close_t})"
                    else:
                        status = f"THOÁT BẢO TOÀN VỐN ({close_t})"
                _kr_reasons = {
                    "kr_timeall": "HẾT GIỜ GIỮ LỆNH - ĐÓNG TẤT", "kr_time": "HẾT GIỜ GIỮ LỆNH (CÓ LÃI)",
                    "kr_be": "GIÁ VỀ ENTRY - THOÁT (QUY TẮC 3)", "kr_gov": "GỠ VỐN",
                    "kr_revcut": "AI ĐẢO CHIỀU - CẮT LỖ CHỦ ĐỘNG", "kr_rev": "AI ĐẢO CHIỀU - CHỐT LÃI",
                    "kr_basket": "CHỐT LỜI CHÙM LỆNH", "kr_daily": "CHẠM GIỚI HẠN LÃI/LỖ NGÀY",
                    "kr_manual": "ĐÓNG TAY", "kr_all": "ĐÓNG TẤT CẢ (TAY)", "kr_mtp": "CHỐT LỜI LỆNH TAY (USD)",
                    "kr_cpall": "ĐÓNG HẾT / ĐÓNG-HỦY (NÚT TELEGRAM)", "kr_cphalf": "CHỐT 50% COPY KÈO (TELEGRAM)",
                    "kr_cptp1h": "CHỐT 50% TẠI TP1 (COPY KÈO)", "kr_p50px": "CHỐT 50% THEO GIÁ (TELEGRAM)",
                    "kr_ssh": "CHỐT 50% TẠI 1R (BOT 2 ĐẦU)",
                }
                for _k in sorted(_kr_reasons, key=len, reverse=True):
                    if _k in cmt:
                        status = f"{_kr_reasons[_k]} ({close_t})"
                        break

                if not hasattr(self, "_closed_deals_by_ticket"):
                    self._closed_deals_by_ticket = {}

                cd_item = {
                    "ticket": d.position_id,
                    "date": date_close_str,
                    "open_ts": int(ed.time) if ed else int(d.time),
                    "open_time": open_t,
                    "close_time": close_t,
                    "close_ts": int(d.time),
                    "time_display": f"{open_t} → {close_t}",
                    "duration": dur_str,
                    "duration_sec": dur_sec,
                    "is_sl_loss": is_sl_loss,
                    "symbol": d.symbol,
                    "type": orig_type,
                    "volume": d.volume,
                    "open_price": open_p,
                    "close_price": close_p,
                    "sl": sl_price,
                    "tp": tp_price,
                    "net_pnl": net_pnl,
                    "one_r": one_r,
                    "r_ratio": r_ratio,
                    "r_ratio_str": r_ratio_str,
                    "category": category,
                    "status": status,
                }
                closed_items.append(cd_item)
                self._closed_deals_by_ticket[int(d.position_id)] = cd_item

            # store_cache=False (Telegram đọc nhanh): không ghi bộ đệm dùng chung -> luật SL nhanh/chuỗi thua giữ nguyên thời điểm
            if store_cache:
                self._cached_closed_deals_map[range_key] = (now_mono, closed_items)
            return closed_items
        except Exception as e:
            self.log_error("GET_CLOSED_DEALS", e, show_in_ui=False)
            return []

    def _get_closed_deal_info(self, ticket: int, symbol: str = None) -> dict:
        """Lấy thông tin chi tiết của một lệnh đã đóng theo mã ticket để hiển thị soi nến trên biểu đồ."""
        if not hasattr(self, "_closed_deals_by_ticket"):
            self._closed_deals_by_ticket = {}
        try:
            t_int = int(ticket)
        except (ValueError, TypeError):
            return None

        cd = self._closed_deals_by_ticket.get(t_int)
        if cd is not None:
            return cd

        # 1. Quét tìm trong danh sách hôm nay
        today_deals = self._get_today_closed_deals(symbol=symbol)
        for d in today_deals:
            if int(d.get("ticket", 0)) == t_int:
                self._closed_deals_by_ticket[t_int] = d
                return d

        # 2. Fallback: Truy vấn trực tiếp từ MT5 trong 7 ngày gần nhất nếu là lệnh cũ
        if MT5_AVAILABLE:
            try:
                now_ts = int(time.time())
                start_q = datetime.fromtimestamp(now_ts - 86400 * 7)
                end_q = datetime.fromtimestamp(now_ts + 86400)
                with self._mt5_lock:
                    d_list = mt5.history_deals_get(start_q, end_q, position=t_int)
                    o_list = mt5.history_orders_get(start_q, end_q, position=t_int)
                if d_list:
                    ed = next((x for x in d_list if x.entry == mt5.DEAL_ENTRY_IN), None)
                    xd = next((x for x in d_list if x.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_INOUT, getattr(mt5, "DEAL_ENTRY_OUT_BY", 3))), None)
                    if ed and xd:
                        orig_type = "BUY" if ed.type == mt5.DEAL_TYPE_BUY else "SELL"
                        first_ord = o_list[0] if o_list else None
                        sl_p = float(first_ord.sl) if first_ord else 0.0
                        tp_p = float(first_ord.tp) if first_ord else 0.0
                        net_p = float(xd.profit + xd.swap + xd.commission + getattr(xd, "fee", 0.0))
                        cmt = str(xd.comment or "").lower()
                        d_vn_dt = datetime.fromtimestamp(int(xd.time), tz=VN_TZ)
                        close_t = d_vn_dt.strftime("%H:%M:%S")
                        open_t = datetime.fromtimestamp(ed.time, tz=VN_TZ).strftime("%H:%M:%S")
                        dur_sec = max(0, int(xd.time) - int(ed.time))
                        status = "ĐÃ CẮT LỖ SL" if "[sl" in cmt else ("ĐÃ CHỐT TP" if "[tp" in cmt else ("LÃI" if net_p > 0 else "LỖ"))
                        cd = {
                            "ticket": t_int,
                            "date": d_vn_dt.strftime("%Y-%m-%d"),
                            "open_ts": int(ed.time),
                            "close_ts": int(xd.time),
                            "open_time": open_t,
                            "close_time": close_t,
                            "time_display": f"{open_t} → {close_t}",
                            "duration": self._format_duration(dur_sec),
                            "duration_sec": dur_sec,
                            "symbol": ed.symbol,
                            "type": orig_type,
                            "volume": float(ed.volume),
                            "open_price": float(ed.price),
                            "close_price": float(xd.price),
                            "sl": sl_p,
                            "tp": tp_p,
                            "net_pnl": net_p,
                            "status": f"{status} ({close_t})",
                        }
                        self._closed_deals_by_ticket[t_int] = cd
                        return cd
            except Exception:
                pass
        return None

    def _get_today_closed_deals(self, symbol: str = None, profile_key: str = None, magic_scope: str = "ALL") -> list:
        """Lấy danh sách các lệnh đã đóng hôm nay (theo giờ VN GMT+7) cho Bot."""
        today_s = datetime.now(tz=VN_TZ).strftime("%Y-%m-%d")
        return self._get_closed_deals_by_range(symbol=symbol, start_date_str=today_s, end_date_str=today_s, use_cache=True, profile_key=profile_key, magic_scope=magic_scope)

    @staticmethod
    def _cfg_flag(cfg: dict, key: str) -> bool:
        """Đọc ô tích cấu hình (bool hoặc chuỗi 'True'/'1' từ file/--set); thiếu khóa = TẮT."""
        return str(cfg.get(key, False)).strip().lower() in ("1", "true", "yes", "on")

    def _positions_get_checked(self, **kwargs):
        """
        Gọi mt5.positions_get(**kwargs) an toàn trong self._mt5_lock:
        - Nếu kết quả không None: trả về list(kết quả).
        - Nếu kết quả là None: gọi mt5.last_error().
          + Nếu err[0] == 1 (TRADE_RETCODE_DONE / Success): coi là danh sách rỗng và trả [].
          + Nếu err[0] != 1: trả về None (lỗi MT5 thực sự) và ghi log cảnh báo kèm mã lỗi.
        """
        if not MT5_AVAILABLE:
            return []
        try:
            with self._mt5_lock:
                res = mt5.positions_get(**kwargs)
                if res is not None:
                    return list(res)
                err = mt5.last_error()
                # err là tuple (code, description)
                err_code = err[0] if (isinstance(err, (tuple, list)) and len(err) > 0) else None
                if err_code == 1:
                    return []
                self._write_file_log(
                    f"[POSITIONS_GET_ERROR] mt5.positions_get({kwargs}) trả None với last_error={err}",
                    is_error=True
                )
                return None
        except Exception as e:
            self._write_file_log(f"[POSITIONS_GET_EX] mt5.positions_get({kwargs}) ngoại lệ: {e}", is_error=True)
            return None

    # Chế độ LỆNH ẢO (01/12/2026): magic ảo = 900000000 + (magic thật % 100000000), chỉ dùng cho lệnh ảo
    PAPER_MAGIC_BASE = 900_000_000

    def _resolve_position_magic(self, pid: int, entry_by_pos: dict = None):
        """
        Xác định Magic Number ban đầu của một Position ID (ticket):
        1. Tra trong bộ nhớ đệm self._cached_pid_magic (bao gồm cả magic = 0 của lệnh tay).
        2. Nếu đang trong thời gian backoff (30s) do truy vấn trước thất bại -> trả None ngay.
        3. Tra trong entry_by_pos nếu có deal DEAL_ENTRY_IN trong mảng deals đang xét.
        4. Tra MT5 qua mt5.history_deals_get(position=pid). Nếu lỗi (None/exception) -> backoff 30s và trả None.
        """
        if not pid:
            return 0
        if not hasattr(self, "_cached_pid_magic"):
            self._cached_pid_magic = {}
        if not hasattr(self, "_pid_magic_backoff"):
            self._pid_magic_backoff = {}

        if pid in self._cached_pid_magic:
            return self._cached_pid_magic[pid]  # trả cả 0 (lệnh tay đã xác nhận)

        # Backoff: không gọi lại MT5 cho pid đã thất bại trong 30s
        backoff_until = self._pid_magic_backoff.get(pid, 0.0)
        if time.monotonic() < backoff_until:
            return None  # Chưa xác định được

        # Tra entry_by_pos trong RAM trước
        if entry_by_pos and pid in entry_by_pos:
            m = getattr(entry_by_pos[pid], "magic", None)
            if m is not None:
                m_int = int(m)
                self._cached_pid_magic[pid] = m_int
                return m_int

        # Gọi MT5
        if MT5_AVAILABLE:
            try:
                with self._mt5_lock:
                    p_deals = mt5.history_deals_get(position=pid)
                if p_deals is None:
                    self._pid_magic_backoff[pid] = time.monotonic() + 30.0
                    if not hasattr(self, "_logged_magic_fail_pids"):
                        self._logged_magic_fail_pids = set()
                    if pid not in self._logged_magic_fail_pids:
                        self._write_file_log(f"[RESOLVE_MAGIC] history_deals_get(position={pid}) trả None -> Backoff 30s.", is_error=True)
                        self._logged_magic_fail_pids.add(pid)
                    return None
                deal_in_code = getattr(mt5, "DEAL_ENTRY_IN", 0)
                for pd in p_deals:
                    if getattr(pd, "entry", None) == deal_in_code:
                        m_int = int(getattr(pd, "magic", 0) or 0)
                        self._cached_pid_magic[pid] = m_int  # cache cả 0 (lệnh tay)
                        return m_int
                # Không tìm thấy DEAL_ENTRY_IN trong lịch sử deals của position
                self._pid_magic_backoff[pid] = time.monotonic() + 30.0
                return None
            except Exception as ex:
                self._pid_magic_backoff[pid] = time.monotonic() + 30.0
                self._write_file_log(f"[RESOLVE_MAGIC] Exception cho pid={pid}: {ex}", is_error=True)
                return None
        return None

    def _get_supported_filling_modes(self, sym_info) -> list:
        """Trả về danh sách các kiểu khớp lệnh (Filling Mode) theo thứ tự ưu tiên mà mã giao dịch trên MT5 hỗ trợ."""
        modes = []
        if sym_info is not None:
            fm = getattr(sym_info, "filling_mode", 0) or 0
            # Bitmask chuẩn của MT5: 1 = FOK, 2 = IOC
            if fm & 2:
                modes.append(mt5.ORDER_FILLING_IOC)
            if fm & 1:
                modes.append(mt5.ORDER_FILLING_FOK)
        for fallback_m in (mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_FOK, getattr(mt5, "ORDER_FILLING_RETURN", 2)):
            if fallback_m not in modes:
                modes.append(fallback_m)
        return modes

    def _send_mt5_order_with_retry(self, request: dict, symbol: str, context_tag: str = "ORDER", max_retries: int = 3) -> tuple:
        """
        Gửi lệnh giao dịch MT5 (Mở lệnh / Đóng lệnh / Sửa SL-TP) an toàn tuyệt đối khi Scalping 2 mã cùng lúc:
        1. Khóa tuần tự qua self._mt5_lock + khoảng đệm 55ms giữa 2 lệnh để không bao giờ bị lỗi Trade Context Busy (10007).
        2. Tự động thử lại tối đa 3 lần (kèm cập nhật giá Bid/Ask mới nhất sau 85ms) nếu sàn báo Requote / Price Changed / Busy.
        3. Chống mở lệnh đúp khi gặp TIMEOUT / CONNECTION / None: kiểm tra positions_get xem lệnh đã mở chưa, không gửi lại bừa bãi.
        4. Ghi nhật ký chi tiết vào file log khi có bất kỳ từ chối nào từ MT5.
        """
        if not MT5_AVAILABLE:
            return False, None, "Chưa cài đặt thư viện MetaTrader5"

        is_deal = (request.get("action") == getattr(mt5, "TRADE_ACTION_DEAL", 1))
        is_new_order = is_deal and ("position" not in request)
        is_close_order = is_deal and ("position" in request)
        close_pos_ticket = request.get("position") if is_close_order else None
        # Đặt lệnh CHỜ mới (16/12/2026): gặp TIMEOUT / CONNECTION / None cũng KHÔNG gửi lại (như lệnh mở mới), tra orders_get
        # xem lệnh chờ đã lên sàn chưa; trước đây bị gửi lại -> có thể ra 2 lệnh chờ, 1 lệnh bot không theo dõi
        is_new_pending = (request.get("action") == getattr(mt5, "TRADE_ACTION_PENDING", 5))

        # Mã lỗi có thể thử lại an toàn
        safe_retry_codes = {
            getattr(mt5, "TRADE_RETCODE_REQUOTE", 10004),
            getattr(mt5, "TRADE_RETCODE_BUSY", 10007),
            getattr(mt5, "TRADE_RETCODE_PRICE_CHANGED", 10020),
            getattr(mt5, "TRADE_RETCODE_PRICE_OFF", 10021),
        }
        network_uncertain_codes = {
            getattr(mt5, "TRADE_RETCODE_TIMEOUT", 10012),
            getattr(mt5, "TRADE_RETCODE_CONNECTION", 10031),
        }

        invalid_fill_code = getattr(mt5, "TRADE_RETCODE_INVALID_FILL", 10030)
        done_codes = {
            getattr(mt5, "TRADE_RETCODE_DONE", 10009),
            getattr(mt5, "TRADE_RETCODE_DONE_PARTIAL", 10010),
            getattr(mt5, "TRADE_RETCODE_PLACED", 10008),
            getattr(mt5, "TRADE_RETCODE_NO_CHANGES", 10025),
        }

        with self._mt5_lock:
            # Khoảng đệm an toàn 55ms giữa 2 lệnh liên tiếp bắn vào MT5; lệnh SỬA SL/TP không chờ (17/12/2026, người dùng muốn
            # trễ thấp nhất khi scalp M1: order_send chạy tuần tự trong khóa nên sửa SL ngay sau lệnh khác không bị Busy)
            elapsed = time.monotonic() - self._last_mt5_order_mono
            if 0.0 <= elapsed < 0.055 and request.get("action") != getattr(mt5, "TRADE_ACTION_SLTP", 6):
                time.sleep(0.055 - elapsed)

            sym_info = mt5.symbol_info(symbol) if symbol else None
            digits = sym_info.digits if sym_info is not None else 2
            filling_modes = self._get_supported_filling_modes(sym_info) if is_deal else [request.get("type_filling", 0)]

            # Lưu danh sách ticket đang tồn tại trước khi gửi lệnh mới (để kiểm tra dup sau timeout)
            snapshot_ok = True
            if is_new_order and symbol:
                _before_raw = self._positions_get_checked(symbol=symbol)
                if _before_raw is None:
                    snapshot_ok = False
                    before_tickets = set()
                else:
                    before_tickets = {p.ticket for p in _before_raw}
            else:
                before_tickets = set()
            before_orders = None  # ticket lệnh chờ có sẵn (None = không đọc được, không tra lại được sau timeout)
            if is_new_pending and symbol:
                try:
                    _bo = mt5.orders_get(symbol=symbol)
                    if _bo is not None:
                        before_orders = {int(o.ticket) for o in _bo}
                    else:
                        _e = mt5.last_error()
                        before_orders = set() if (isinstance(_e, tuple) and _e and _e[0] == 1) else None
                except Exception:
                    before_orders = None

            last_res = None
            for attempt in range(1, max_retries + 1):
                # Với lệnh đóng vị thế: trước mỗi lần retry, kiểm tra position còn tồn tại hay đã đóng xong rồi
                if is_close_order and close_pos_ticket:
                    chk_p = self._positions_get_checked(ticket=int(close_pos_ticket))
                    if chk_p is not None and len(chk_p) == 0:
                        self._write_file_log(
                            f"[MT5_RETRY_OK - {context_tag}] Lệnh #{close_pos_ticket} không còn tồn tại trên MT5 (đã đóng thành công trước đó)."
                        )
                        return True, last_res, ""
                    # Nếu chk_p is None (lỗi MT5): KHÔNG trả thành công, tiếp tục retry bình thường

                if attempt > 1:
                    time.sleep(0.085)
                    if symbol and is_deal:
                        mt5.symbol_select(symbol, True)
                        fresh_tick = mt5.symbol_info_tick(symbol)
                        if fresh_tick is not None and fresh_tick.ask > 0 and fresh_tick.bid > 0:
                            is_buy_ord = (request.get("type") == getattr(mt5, "ORDER_TYPE_BUY", 0))
                            request["price"] = round(fresh_tick.ask if is_buy_ord else fresh_tick.bid, digits)

                for fill_m in filling_modes:
                    req_try = dict(request)
                    if is_deal:
                        req_try["type_filling"] = fill_m
                    res = mt5.order_send(req_try)
                    self._last_mt5_order_mono = time.monotonic()
                    last_res = res

                    if res is not None and res.retcode in done_codes:
                        if attempt > 1:
                            self._write_file_log(
                                f"[MT5_RETRY_OK - {context_tag}] Thành công ở lần thử {attempt}/{max_retries} ({symbol}, ticket={getattr(res, 'order', 0)})"
                            )
                        return True, res, ""

                    if res is not None and res.retcode == invalid_fill_code:
                        continue
                    break

                rc = getattr(last_res, "retcode", None)
                cmt = getattr(last_res, "comment", "")

                # Xử lý trường hợp mở lệnh mới gặp TIMEOUT, CONNECTION hoặc res is None
                if is_new_order and (last_res is None or rc in network_uncertain_codes):
                    self._write_file_log(
                        f"[MT5_ORDER_UNCERTAIN - {context_tag}] Gặp sự cố mạng/timeout ({symbol}, code={rc}, cmt={cmt}) -> Kiểm tra danh sách positions tránh mở lệnh đúp...",
                        is_error=True
                    )
                    time.sleep(0.15)
                    if not snapshot_ok:
                        self._write_file_log(
                            f"[MT5_ORDER_FAILED - {context_tag}] Không thể xác minh do chụp before_tickets thất bại (snapshot_ok=False) -> Trả thất bại an toàn, không gửi lại.",
                            is_error=True
                        )
                        break

                    _pos_after = self._positions_get_checked(symbol=symbol)
                    if _pos_after is None:
                        self._write_file_log(f"[MT5_ORDER_FAILED - {context_tag}] MT5 trả None khi kiểm tra positions sau timeout -> Trả thất bại an toàn.", is_error=True)
                        break
                    matched_pos = None
                    for p in _pos_after:
                        if (getattr(p, "magic", 0) == request.get("magic") and
                            getattr(p, "type", None) == request.get("type") and
                            abs(float(getattr(p, "volume", 0.0)) - float(request.get("volume", 0.0))) < 1e-4 and
                            p.ticket not in before_tickets):
                            matched_pos = p
                            break
                    if matched_pos is not None:
                        self._write_file_log(
                            f"[MT5_ORDER_DEDUP - {context_tag}] Phát hiện lệnh mở mới ticket={matched_pos.ticket} sau timeout -> Coi là thành công."
                        )
                        recovered_res = types.SimpleNamespace(
                            retcode=10009,
                            order=matched_pos.ticket,
                            deal=0,
                            price=getattr(matched_pos, "price_open", 0.0),
                            comment="recovered"
                        )
                        return True, recovered_res, ""
                    # Nếu không tìm thấy position mới -> Trả thất bại, KHÔNG gửi lại để tránh đúp lệnh
                    self._write_file_log(
                        f"[MT5_ORDER_FAILED - {context_tag}] Không tìm thấy lệnh mở mới sau timeout ({symbol}, code={rc}) -> Trả về thất bại an toàn, không gửi lại.",
                        is_error=True
                    )
                    break

                if is_new_pending and (last_res is None or rc in network_uncertain_codes):
                    time.sleep(0.15)
                    found_o = None
                    try:
                        if before_orders is not None:
                            r_px = float(request.get("price", 0.0) or 0.0)
                            for o in (mt5.orders_get(symbol=symbol) or []):
                                o_vol = float(getattr(o, "volume_initial", 0.0) or getattr(o, "volume_current", 0.0) or 0.0)
                                if (int(o.ticket) not in before_orders and getattr(o, "magic", None) == request.get("magic")
                                        and getattr(o, "type", None) == request.get("type")
                                        and abs(o_vol - float(request.get("volume", 0.0) or 0.0)) < 1e-4
                                        and abs(float(getattr(o, "price_open", 0.0) or 0.0) - r_px) <= 1.5 * (10 ** -digits)):
                                    found_o = o
                                    break
                    except Exception:
                        found_o = None
                    if found_o is not None:
                        self._write_file_log(
                            f"[MT5_ORDER_DEDUP - {context_tag}] Lệnh chờ #{found_o.ticket} đã lên sàn dù gặp sự cố mạng ({symbol}, code={rc}) -> coi là thành công."
                        )
                        return True, types.SimpleNamespace(retcode=10008, order=int(found_o.ticket), deal=0,
                                                           price=float(getattr(found_o, "price_open", 0.0) or 0.0),
                                                           comment="recovered"), ""
                    self._write_file_log(
                        f"[MT5_ORDER_FAILED - {context_tag}] Đặt lệnh chờ gặp sự cố mạng ({symbol}, code={rc}), không thấy lệnh chờ mới "
                        f"-> trả thất bại, KHÔNG gửi lại (tránh đặt đúp). Nếu MT5 vẫn hiện lệnh chờ lạ, hãy tự hủy.",
                        is_error=True
                    )
                    break

                # Lệnh mở mới hoặc đóng/sửa chỉ retry khi gặp safe_retry_codes (REQUOTE, BUSY, PRICE_CHANGED, PRICE_OFF)
                # Với lệnh đóng hoặc sửa, nếu gặp TIMEOUT/CONNECTION thì cũng cho phép retry
                can_retry_code = (rc in safe_retry_codes) or ((not is_new_order) and (rc in network_uncertain_codes or last_res is None))
                if attempt < max_retries and can_retry_code:
                    self._write_file_log(
                        f"[MT5_RETRY {attempt}/{max_retries} - {context_tag}] Sàn bận/nhảy giá ({symbol}, code={rc}, comment={cmt}) -> Lấy giá mới thử lại...",
                        is_error=True
                    )
                    continue
                break

            code_str = str(getattr(last_res, "retcode", "None"))
            comment_str = str(getattr(last_res, "comment", ""))

            # Phân loại trạng thái thị trường đóng phiên / nghỉ giao phiên của sàn (10017: Market closed / Session closed)
            ret_val = getattr(last_res, "retcode", None)
            is_session_closed = (
                ret_val == getattr(mt5, "TRADE_RETCODE_MARKET_CLOSED", 10017)
                or "session closed" in comment_str.lower()
                or "market closed" in comment_str.lower()
            )

            if is_session_closed:
                self._write_file_log(
                    f"[THÔNG BÁO - {context_tag}] {symbol}: Thị trường đang nghỉ giao phiên ({comment_str}) -> Lệnh được MT5 bảo vệ an toàn bởi SL/TP và bot sẽ tự động xử lý tiếp khi mở phiên."
                )
                return False, last_res, f"Thị trường đang đóng phiên ({comment_str})"

            self.log_error(
                context_tag,
                extra_info=f"symbol={symbol} | retcode={code_str} | comment={comment_str} | request={request}",
                show_in_ui=False
            )
            return False, last_res, f"Mã lỗi: {code_str} - {comment_str}"

    PB_DIAG_INTERVAL_SEC = 10.0   # log chẩn đoán canh vùng: tối đa 1 lần / 10 giây / (profile, cổng)
    PB_HEARTBEAT_SEC = 60.0       # nhịp "đang canh" khi có pending

    def _update_left_quick_info(self, symbol, tf_str, tick, pos_count, total_profit):
        """Bảng THÔNG TIN PHIÊN ở menu trái (18/12/2026: bỏ phần AI / bot tự động). pos_count / total_profit = mọi lệnh của mã."""
        bid_str = f"{tick.bid:.2f}" if tick else "---"
        ask_str = f"{tick.ask:.2f}" if tick else "---"
        spr_str = f"{(tick.ask - tick.bid):.2f}$" if tick else "---"
        if tick:
            try:
                _sp_live = max(float(tick.ask - tick.bid), 0.0)
                _pk_sp = self.active_profile_key
                _sp_map = self.__dict__.setdefault("_zone_spread", {})
                _prev_sp = float(_sp_map.get(_pk_sp, 0.0) or 0.0)
                _sp_map[_pk_sp] = _sp_live
                _now_sp = time.time()
                if getattr(self, "left_menu_visible", False) and (
                    abs(_sp_live - _prev_sp) >= 0.01 or (_now_sp - float(self.__dict__.get("_hint_sp_ts", 0.0))) >= 5.0
                ):
                    self.__dict__["_hint_sp_ts"] = _now_sp
                    self._refresh_all_price_hints()
            except Exception:
                pass
        lic_txt = "---"
        if hasattr(self, "lic_mgr") and self.lic_mgr is not None:
            st = self.lic_mgr.check_status()
            lic_txt = st.get("badge_text", "").replace("[", "").replace("]", "").strip()
            self._update_license_badge_ui()
        info_txt = (
            f"• Biểu đồ      : {self.active_profile_key} ({symbol} - {tf_str})\n"
            f"• Bid / Ask    : {bid_str} / {ask_str} ({spr_str})\n"
            f"• Lệnh đang mở : {pos_count} lệnh ({total_profit:+.2f}$)\n"
            f"• Bản quyền    : {lic_txt}"
        )
        self.quick_info_lbl.config(text=info_txt)

    INITIAL_R_STALE_SEC = 30.0  # ticket vắng mặt liên tục từng này giây trong danh sách lệnh mở thì mới bị dọn khỏi cache

    def _is_pos_at_be(self, pos, eps_eq: float = None) -> bool:
        """
        Kiểm tra xem một vị thế đã được dời SL về Hòa Vốn (BE) hoặc Trailing có lãi hay chưa.
        Lệnh đã dời BE được tính là Risk-Free (hoàn toàn không còn rủi ro thua lỗ vốn ban đầu),
        do đó sẽ được LOẠI BỎ KHỎI BỘ ĐẾM SỐ LỆNH TỐI ĐA (max_pos) khi xét điều kiện nhồi lệnh.
        """
        if pos is None or getattr(pos, "sl", 0.0) <= 0.0:
            return False
        if eps_eq is None:
            eps_eq = self._get_symbol_tolerances(getattr(pos, "symbol", "")).get("eps_equal", 0.05)
        is_buy = (pos.type == getattr(mt5, "POSITION_TYPE_BUY", 0))
        if is_buy:
            return pos.sl >= (pos.price_open - eps_eq)
        else:
            return pos.sl <= (pos.price_open + eps_eq)

    # ── Tab LỆNH TAY: quản lý lệnh vào tay, bật/tắt RIÊNG từng mã Vàng / BTC (người dùng yêu cầu 29/11/2026) ──
    # Cài đặt không thuộc hồ sơ tab XAUUSD/BTCUSD: lưu khóa "manual_mgr" = {"XAUUSD": {...}, "BTCUSD": {...}} trong
    # user_settings.json, không xuất/nhập theo tab, không có trong Backtest (phát lại không có lệnh tay).
    # Chạy mỗi giây trong _realtime_tick_loop, kể cả khi bot đang dừng. Mã theo dõi = mã của tab XAUUSD / BTCUSD.
    MANUAL_MGR_DEFAULTS = {
        # Vàng (người dùng yêu cầu 04/12/2026; BTC + Dầu 06/12): mức kích hoạt dời BE tính theo GIÁ (lãi 3 giá thì dời), lưu khóa "be_price";
        # ô "trigger_r" cũ (đơn vị R) không chuyển sang (khác đơn vị)
        "XAUUSD": {"enabled": False, "trigger_r": "3", "be_plus": "0.2", "sl_usd": "0", "tp_usd": "0", "trig_unit": "price",
                   "trail_usd": "0", "cover": False, "own_only": True, "pip": "0.1"},
        "BTCUSD": {"enabled": False, "trigger_r": "100", "be_plus": "5.0", "sl_usd": "0", "tp_usd": "0", "trig_unit": "price",
                   "trail_usd": "0", "cover": False, "own_only": True, "pip": "1"},
        # Dầu (người dùng yêu cầu 02/12/2026): chỉ quản lý lệnh tay; mã gõ ở ô "symbol" (không có tab hồ sơ)
        "USOIL": {"enabled": False, "trigger_r": "0.1", "be_plus": "0.02", "sl_usd": "0", "tp_usd": "0", "symbol": "USOILm", "trail_usd": "0", "cover": False, "own_only": True,
                  "trig_unit": "price", "pip": "0.01"},
    }
    # 30/11: SL tự đặt đổi từ số giá ("auto_sl", v1.3.56) sang số USD ("sl_usd"); khóa cũ không chuyển (khác đơn vị).
    MANUAL_MGR_NAMES = {"XAUUSD": "Vàng", "BTCUSD": "BTC", "USOIL": "Dầu"}
    # Mức báo Telegram lệnh tay (người dùng yêu cầu 06/12/2026: tin dày đặc): mặc định chỉ báo khi lệnh đóng
    MANUAL_NOTIFY_MODES = ("Chỉ báo đóng lệnh", "Báo tất cả", "Tắt")
    MANUAL_NOTIFY_CODES = {"Chỉ báo đóng lệnh": "close", "Báo tất cả": "all", "Tắt": "off"}

    def _mm_trig_price(self, pk: str) -> bool:
        """True: mức kích hoạt dời BE lệnh tay của mã này tính theo GIÁ (Vàng, 04/12/2026); False: theo R."""
        return self.MANUAL_MGR_DEFAULTS.get(pk, {}).get("trig_unit") == "price"

    def _mm_trig_key(self, pk: str) -> str:
        """Khóa lưu mức kích hoạt trong user_settings.json (khác khóa khi khác đơn vị, để không đọc nhầm số R cũ)."""
        return "be_price" if self._mm_trig_price(pk) else "trigger_r"

    def _mm_trig_text(self, pk: str, trig: float) -> str:
        return self._pip_txt(pk, trig) if self._mm_trig_price(pk) else f"{trig:g}R"

    @staticmethod
    def _num_txt(x: float) -> str:
        """Số gọn để hiện trên ô (bỏ số 0 thừa, làm tròn 6 chữ số lẻ): 3.0000000004 -> '3'."""
        t = f"{round(float(x), 6):.6f}".rstrip("0").rstrip(".")
        return "0" if t in ("", "-0") else t

    def _pip_size(self, pk: str) -> float:
        """1 pip = bao nhiêu giá của mã pk (ô '1 pip = ? giá' Mục 3, người dùng yêu cầu 11/12/2026: ô Mục 3/4 gõ theo pip).
        Luồng giao diện đọc ô và ghi bản chụp; luồng nền đọc bản chụp. Ô sai -> giá trị đúng gần nhất / mặc định."""
        snap = self.__dict__.setdefault("_pip_snap", {})
        if threading.current_thread() is threading.main_thread():
            try:
                x = float(str(self.manual_mgr_vars[pk]["pip"].get()).strip().replace(",", "."))
                if x > 0:
                    snap[pk] = x
            except Exception:
                pass
        x = snap.get(pk)
        if x:
            return x
        try:
            return float(self.MANUAL_MGR_DEFAULTS.get(pk, {}).get("pip", "0.1"))
        except (TypeError, ValueError):
            return 0.1

    def _pip_txt(self, pk: str, price: float) -> str:
        """'30 pip (3 giá)' cho tin nhắn / nhật ký."""
        return f"{self._num_txt(price / self._pip_size(pk))} pip ({self._num_txt(price)} giá)"

    _HINT_UPL_FALLBACK = {"XAUUSD": 100.0, "BTCUSD": 1.0, "USOIL": 1000.0}

    @classmethod
    def _hint_num(cls, x: float) -> str:
        """Định dạng số gọn cho chữ mờ quy đổi giá (tránh dài quá nhiều chữ số lẻ)."""
        ax = abs(float(x))
        nd = 2 if ax >= 10 else (3 if ax >= 0.1 else 4)
        t = f"{round(float(x), nd):.{nd}f}".rstrip("0").rstrip(".")
        return "0" if t in ("", "-0") else t

    @staticmethod
    def _parse_hint_float(raw) -> float:
        try:
            s = str(raw).strip().replace(",", ".")
            if not s:
                return None
            return float(s)
        except Exception:
            return None

    def _bind_hint_dep(self, var, clear_upl: bool = False):
        """Khi ô phụ thuộc (lot, symbol, max_sl_price...) đổi (kể cả đang gõ) -> cập nhật lại toàn bộ chữ mờ quy đổi."""
        def _cb(*_a):
            if clear_upl:
                self.__dict__.get("_hint_upl_cache", {}).clear()
            self._refresh_all_price_hints()
        try:
            var.trace_add("write", _cb)
        except Exception:
            pass
        try:
            pair = self.__dict__.get("_param_rows", {}).get(str(var))
            buf = getattr(pair[1], "_kr_buf", None) if pair is not None else None
            if buf is not None:
                buf.trace_add("write", _cb)
        except Exception:
            pass

    def _hint_usd_per_price_lot(self, pk: str, symbol: str = "") -> float:
        """Số đơn vị tiền tài khoản (USD hoặc USC) trên 1.0 giá cho 1.0 lot.
        Ưu tiên đọc trực tiếp từ MT5 (trade_tick_value_loss / trade_tick_size, cache 30s) để khớp 100% sàn & TK Cent/USD."""
        sym = str(symbol or "").strip()
        pk_u = str(pk or "XAUUSD").upper()
        cache = self.__dict__.setdefault("_hint_upl_cache", {})
        now = time.time()
        ck = (sym or pk_u).upper()
        cached = cache.get(ck)
        if cached and (now - cached[1]) < 30.0:
            return cached[0]
        if MT5_AVAILABLE and getattr(self, "_mt5_lock", None) is not None and sym and self.__dict__.get("_mt5_connected_hint", False):
            try:
                with self._mt5_lock:
                    info = mt5.symbol_info(sym)
                    if info is None:
                        try:
                            mt5.symbol_select(sym, True)
                            info = mt5.symbol_info(sym)
                        except Exception:
                            info = None
                if info is not None:
                    t_size = float(getattr(info, "trade_tick_size", 0.0) or 0.0)
                    t_val = float(getattr(info, "trade_tick_value_loss", 0.0) or 0.0) or float(getattr(info, "trade_tick_value", 0.0) or 0.0)
                    if t_size > 0 and t_val > 0:
                        upl = t_val / t_size
                        cache[ck] = (upl, now)
                        return upl
            except Exception:
                pass
        # Dự phòng theo chuẩn Exness (cả TK Standard m và Cent c đều cùng tỷ lệ đơn vị tài khoản / giá / lot)
        u_sym = sym.upper()
        if "BTC" in u_sym or pk_u == "BTCUSD":
            return self._HINT_UPL_FALLBACK["BTCUSD"]
        if "OIL" in u_sym or "WTI" in u_sym or pk_u == "USOIL":
            return self._HINT_UPL_FALLBACK["USOIL"]
        return self._HINT_UPL_FALLBACK.get(pk_u, 100.0)

    def _hint_profile_lot(self, pk: str) -> float:
        """Lot tham khảo để quy đổi USD ra giá trong chữ gợi ý (18/12/2026: không còn ô Lot của bot -> 0.01)."""
        return 0.01

    def _format_price_hint_text(self, mode: str, raw_val, pk: str = "XAUUSD", **kw) -> str:
        """Tạo dòng chữ mờ quy đổi ra GIÁ cho mọi loại đơn vị (pip, USD/$, R, x ATR, k*Spread, Giá)."""
        val = self._parse_hint_float(raw_val)
        if val is None:
            return ""
        pk_str = pk() if callable(pk) else str(pk or "XAUUSD")
        if mode == "pip":
            return f"={self._num_txt(val)} giá"
        if mode == "usd":
            if abs(val) == 0:
                return "=0 giá (Tắt)" if kw.get("zero_off", True) else "=0 giá"
            sym_fn = kw.get("symbol_fn")
            sym = sym_fn() if callable(sym_fn) else str(sym_fn or "")
            upl = self._hint_usd_per_price_lot(pk_str, sym)
            if upl <= 0:
                return ""
            lot_fn = kw.get("lot_fn")
            if callable(lot_fn):
                lot = self._parse_hint_float(lot_fn())
                if lot is None or lot <= 0:
                    return "Nhập lot > 0 để quy đổi giá"
                px = abs(val) / (lot * upl)
                return f"≈ {self._hint_num(px)} giá ({self._num_txt(lot)} lot)"
            l1 = self._hint_profile_lot(pk_str)
            l2 = 0.01 if abs(l1 - 0.01) > 1e-9 else 0.1
            p1 = abs(val) / (l1 * upl)
            p2 = abs(val) / (l2 * upl)
            return f"≈ {self._hint_num(p1)} giá ({self._num_txt(l1)} lot) | {self._hint_num(p2)} giá ({self._num_txt(l2)} lot)"
        if mode == "r":
            if abs(val) == 0:
                return kw.get("zero_text", "=0 giá (Tắt)")
            sl_fn = kw.get("sl_ref_fn")
            max_sl = self._parse_hint_float(sl_fn()) if callable(sl_fn) else None
            if max_sl is not None and max_sl > 0:
                px = abs(val) * max_sl
                return f"≈ {self._hint_num(px)} giá (khi SL={self._num_txt(max_sl)} giá)"
            return f"={self._num_txt(abs(val))} × SL lệnh"
        if mode == "atr":
            if abs(val) == 0 and kw.get("zero_off", False):
                return "=0 giá (Tắt)"
            atr = float(self.__dict__.get("_hint_atr", {}).get(pk_str, 0.0) or 0.0)
            if atr > 0:
                return f"≈ {self._hint_num(abs(val) * atr)} giá (ATR={self._hint_num(atr)})"
            return f"={self._num_txt(abs(val))} × ATR14 (chờ nến MT5)"
        if mode == "spread":
            if abs(val) == 0:
                return "=0 giá (Tắt)"
            sp = float(self.__dict__.get("_zone_spread", {}).get(pk_str, 0.0) or 0.0)
            if sp > 0:
                return f"≈ {self._hint_num(abs(val) * sp)} giá (Spread={self._hint_num(sp)})"
            return f"={self._num_txt(abs(val))} × Spread (chờ tick MT5)"
        if mode == "price":
            if abs(val) == 0 and kw.get("zero_text"):
                return kw["zero_text"]
            pips = abs(val) / self._pip_size(pk_str)
            base = f"={self._num_txt(val)} giá ({self._hint_num(pips)} pip)"
            if kw.get("show_usd") and abs(val) > 0:
                lot_fn = kw.get("lot_fn")
                sym_fn = kw.get("symbol_fn")
                lot = self._parse_hint_float(lot_fn()) if callable(lot_fn) else None
                sym = sym_fn() if callable(sym_fn) else ""
                upl = self._hint_usd_per_price_lot(pk_str, sym)
                if lot and lot > 0 and upl > 0:
                    usd_est = abs(val) * lot * upl
                    base = f"={self._num_txt(val)} giá ({self._hint_num(pips)} pip | ≈ {self._hint_num(usd_est)}$ @{self._num_txt(lot)} lot)"
            return base
        return ""

    def _refresh_all_price_hints(self, *_a):
        """Cập nhật toàn bộ dòng chữ mờ quy đổi ra giá khi đổi tab / lot / SL tối đa / pip / kết nối MT5."""
        for fn in list(self.__dict__.get("_price_hint_refresh", [])):
            try:
                fn()
            except Exception:
                pass

    def _pip_refresh_all(self, *_a):
        """Đổi ô '1 pip = ? giá' -> hiện lại số pip trên các ô Mục 3/4 (giá trị lưu theo giá không đổi)."""
        for fn in list(self.__dict__.get("_pip_refresh", [])):
            try:
                fn()
            except Exception:
                pass
        self._refresh_all_price_hints()

    def _pip_hint(self, row, var, ent=None, pip_pk=None):
        """Chữ mờ phía dưới ô pip: '=3 giá' (giá trị thật bot dùng), cập nhật ngay khi đang gõ."""
        lbl = tk.Label(row, bg=PANEL_BG, fg="#64748b", font=("Segoe UI", 7), anchor="e")
        lbl._kr_hint = True
        lbl.pack(fill=tk.X, padx=(0, 2), pady=(0, 1))
        buf = getattr(ent, "_kr_buf", None) if ent is not None else None

        def _upd(*_a):
            try:
                raw_px = None
                if buf is not None and pip_pk is not None:
                    pk_s = pip_pk() if callable(pip_pk) else str(pip_pk)
                    pv = self._parse_hint_float(buf.get())
                    if pv is not None:
                        raw_px = pv * self._pip_size(pk_s)
                    elif str(buf.get()).strip() != "":
                        raw_px = None
                if raw_px is None and (buf is None or str(buf.get()).strip() == ""):
                    raw_px = self._parse_hint_float(var.get()) if buf is None else None
                lbl.config(text=(f"={self._num_txt(raw_px)} giá" if raw_px is not None else ""))
            except Exception:
                try:
                    lbl.config(text="")
                except Exception:
                    pass
        var.trace_add("write", _upd)
        if buf is not None:
            buf.trace_add("write", _upd)
        self.__dict__.setdefault("_price_hint_refresh", []).append(_upd)
        _upd()
        return lbl

    def _attach_price_hint(self, wrap, var, ent, hint: dict):
        """Gắn dòng chữ mờ quy đổi ra giá ngay phía dưới ô nhập (hỗ trợ USD, R, ATR, Spread, Giá)."""
        lbl = tk.Label(wrap, bg=PANEL_BG, fg="#64748b", font=("Segoe UI", 7), anchor="e")
        lbl._kr_hint = True
        lbl.pack(fill=tk.X, padx=(0, 2), pady=(0, 1))
        buf = getattr(ent, "_kr_buf", None) if ent is not None else None
        mode = hint.get("mode", "price")
        pk = hint.get("pk", lambda: getattr(self, "active_profile_key", "XAUUSD"))
        kw = {k: v for k, v in hint.items() if k not in ("mode", "pk")}

        def _upd(*_a):
            try:
                raw = buf.get() if buf is not None else var.get()
                lbl.config(text=self._format_price_hint_text(mode, raw, pk=pk, **kw))
            except Exception:
                try:
                    lbl.config(text="")
                except Exception:
                    pass
        var.trace_add("write", _upd)
        if buf is not None:
            buf.trace_add("write", _upd)
        self.__dict__.setdefault("_price_hint_refresh", []).append(_upd)
        _upd()
        return lbl

    MM_SET_KEYS = {"sl": "sl_usd", "be": "trigger_r", "tp": "tp_usd", "tr": "trail_usd"}

    MM_SET_SYMBOLS = {"vàng": "XAUUSD", "vang": "XAUUSD", "xau": "XAUUSD", "gold": "XAUUSD",
                      "btc": "BTCUSD", "dầu": "USOIL", "dau": "USOIL", "oil": "USOIL"}

    def _mm_set_command(self, norm_txt: str, pk: str = "XAUUSD") -> str:
        """Lệnh Telegram cài quản lý lệnh tay (người dùng yêu cầu 04/12/2026): 'set sl10' (SL tự đặt 10 USD),
        'set be3' (dời BE khi lãi 3 giá), 'set tp5' (chốt lời 5 USD), gộp 'set sl10 be3 tp5'; 'set' = xem.
        Mặc định Vàng; 06/12 thêm BTC / Dầu: 'set btc sl10', 'set dau be0.5 on' ('set' trống = xem cả 3 mã).
        Luồng nghe Telegram: không đọc/ghi ô Tk, đổi ô qua _ui_after; giá trị hiện tại đọc bản chụp _mm_cfg_snap."""
        rest = re.sub(r"^/?set", "", norm_txt.strip()).strip()
        sym_re = r"(?<![a-zà-ỹ])(" + "|".join(self.MM_SET_SYMBOLS) + r")(?![a-zà-ỹ])"
        syms = {self.MM_SET_SYMBOLS[s] for s in re.findall(sym_re, rest)}
        usage = ("Cú pháp: set sl10 (SL tự đặt 10 USD), set be30 (dời BE khi lãi 30 pip, vàng = 3 giá), set tp5 (chốt lời 5 USD), "
                 "set tr2 (trượt SL mỗi 2 USD lãi), gộp được: set sl10 be30 tp5 tr2. Số 0 ở sl/tp/tr = tắt. Gánh SL lệnh vào sau: set gop on / set gop off. Chỉ quản lý lệnh chưa có SL/TP: set rieng on / set rieng off. Báo Telegram lệnh tay: set bao dong / set bao het / set bao tat. Bật/tắt: set on / set off. "
                 "Mặc định là Vàng; BTC / Dầu thêm chữ btc / dau, vd: set btc sl10, set dau on be10.")
        if len(syms) > 1:
            return f"Mỗi lần chỉ cài 1 mã.\n{usage}"
        if not rest:
            return "\n".join(self._mm_set_command("set " + k, pk=self.MM_SET_SYMBOLS[k]).split("\nCú pháp:")[0]
                             for k in ("vàng", "btc", "dầu")) + "\n" + "Báo Telegram lệnh tay: " + {
                "close": "chỉ báo đóng lệnh", "all": "báo tất cả", "off": "tắt"}.get(
                self.__dict__.get("_mm_notify_mode", "close"), "chỉ báo đóng lệnh") + "\n" + usage
        pk = syms.pop() if syms else pk
        rest = re.sub(sym_re, "", rest).strip()
        name = self.MANUAL_MGR_NAMES.get(pk, pk)
        cmd = "set " + {"BTCUSD": "btc ", "USOIL": "dau "}.get(pk, "")
        # 'set gop on' / 'set gop off' (06/12/2026): bật/tắt lệnh lãi gánh SL lệnh vào sau (lấy ra trước 'on'/'off')
        gop_re = r"(?<![a-zà-ỹ])(?:gop|gộp)\s*(on|off)(?![a-z])"
        gop = re.findall(gop_re, rest)
        rest = re.sub(gop_re, " ", rest).strip() if gop else rest
        # 'set rieng on' / 'set rieng off' (06/12/2026): chỉ quản lý lệnh chưa có SL/TP
        rieng_re = r"(?<![a-zà-ỹ])(?:rieng|riêng)\s*(on|off)(?![a-z])"
        rieng = re.findall(rieng_re, rest)
        rest = re.sub(rieng_re, " ", rest).strip() if rieng else rest
        # 'set bao dong' / 'set bao het' / 'set bao tat' (06/12/2026): mức báo Telegram lệnh tay (chung 3 mã)
        bao_re = r"(?<![a-zà-ỹ])(?:bao|báo)\s*(dong|đóng|het|hết|tat|tắt)(?![a-zà-ỹ])"
        bao = re.findall(bao_re, rest)
        rest = re.sub(bao_re, " ", rest).strip() if bao else rest
        # 'set on' / 'set off' (người dùng yêu cầu 04/12/2026): bật/tắt quản lý lệnh tay, gộp được với sl/be/tp
        onoff = re.findall(r"(?<![a-z])(on|off)(?![a-z])", rest)
        pairs = re.findall(r"(sl|be|tp|tr)\s*[=:]?\s*(\d+(?:[.,]\d+)?)", rest)
        leftover = re.sub(r"(?<![a-z])(on|off)(?![a-z])", "", rest)
        leftover = re.sub(r"(sl|be|tp|tr)\s*[=:]?\s*(\d+(?:[.,]\d+)?)", "", leftover).replace(",", " ").strip()
        snap = (self.__dict__.get("_mm_cfg_snap") or {}).get(pk)
        if not rest and not gop and not rieng and not bao:
            if not snap:
                return f"Lệnh tay {name}: chưa đọc được cài đặt, thử lại sau vài giây.\n{usage}"
            on, trig, be_plus, sl_usd, tp_usd = snap
            tr_usd = float((self.__dict__.get("_mm_trail_snap") or {}).get(pk, 0.0) or 0.0)
            return (f"Lệnh tay {name} đang {'BẬT' if on else 'TẮT'}:\n"
                    f"- SL tự đặt: {f'{sl_usd:g} USD' if sl_usd > 0 else 'tắt'}\n"
                    f"- Dời BE khi lãi {self._mm_trig_text(pk, trig)} (SL về Entry + {self._pip_txt(pk, be_plus)})\n"
                    f"- Chốt lời: {f'{tp_usd:g} USD' if tp_usd > 0 else 'tắt'}\n"
                    f"- Trượt SL: {f'mỗi {tr_usd:g} USD lãi' if tr_usd > 0 else 'tắt'}\n"
                    f"- Lệnh lãi gánh SL lệnh vào sau: {'bật' if (self.__dict__.get('_mm_cover_snap') or {}).get(pk) else 'tắt'}\n"
                    f"- Chỉ quản lý lệnh chưa có SL/TP: {'bật' if (self.__dict__.get('_mm_own_snap') or {}).get(pk) else 'tắt'}\n{usage}")
        if not (pairs or onoff or gop or rieng or bao) or leftover or len(set(onoff)) > 1 or len(set(gop)) > 1 or len(set(rieng)) > 1 or len(set(bao)) > 1:
            return f"Không hiểu lệnh '{norm_txt}'.\n{usage}"
        changes, parts = {}, []
        turn_on = (onoff[0] == "on") if onoff else None
        if turn_on is not None:
            changes["enabled"] = turn_on
            parts.append(f"{'BẬT' if turn_on else 'TẮT'} quản lý lệnh tay")
        if gop:
            changes["cover"] = (gop[0] == "on")
            parts.append(f"{'BẬT' if gop[0] == 'on' else 'TẮT'} lệnh lãi gánh SL lệnh vào sau")
        if rieng:
            changes["own_only"] = (rieng[0] == "on")
            parts.append(f"{'BẬT' if rieng[0] == 'on' else 'TẮT'} chỉ quản lý lệnh chưa có SL/TP")
        if bao:
            mode_lbl = {"dong": 0, "đóng": 0, "het": 1, "hết": 1, "tat": 2, "tắt": 2}[bao[0]]
            mode_lbl = self.MANUAL_NOTIFY_MODES[mode_lbl]
            self._ui_after(0, self._mm_notify_apply, mode_lbl)
            parts.append(f"báo Telegram lệnh tay (cả 3 mã): {mode_lbl}")
        for k, val in pairs:
            x = float(val.replace(",", "."))
            if k == "be" and not x > 0:
                return f"Mức dời BE phải lớn hơn 0 (vd {cmd}be30)."
            if k == "be" and self._mm_trig_price(pk):
                x = float(self._num_txt(x * self._pip_size(pk)))  # gõ theo pip (11/12/2026), lưu theo giá
            changes[self.MM_SET_KEYS[k]] = self._num_txt(x)
            if k == "sl":
                parts.append(f"SL tự đặt {x:g} USD" if x > 0 else "SL tự đặt: TẮT")
            elif k == "tp":
                parts.append(f"chốt lời {x:g} USD" if x > 0 else "chốt lời: TẮT")
            elif k == "tr":
                parts.append(f"trượt SL mỗi {x:g} USD lãi" if x > 0 else "trượt SL: TẮT")
            else:
                parts.append(f"dời BE khi lãi {self._mm_trig_text(pk, x)}")
        if changes:
            self._ui_after(0, self._mm_set_apply, pk, changes)
        self.log(f"[Lệnh tay] Telegram đổi cài đặt lệnh tay {name}: " + ", ".join(parts))
        msg = f"Đã cài lệnh tay {name}: " + ", ".join(parts) + "."
        if turn_on is None and snap and not snap[0]:
            msg += f"\nLưu ý: quản lý lệnh tay {name} đang TẮT (gõ {cmd}on để bật)."
        return msg

    def _mm_notify_apply(self, mode_lbl: str):
        """Luồng giao diện: đổi ô 'Báo Telegram lệnh tay' theo lệnh Telegram rồi lưu."""
        try:
            self.manual_notify_var.set(mode_lbl)
            self.__dict__["_mm_notify_mode"] = self.MANUAL_NOTIFY_CODES.get(mode_lbl, "close")
            self.save_user_settings()
        except Exception as e:
            self._write_file_log(f"[LỆNH TAY] Lỗi đổi mức báo từ Telegram: {e}", is_error=True)

    def _mm_set_apply(self, pk: str, changes: dict):
        """Luồng giao diện: ghi ô Mục 3 theo lệnh Telegram 'set' rồi lưu như khi người dùng sửa ô."""
        try:
            v = self.manual_mgr_vars[pk]
            for k, val in changes.items():
                v[k].set(val)
            self._manual_mgr_on_change()
        except Exception as e:
            self._write_file_log(f"[LỆNH TAY] Lỗi cài đặt từ Telegram: {e}", is_error=True)

    def _manual_mgr_settings_dict(self) -> dict:
        """Cài đặt tab LỆNH TAY để ghi file (giữ chuỗi như người dùng gõ)."""
        out = {}
        for pk, dflt in self.MANUAL_MGR_DEFAULTS.items():
            try:
                v = self.manual_mgr_vars[pk]
                out[pk] = {"enabled": bool(v["enabled"].get()),
                           self._mm_trig_key(pk): str(v["trigger_r"].get()).strip(),
                           "be_plus": str(v["be_plus"].get()).strip(),
                           "sl_usd": str(v["sl_usd"].get()).strip(),
                           "tp_usd": str(v["tp_usd"].get()).strip(),
                           "trail_usd": str(v["trail_usd"].get()).strip(),
                           "pip": str(v["pip"].get()).strip(),
                           "cover": bool(v["cover"].get()),
                           "own_only": bool(v["own_only"].get())}
                if "symbol" in dflt:
                    out[pk]["symbol"] = str(v["symbol"].get()).strip()
            except Exception:
                out[pk] = {(self._mm_trig_key(pk) if k == "trigger_r" else k): val for k, val in dflt.items()
                           if k != "trig_unit"}
        return out

    def _manual_mgr_apply_saved(self, data: dict):
        """Nạp cài đặt tab LỆNH TAY. Chuyển cài đặt cũ sang Vàng: v1.3.54 lưu 1 bộ phẳng {"enabled", ...};
        v1.3.53 lưu ô 'manual_be' trong hồ sơ XAUUSD."""
        try:
            if not hasattr(self, "manual_mgr_vars") or not isinstance(data, dict):
                return
            mm = data.get("manual_mgr")
            per_pk = {}
            if isinstance(mm, dict) and any(isinstance(mm.get(pk), dict) for pk in self.MANUAL_MGR_DEFAULTS):
                per_pk = {pk: mm[pk] for pk in self.MANUAL_MGR_DEFAULTS if isinstance(mm.get(pk), dict)}
            elif isinstance(mm, dict) and "enabled" in mm:
                per_pk = {"XAUUSD": mm}
            else:
                old = (data.get("profiles") or {}).get("XAUUSD") or {}
                if isinstance(old, dict) and "manual_be" in old:
                    per_pk = {"XAUUSD": {"enabled": old.get("manual_be"),
                                         "trigger_r": old.get("manual_be_trigger_r", "1.0"),
                                         "be_plus": old.get("be_plus_price", "0.2")}}
            for pk, saved in per_pk.items():
                dflt = self.MANUAL_MGR_DEFAULTS[pk]
                v = self.manual_mgr_vars[pk]
                v["enabled"].set(self._cfg_flag(saved, "enabled"))
                v["trigger_r"].set(str(saved.get(self._mm_trig_key(pk), dflt["trigger_r"])).strip() or dflt["trigger_r"])
                v["be_plus"].set(str(saved.get("be_plus", dflt["be_plus"])).strip() or dflt["be_plus"])
                if "cover" in v:
                    v["cover"].set(self._cfg_flag(saved, "cover"))
                if "own_only" in v and "own_only" in saved:
                    v["own_only"].set(self._cfg_flag(saved, "own_only"))
                for k in ("sl_usd", "tp_usd", "trail_usd", "symbol", "pip"):
                    if k in dflt and k in v:
                        v[k].set(str(saved.get(k, dflt[k])).strip() or dflt[k])
            mn = data.get("manual_notify")
            if hasattr(self, "manual_notify_var") and mn in self.MANUAL_NOTIFY_MODES:
                self.manual_notify_var.set(mn)
            # Ghi nhận trạng thái vừa nạp để lần bấm sau chỉ ghi log mã thật sự đổi bật/tắt
            self.__dict__.setdefault("_manual_mgr_last_on", {}).update(
                {pk: bool(self.manual_mgr_vars[pk]["enabled"].get()) for pk in self.MANUAL_MGR_DEFAULTS})
        except Exception as e:
            self._write_file_log(f"[LỆNH TAY] Lỗi nạp cài đặt: {e}", is_error=True)

    def _manual_mgr_cfg(self, pk: str) -> tuple:
        """(bật, mức kích hoạt R, giá BE+, SL tự đặt (USD, 0 = tắt), chốt lời (USD, 0 = tắt), lời nhắc lỗi) của 1 mã.
        Ô gõ sai -> dùng mặc định (SL tự đặt / chốt lời: tắt) và báo trên tab."""
        dflt = self.MANUAL_MGR_DEFAULTS[pk]
        v = self.manual_mgr_vars[pk]
        errs = []
        try:
            trig = float(str(v["trigger_r"].get()).strip().replace(",", "."))
            if not trig > 0:
                raise ValueError
        except (TypeError, ValueError):
            trig = float(dflt["trigger_r"])
            errs.append(f"Mức kích hoạt phải lớn hơn 0, đang dùng {self._mm_trig_text(pk, trig)}")
        try:
            be_plus = float(str(v["be_plus"].get()).strip().replace(",", "."))
            if not be_plus >= 0:
                raise ValueError
        except (TypeError, ValueError):
            be_plus = float(dflt["be_plus"])
            errs.append(f"Giá BE+ không được âm, đang dùng {be_plus:g}")
        usd = {}
        for k, name in (("sl_usd", "SL tự đặt"), ("tp_usd", "Chốt lời")):
            try:
                usd[k] = float(str(v[k].get()).strip().replace(",", ".") or "0")
                if not usd[k] >= 0:
                    raise ValueError
            except (TypeError, ValueError):
                usd[k] = 0.0
                errs.append(f"{name} (USD) không được âm, đang TẮT")
        return bool(v["enabled"].get()), trig, be_plus, usd["sl_usd"], usd["tp_usd"], "; ".join(errs)

    def _mm_trail_usd(self, pk: str) -> tuple:
        """(bậc trượt SL theo lãi USD, lời nhắc lỗi) của 1 mã; 0 = tắt. Ô gõ sai -> tắt và báo trên tab (06/12/2026)."""
        try:
            x = float(str(self.manual_mgr_vars[pk]["trail_usd"].get()).strip().replace(",", ".") or "0")
            if not x >= 0:
                raise ValueError
            return x, ""
        except (TypeError, ValueError):
            return 0.0, "Trượt SL (USD) không được âm, đang TẮT"
        except KeyError:
            return 0.0, ""

    def _mm_own_only(self, pk: str) -> bool:
        """Ô 'Chỉ quản lý lệnh chưa có SL/TP' của 1 mã (06/12/2026). Luồng giao diện."""
        try:
            return bool(self.manual_mgr_vars[pk]["own_only"].get())
        except Exception:
            return False

    def _mm_managed_map(self) -> dict:
        """Lệnh tay bot quản lý (lúc bot thấy lần đầu chưa có SL lẫn TP): ticket -> {sym, sl, tp, pend}. sl/tp = giá trị
        bot biết là đúng; pend = mức SL bot vừa gửi sửa (chờ sàn nhận). Lưu file khi là app thật (_mm_managed_path)."""
        mg = self.__dict__.get("_mm_managed")
        if mg is None:
            mg = {}
            path = self.__dict__.get("_mm_managed_path")
            if path and os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        for k, r in (json.load(f) or {}).items():
                            mg[str(k)] = {"sym": str(r.get("sym", "")), "sl": float(r.get("sl", 0) or 0),
                                          "tp": float(r.get("tp", 0) or 0),
                                          "pend": [float(x) for x in (r.get("pend") or [])][-5:]}
                            # Ô 'Chốt 50% tại 1R' (17/12/2026): khối lượng ban đầu + đã chốt nửa, giữ qua lần mở app sau
                            if r.get("v0"):
                                mg[str(k)]["v0"] = float(r.get("v0") or 0)
                            if r.get("half"):
                                mg[str(k)]["half"] = True
                            if r.get("leg") in ("A", "B"):  # ô 'Tách 2 lệnh' (17/12/2026): vai lệnh A / B
                                mg[str(k)]["leg"] = r.get("leg")
                except Exception:
                    mg = {}
            self.__dict__["_mm_managed"] = mg
        return mg

    def _mm_managed_save(self):
        path = self.__dict__.get("_mm_managed_path")
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._mm_managed_map(), f)
        except Exception as e:
            self._write_file_log(f"[LỆNH TAY] Không lưu được danh sách lệnh bot quản lý: {e}", is_error=True)

    def _mm_expect(self, ticket: int, new_sl: float):
        """Bot sắp sửa SL lệnh tay: ghi mức chờ để lần sau không tưởng là người dùng tự sửa."""
        rec = self._mm_managed_map().get(str(ticket))
        if rec is not None:
            rec["pend"] = (rec["pend"] + [float(new_sl)])[-5:]
            self._mm_managed_save()

    def _mm_cover(self, pk: str) -> bool:
        """Ô 'Lệnh lãi gánh SL lệnh vào sau' của 1 mã (06/12/2026). Luồng giao diện."""
        try:
            return bool(self.manual_mgr_vars[pk]["cover"].get())
        except Exception:
            return False

    def _manual_mgr_symbol(self, pk: str) -> str:
        """Mã của tab XAUUSD / BTCUSD (lệnh tay chỉ xét mã này). Dầu: mã gõ ở ô Mục 3 (không có tab hồ sơ)."""
        dflt = self.MANUAL_MGR_DEFAULTS.get(pk, {})
        if "symbol" in dflt:
            # Luồng nền (báo cáo Telegram) không đọc ô Tk: dùng bản chụp ghi ở luồng giao diện
            snap = self.__dict__.setdefault("_mm_sym_snap", {})
            if threading.current_thread() is threading.main_thread():
                try:
                    snap[pk] = str(self.manual_mgr_vars[pk]["symbol"].get()).strip()
                except Exception:
                    pass
            return snap.get(pk, str(dflt["symbol"]))
        sym = ""
        if self.active_profile_key == pk and hasattr(self, "symbol_var"):
            sym = str(self.symbol_var.get()).strip()
        return sym or str(self.profile_settings.get(pk, {}).get("symbol", "")).strip()

    def _manual_tab_visible(self) -> bool:
        try:
            return str(self.bottom_notebook.select()) == str(self.manual_tab)
        except Exception:
            return False

    # ===== Cảnh báo giá Telegram (người dùng yêu cầu 06/12/2026; mở rộng thêm 7 mã 14/12/2026) =====
    PA_NAMES = {
        "XAUUSD": "Vàng", "BTCUSD": "BTC", "USOIL": "Dầu",
        "ETHUSD": "ETH", "GBPUSD": "GBPUSD", "USTEC": "USTEC",
        "USDCAD": "USDCAD", "XAGUSD": "Bạc (XAG)", "EURUSD": "EURUSD", "DXY": "DXY",
    }
    PA_SYMBOLS = {
        "xau": "XAUUSD", "xauusd": "XAUUSD", "vàng": "XAUUSD", "vang": "XAUUSD", "gold": "XAUUSD",
        "btc": "BTCUSD", "btcusd": "BTCUSD",
        "usoil": "USOIL", "usoi": "USOIL", "oil": "USOIL", "dầu": "USOIL", "dau": "USOIL", "cl": "USOIL", "clusdt": "USOIL", "wti": "USOIL",
        "eth": "ETHUSD", "ethusd": "ETHUSD",
        "gbp": "GBPUSD", "gbpusd": "GBPUSD", "gu": "GBPUSD",
        "ustec": "USTEC", "nas100": "USTEC", "nas": "USTEC", "us100": "USTEC", "nq": "USTEC",
        "usdcad": "USDCAD", "usd": "USDCAD", "cad": "USDCAD", "ucad": "USDCAD", "uc": "USDCAD",
        "xag": "XAGUSD", "xagusd": "XAGUSD", "bạc": "XAGUSD", "bac": "XAGUSD", "silver": "XAGUSD",
        "eur": "EURUSD", "euro": "EURUSD", "eurusd": "EURUSD", "eu": "EURUSD",
        "dxy": "DXY", "usdx": "DXY",
    }
    PA_SYMBOL_CANDIDATES = {
        "ETHUSD": ("ETHUSD",),
        "GBPUSD": ("GBPUSD",),
        "USTEC": ("USTEC", "NAS100", "US100"),
        "USDCAD": ("USDCAD",),
        "XAGUSD": ("XAGUSD",),
        "EURUSD": ("EURUSD",),
        "DXY": ("DXY", "USDX", "USDOLLAR"),
    }
    PA_MAX = 100

    def _pa_alerts(self) -> list:
        """Danh sách cảnh báo giá: dict {pk, price, dir ('up' = báo khi giá LÊN tới, 'down' = XUỐNG tới, None = chưa biết)}.
        Nạp từ file lần đầu (app thật, _pa_path). Sửa danh sách phải giữ _pa_lock (luồng nghe Telegram + luồng giao diện)."""
        lst = self.__dict__.get("_pa_list")
        if lst is None:
            lst = []
            path = self.__dict__.get("_pa_path")
            if path and os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        for a in (json.load(f) or []):
                            if a.get("pk") in self.PA_NAMES and float(a.get("price", 0)) > 0:
                                lst.append({"pk": a["pk"], "price": float(a["price"]),
                                            "dir": a.get("dir") if a.get("dir") in ("up", "down") else None,
                                            **({"note": str(a["note"])[:200]} if a.get("note") else {})})
                except Exception:
                    lst = []
            self.__dict__["_pa_list"] = lst
            if lst and hasattr(self, "log"):
                try:
                    self.log(f"[Cảnh báo giá] Đã khôi phục {len(lst)} cảnh báo đang chờ từ phiên trước.")
                except Exception:
                    pass
        return lst

    def _pa_lock(self):
        lk = self.__dict__.get("_pa_lock_obj")
        if lk is None:
            lk = self.__dict__.setdefault("_pa_lock_obj", threading.Lock())
        return lk

    def _pa_save(self):
        path = self.__dict__.get("_pa_path")
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(list(self._pa_alerts()), f, ensure_ascii=False)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except Exception:
                    pass
            os.replace(tmp, path)
        except Exception as e:
            self._write_file_log(f"[CẢNH BÁO GIÁ] Không lưu được danh sách cảnh báo: {e}", is_error=True)

    def _pa_resolve_symbol(self, pk: str) -> str:
        """Tìm tên mã MT5 thực tế cho pk: ưu tiên _pa_sym_snap, sau đó tự ghép hậu tố sàn (vd c, m) từ mã Vàng và bật Market Watch."""
        snap = self.__dict__.get("_pa_sym_snap") or {}
        sym = snap.get(pk) or ""
        if sym:
            return sym
        bases = self.PA_SYMBOL_CANDIDATES.get(pk)
        if not bases:
            return ""
        ref_xau = str(snap.get("XAUUSD") or "").strip()
        suffix = ref_xau[6:] if ref_xau.upper().startswith("XAUUSD") and len(ref_xau) > 6 else ""
        cache = self.__dict__.setdefault("_pa_sym_cache", {})
        ckey = (pk, ref_xau)
        cached = cache.get(ckey)
        if cached:
            return cached
        cands = []
        for base in bases:
            for suf in ((suffix, "", "m", "c") if suffix else ("", "m", "c")):
                cand = f"{base}{suf}"
                if cand not in cands:
                    cands.append(cand)
        try:
            with self._mt5_lock:
                for cand in cands:
                    info = mt5.symbol_info(cand)
                    if info is not None:
                        if not getattr(info, "visible", True) and hasattr(mt5, "symbol_select"):
                            mt5.symbol_select(cand, True)
                        cache[ckey] = cand
                        return cand
        except Exception:
            pass
        return ""

    def _pa_bid(self, pk: str):
        """(mã MT5, giá bid, số lẻ) của 1 mã; giá None nếu chưa đọc được. Tự tìm mã theo hậu tố sàn và bật Market Watch nếu ẩn."""
        sym = self._pa_resolve_symbol(pk)
        if not sym:
            return "", None, 2
        try:
            with self._mt5_lock:
                info = mt5.symbol_info(sym)
                if info is not None and not getattr(info, "visible", True) and hasattr(mt5, "symbol_select"):
                    mt5.symbol_select(sym, True)
                tk_ = mt5.symbol_info_tick(sym)
            bid = float(getattr(tk_, "bid", 0.0) or 0.0) if tk_ else 0.0
            if bid <= 0 and info is not None:
                bid = float(getattr(info, "bid", 0.0) or 0.0)
            if bid <= 0 and info is not None and threading.current_thread() is not threading.main_thread():
                time.sleep(0.25)
                with self._mt5_lock:
                    info = mt5.symbol_info(sym)
                    tk_ = mt5.symbol_info_tick(sym)
                bid = float(getattr(tk_, "bid", 0.0) or 0.0) if tk_ else 0.0
                if bid <= 0 and info is not None:
                    bid = float(getattr(info, "bid", 0.0) or 0.0)
            return sym, (bid if bid > 0 else None), int(getattr(info, "digits", 2) or 2) if info else 2
        except Exception:
            return sym, None, 2

    def _pa_command(self, norm_txt: str, raw: str = None) -> str:
        """Lệnh Telegram 'cb': 'cb xau 4000' đặt cảnh báo (nhiều giá: 'cb xau 4000 4050'), 'cb xau off' xóa hết cảnh báo
        của mã đó, 'cb off' xóa tất cả, 'cb' / 'cb xau' xem danh sách.
        Hỗ trợ 10 mã (không phân biệt hoa thường): xau, btc, dau/usoi/oil, eth, gu/gbp, nas100/ustec, usd/cad, xag/bac, euro/eu, dxy. Luồng nghe Telegram.
        Ghi chú (người dùng yêu cầu 08/12/2026): chữ sau các mức giá, vd 'cb btc 47500 chốt bớt lệnh' -> báo kèm ghi chú
        (lấy từ tin gốc 'raw' để giữ chữ hoa / dấu)."""
        usage = ("Cú pháp: cb xau 4000 (giá chạm 4000 thì báo), cb eth 1500 1600 (nhiều mức), cb gu 1.29 canh sell "
                 "(kèm ghi chú, viết sau giá), cb xau off (xóa hết cảnh báo mã đó), cb off (xóa tất cả), cb (xem danh sách). "
                 "Mã (không phân biệt hoa thường): xau, btc, dau/usoi/oil, eth, gu/gbp, nas100/ustec, usd/cad, xag/bac, euro/eu, dxy.")
        toks = norm_txt.strip().lower().split()[1:]
        raw_toks = str(raw or "").strip().lstrip("/").split()[1:]
        if len(raw_toks) != len(toks):
            raw_toks = toks
        names = self.PA_NAMES
        alerts = self._pa_alerts()

        def _list(pk=None):
            items = [a for a in alerts if pk is None or a["pk"] == pk]
            if not items:
                return "Chưa có cảnh báo giá nào" + (f" cho {names.get(pk, pk)}." if pk else ".")
            lines = ["Cảnh báo giá đang chờ:"]
            for k in names:
                ps = [a for a in items if a["pk"] == k]
                if ps:
                    lines.append(f"- {names[k]}: " + ", ".join(
                        f"{a['price']:g} ({'lên' if a['dir'] == 'up' else 'xuống' if a['dir'] == 'down' else 'chạm'})"
                        + (f" [{a['note']}]" if a.get("note") else "")
                        for a in sorted(ps, key=lambda x: x["price"])))
            return "\n".join(lines)

        if not toks:
            return _list() + "\n" + usage
        if toks == ["off"]:
            with self._pa_lock():
                n = len(alerts)
                alerts.clear()
                self._pa_save()
            self.log(f"[Cảnh báo giá] Xóa tất cả {n} cảnh báo (Telegram)")
            return f"Đã xóa tất cả {n} cảnh báo giá."
        pk = self.PA_SYMBOLS.get(toks[0])
        if not pk:
            return f"Không hiểu mã '{toks[0]}'.\n{usage}"
        name = names.get(pk, pk)
        args = toks[1:]
        if not args:
            return _list(pk)
        if args == ["off"]:
            with self._pa_lock():
                n = sum(1 for a in alerts if a["pk"] == pk)
                alerts[:] = [a for a in alerts if a["pk"] != pk]
                self._pa_save()
            self.log(f"[Cảnh báo giá] Xóa {n} cảnh báo {name} (Telegram)")
            return f"Đã xóa {n} cảnh báo giá {name}."
        prices, note = [], ""
        for i, t in enumerate(args):
            try:
                x = float(t.replace(",", "."))
                if not x > 0:
                    raise ValueError
                prices.append(x)
            except ValueError:
                if not prices:
                    return f"Giá '{t}' không hợp lệ.\n{usage}"
                note = " ".join(raw_toks[1 + i:])[:200]  # phần còn lại = ghi chú
                break
        sym, bid, dg = self._pa_bid(pk)
        added, lines = 0, []
        with self._pa_lock():
            for x in prices:
                old = next((a for a in alerts if a["pk"] == pk and abs(a["price"] - x) < 1e-9), None)
                if old is not None:
                    if note:
                        old["note"] = note
                        lines.append(f"- {x:g}: đã có, cập nhật ghi chú")
                    else:
                        lines.append(f"- {x:g}: đã có, bỏ qua")
                    continue
                if len(alerts) >= self.PA_MAX:
                    lines.append(f"- {x:g}: đã đủ {self.PA_MAX} cảnh báo, xóa bớt rồi đặt lại")
                    continue
                d = None if bid is None else ("up" if bid < x else "down")
                alerts.append({"pk": pk, "price": x, "dir": d, **({"note": note} if note else {})})
                added += 1
                lines.append(f"- {x:g}: báo khi giá " + ("LÊN tới" if d == "up" else "XUỐNG tới" if d == "down" else "chạm"))
            self._pa_save()
        if added:
            self.log(f"[Cảnh báo giá] Đặt {added} cảnh báo {name}: " + ", ".join(f"{x:g}" for x in prices)
                     + (f" (ghi chú: {note})" if note else ""))
        head = f"Cảnh báo giá {name}" + (f" ({sym}, giá hiện {bid:.{dg}f})" if bid is not None else "") + ":"
        warn = (f"\n⚠️ Tài khoản MT5 hiện tại chưa thấy mã {pk}; bot sẽ tự theo dõi ngay khi mã có trên MT5."
                if not sym and pk in self.PA_SYMBOL_CANDIDATES else "")
        return head + "\n" + "\n".join(lines) + (f"\nGhi chú: {note}" if note else "") + warn

    def _pa_tick(self):
        """Mỗi giây từ _realtime_tick_loop: giá (bid) chạm mức cảnh báo thì báo Telegram + nhật ký rồi xóa cảnh báo đó."""
        try:
            alerts = self.__dict__.get("_pa_list")
            if alerts is None and self.__dict__.get("_pa_path"):
                alerts = self._pa_alerts()
            if not alerts:
                return
            with self._pa_lock():
                items = list(alerts)
            fired = []
            dir_changed = False
            for pk in {a["pk"] for a in items}:
                sym, bid, dg = self._pa_bid(pk)
                if bid is None:
                    continue
                for a in items:
                    if a["pk"] != pk:
                        continue
                    if a["dir"] is None:
                        a["dir"] = "up" if bid < a["price"] else "down"
                        dir_changed = True
                    if (a["dir"] == "up" and bid >= a["price"]) or (a["dir"] == "down" and bid <= a["price"]):
                        fired.append((a, sym, bid, dg))
            if not fired:
                if dir_changed:
                    with self._pa_lock():
                        self._pa_save()
                return
            with self._pa_lock():
                for a, *_ in fired:
                    if a in alerts:
                        alerts.remove(a)
                self._pa_save()
            for a, sym, bid, dg in fired:
                name = self.PA_NAMES.get(a["pk"], a["pk"])
                left = sum(1 for x in alerts if x["pk"] == a["pk"])
                text = (f"CẢNH BÁO GIÁ {name} ({sym})\n- Giá đã {'lên' if a['dir'] == 'up' else 'xuống'} tới {a['price']:g} "
                        f"(hiện {bid:.{dg}f})" + (f"\n- Ghi chú: {a['note']}" if a.get("note") else "")
                        + f"\n- Còn {left} cảnh báo {name}")
                self.log("[Cảnh báo giá] " + " | ".join(text.splitlines()))
                q = getattr(self, "_telegram_queue", None)
                if q is not None and self.__dict__.get("_cm_tg_on"):
                    q.put((text, None))
        except Exception as e:
            now_m = time.monotonic()
            if now_m - self.__dict__.get("_pa_err_ts", -1e9) >= 60.0:
                self.__dict__["_pa_err_ts"] = now_m
                self._write_file_log(f"[CẢNH BÁO GIÁ] Lỗi kiểm tra cảnh báo: {e}", is_error=True)

    def _cm_protected(self) -> set:
        """Ticket lệnh / lệnh chờ copy kèo + lệnh tay mà người dùng báo GIỮ (/giu <ticket>, người dùng yêu cầu 02/12/2026):
        bot KHÔNG đóng, không chốt 50%, không hủy, không dời SL/TP. Lưu file khi là app thật (_cm_protect_path)."""
        prot = self.__dict__.get("_cm_protect_set")
        if prot is None:
            prot = set()
            path = self.__dict__.get("_cm_protect_path")
            if path:
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        prot = {int(x) for x in (json.load(f) or [])}
                except Exception:
                    prot = set()
            self.__dict__["_cm_protect_set"] = prot
        return prot

    def _cm_protect_save(self):
        path = self.__dict__.get("_cm_protect_path")
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(sorted(self._cm_protected())[-200:], f)
        except Exception as e:
            self._write_file_log(f"[GIỮ LỆNH] Không lưu được danh sách lệnh giữ: {e}", is_error=True)

    def _cm_protect_command(self, norm_txt: str):
        """Lệnh Telegram giữ lệnh: '/giu <ticket>' (hoặc 'giữ <ticket>'), '/bo_giu <ticket>' ('bỏ giữ <ticket>'), '/giu' xem
        danh sách; '/quanly <ticket>' bot nhận quản lý lệnh tay đó (11/12/2026). Trả câu trả lời; None nếu không phải lệnh này.
        Luồng nghe Telegram."""
        mq = re.match(r"^(/quanly|/quan_ly)(?:\s+#?(\d+))?$", norm_txt.strip())
        if mq:
            return self._mm_adopt_command(int(mq.group(2)) if mq.group(2) else None)
        m = re.match(r"^(/giu|giữ|/bo_giu|bỏ giữ)(?:\s+#?(\d+))?$", norm_txt.strip())
        if not m:
            m2 = re.match(r"^[#/]?(\d{5,})$", norm_txt.strip())  # chỉ gửi số lệnh / #số / /số = giữ
            if not m2:
                return None
            m = re.match(r"^(/giu) (\d+)$", "/giu " + m2.group(1))
        prot = self._cm_protected()
        add = m.group(1) in ("/giu", "giữ")
        if not m.group(2):
            if not add:
                return "Gõ /bo_giu <số lệnh>, ví dụ /bo_giu 881302323"
            return (("Lệnh đang GIỮ (bot không đụng): " + ", ".join(f"#{t}" for t in sorted(prot))) if prot
                    else "Chưa có lệnh nào được GIỮ.") + "\nGiữ thêm: gửi số lệnh (vd 881302323, #881302323, /881302323) hoặc /giu <số lệnh>. Bỏ giữ: /bo_giu <số lệnh>"
        t = int(m.group(2))
        if not add:
            if t not in prot:
                return f"Lệnh #{t} không có trong danh sách GIỮ."
            prot.discard(t)
            self._cm_protect_save()
            self.log(f"[Giữ lệnh] Bỏ giữ lệnh #{t}")
            return f"Đã BỎ GIỮ lệnh #{t}: bot quản lý lại lệnh này như bình thường."
        prot.add(t)
        self._cm_protect_save()
        self.log(f"[Giữ lệnh] Giữ lệnh #{t}: bot không đụng tới")
        found = None
        try:
            sym = str((self.__dict__.get("_sigcopy_snap") or {}).get("symbol", "") or "")
            if sym:
                pos = self._positions_get_checked(symbol=sym)
                fn = getattr(mt5, "orders_get", None)
                with self._mt5_lock:
                    ords = fn(symbol=sym) if fn else None
                if pos is not None and ords is not None:
                    found = any(p.ticket == t for p in pos) or any(o.ticket == t for o in ords)
        except Exception:
            found = None
        note = "\n(Lưu ý: hiện không thấy lệnh này đang mở hay đang chờ trên mã Vàng, kiểm tra lại số lệnh.)" if found is False else ""
        return (f"Đã GIỮ lệnh #{t}\n- Bot không đóng, không chốt 50%, không hủy, không dời SL/TP lệnh này"
                f"\n- Nút Đóng hết / Đóng-Hủy BUY, SELL / Chốt 50% / Dời BE đều bỏ qua lệnh này"
                f"\n- Bỏ giữ: /bo_giu {t}" + note)

    def _mm_adopt_command(self, t):
        """Telegram '/quanly <ticket>' (người dùng yêu cầu 11/12/2026): bot nhận quản lý 1 lệnh tay (Magic 0) kể cả lệnh có
        SL/TP từ đầu (ô 'Chỉ quản lý lệnh chưa có SL/TP' coi là lệnh bạn tự lo). Lệnh đang GIỮ thì bỏ giữ. Chỉ ghi ticket vào
        _mm_adopt; vòng _manual_be_step (luồng giao diện) nhận vào danh sách bot quản lý (lưu file). Luồng nghe Telegram."""
        if not t:
            return "Gõ /quanly <số lệnh>, ví dụ /quanly 881302323"
        found = None
        err = False
        for pk in self.MANUAL_MGR_NAMES:
            sym = (self.__dict__.get("_pa_sym_snap") or {}).get(pk) or ""
            if not sym:
                continue
            pos = self._positions_get_checked(symbol=sym)
            if pos is None:
                err = True
                continue
            hit = next((p for p in pos if p.ticket == t), None)
            if hit is not None:
                found = (pk, sym, hit)
                break
        if found is None:
            return (f"Chưa đọc được lệnh từ MT5, thử lại sau vài giây." if err
                    else f"Không thấy lệnh #{t} đang mở trên Vàng / BTC / Dầu, kiểm tra lại số lệnh.")
        pk, sym, p = found
        if int(getattr(p, "magic", -1)) != 0:
            return f"Lệnh #{t} không phải lệnh tay (Magic {getattr(p, 'magic', '?')}): /quanly chỉ dùng cho lệnh vào tay."
        notes = []
        prot = self._cm_protected()
        if t in prot:
            prot.discard(t)
            self._cm_protect_save()
            notes.append("- Đã bỏ GIỮ lệnh này")
        self.__dict__.setdefault("_mm_adopt", set()).add(t)
        mm_on = (self.__dict__.get("_mm_cfg_snap") or {}).get(pk)
        if mm_on is not None and not mm_on[0]:
            notes.append(f"- Lưu ý: quản lý lệnh tay {self.MANUAL_MGR_NAMES[pk]} đang TẮT (gõ set on để bật), bot chưa sửa lệnh")
        side = "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL"
        self.log(f"[Lệnh tay {sym}] /quanly #{t}: bot nhận quản lý lệnh {side} này")
        return (f"Bot nhận quản lý lệnh tay {side} #{t} ({sym})\n- Dời BE, trượt SL, chốt lời theo thông số Mục 3, "
                f"tính từ SL/TP hiện tại của lệnh\n- Bạn kéo SL/TP thì bot vẫn quản lý theo mức mới\n"
                f"- Thôi quản lý: /giu {t}" + ("\n" + "\n".join(notes) if notes else ""))

    def _cm_notify(self, kind: str, text: str, event: str = None):
        """Báo 1 sự kiện lệnh copy kèo (kind 'copy') / lệnh tay ('manual') lên nhật ký + Telegram (người dùng yêu cầu
        02/12/2026). Gọi được từ luồng nền: lệnh tay dùng cờ Telegram bật/tắt chụp ở luồng giao diện (_cm_tg_on)."""
        try:
            if kind == "copy":
                self._sigcopy_event(text)
                return
            self.log("[Lệnh tay] " + " | ".join(x.strip() for x in str(text).splitlines() if x.strip()))
            # Mức báo Telegram (06/12/2026): 'close' = chỉ tin đóng lệnh, 'all' = mọi tin, 'off' = không gửi
            mode = self.__dict__.get("_mm_notify_mode", "close")
            if mode == "off" or (mode == "close" and event != "close"):
                return
            q = getattr(self, "_telegram_queue", None)
            if q is not None and self.__dict__.get("_cm_tg_on"):
                q.put((text, None))
        except Exception:
            pass

    def _cm_modify_notify(self, p, sl: float, tp: float, kind: str, text: str) -> bool:
        """Sửa SL/TP 1 lệnh copy / lệnh tay, thành công thì báo (_cm_notify). Luồng nền hoặc giao diện."""
        ok = self._modify_position_sltp(p, sl, tp)
        if ok:
            self._cm_notify(kind, text)
        return ok

    def _cm_track_closed(self, kind: str, known: dict, positions: list, act: bool):
        """So lệnh đang mở với lần trước: lệnh biến mất = đã đóng -> tra lịch sử ở luồng nền rồi báo (act=True).
        known: ticket -> (chiều, giá vào, lot, mã). act=False (tính năng đang tắt): chỉ quên danh sách, không báo."""
        cur = {p.ticket: ("BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL", float(p.price_open),
                          float(getattr(p, "volume", 0.0) or 0.0), str(getattr(p, "symbol", "") or "")) for p in positions}
        gone = [(t, known[t]) for t in known if t not in cur]
        known.clear()
        if not act:
            return
        known.update(cur)
        for t, info in gone:
            threading.Thread(target=self._cm_notify_closed, args=(kind, t, info), daemon=True).start()

    def _cm_notify_closed(self, kind: str, ticket: int, info: tuple):
        """Lệnh copy / lệnh tay vừa đóng: tra deals của lệnh (chờ lịch sử MT5 tối đa ~6 giây), báo lãi/lỗ + lý do. Luồng nền.
        Lệnh đóng bằng nút Đóng hết / Đóng-Hủy BUY, SELL (KR_CPALL) không báo riêng: tin của nút đã tổng hợp."""
        side, open_p, vol, sym = info
        who = {"copy": "copy", "ss": "bot 2 đầu"}.get(kind, "tay")
        deals = None
        for _i in range(4):
            try:
                with self._mt5_lock:
                    deals = mt5.history_deals_get(position=int(ticket))
            except Exception:
                deals = None
            if deals and any(int(getattr(d, "entry", 0) or 0) in (1, 3) for d in deals):
                break
            time.sleep(2.0)
        try:
            outs = [d for d in (deals or []) if int(getattr(d, "entry", 0) or 0) in (1, 3)]
            if not outs:
                self._cm_notify(kind, f"Lệnh {who} {side} {self._sigcopy_tk(ticket)} đã đóng\n- Chưa đọc được lịch sử MT5 để tính lãi/lỗ",
                                event="close")
                return
            last = max(outs, key=lambda d: int(getattr(d, "time_msc", 0) or getattr(d, "time", 0) or 0))
            cmt = str(getattr(last, "comment", "") or "")
            if "KR_CPALL" in cmt.upper() or "KR_CPHALF" in cmt.upper():
                return
            pnl = sum(float(getattr(d, "profit", 0.0) or 0.0) + float(getattr(d, "commission", 0.0) or 0.0)
                      + float(getattr(d, "swap", 0.0) or 0.0) for d in deals)
            close_p = float(getattr(last, "price", 0.0) or 0.0)
            rs = int(getattr(last, "reason", -1) or 0)
            if rs == 4:
                gain = (close_p - open_p) if side == "BUY" else (open_p - close_p)
                why = "chạm SL đã dời BE" if gain >= -0.01 else "chạm SL"
            elif rs == 5:
                why = "chạm TP"
            elif rs == 6:
                why = "sàn cắt lệnh (Stop Out)"
            elif "KR_MTP" in cmt.upper():
                why = "bot chốt lời lệnh tay (đủ USD cài đặt)"
            elif "KR_CPTP1H" in cmt.upper():
                why = "bot chốt 50% tại TP1"
            elif "KR_P50PX" in cmt.upper():
                why = "chốt 50% theo giá Telegram"
            elif "KR_SSL" in cmt.upper():
                why = "cắt lỗ nhanh khi giá giật qua SL ban đầu"
            elif rs in (0, 1, 2):
                why = "đóng tay trên MT5"
            else:
                why = cmt or "không rõ"
            res = "LÃI" if pnl > 0.005 else ("LỖ" if pnl < -0.005 else "HÒA")
            dg = 2
            try:
                with self._mt5_lock:
                    s_inf = mt5.symbol_info(sym) if sym else None
                dg = int(getattr(s_inf, "digits", 2) or 2) if s_inf else 2
            except Exception:
                dg = 2
            sym_s = f" ({sym})" if sym and "XAU" not in sym.upper() else ""
            if kind == "manual":
                # Tin lệnh tay 1 dòng cho gọn (người dùng yêu cầu 06/12/2026)
                self._cm_notify(kind, f"{sym or 'Lệnh tay'} {side} {vol:g} #{ticket}: {res} {pnl:+.2f}$ | "
                                      f"{open_p:.{dg}f} -> {close_p:.{dg}f} | {why}", event="close")
                return
            self._cm_notify(kind, f"Đóng lệnh {who} {side} {self._sigcopy_tk(ticket)}{sym_s} ({vol:g} lot): {res} {pnl:+.2f}$\n"
                                  f"- Vào {open_p:.{dg}f} -> ra {close_p:.{dg}f}\n- Lý do: {why}", event="close")
        except Exception as e:
            self._write_file_log(f"[COPY/TAY] Lỗi báo đóng lệnh #{ticket}: {e}", is_error=True)

    def _manual_be_step(self, symbol: str, trig: float, be_plus: float, act: bool = True, sl_usd: float = 0.0,
                        tp_usd: float = 0.0, trig_price: bool = False, trail_usd: float = 0.0,
                        cover: bool = False, own_only: bool = False):
        """Lệnh vào tay (Magic = 0, cùng symbol) CÓ SL: lãi đạt trig x 1R (1R = |Entry - SL đầu tiên thấy ở vùng lỗ);
        trig_price=True (Vàng, 04/12/2026): lãi đạt trig GIÁ tính từ Entry, không cần 1R
        -> dời SL về Entry + be_plus (giữ TP). Mỗi lệnh chỉ dời 1 lần: SL đã ở Entry trở lên (bot dời hoặc người dùng tự dời)
        thì không đụng lại. Không đóng lệnh, không nới SL. act=False (mã đang tắt): chỉ đọc để hiện bảng, không sửa lệnh.
        Lệnh CHƯA có SL và sl_usd > 0 (người dùng yêu cầu 29/11, đổi sang USD 30/11): đặt SL cách Entry sao cho chạm SL
        lỗ đúng sl_usd USD theo lot của lệnh (BUY dưới, SELL trên), 1 lần mỗi lệnh (người dùng bỏ SL đó thì không đặt lại);
        giá đã đi ngược quá mức đó thì không đặt, chỉ báo.
        tp_usd > 0 (người dùng yêu cầu 30/11): lệnh nào lãi (cột Profit MT5) >= tp_usd USD thì bot đóng lệnh đó (KR_MTP).
        Trạng thái nhớ RIÊNG từng symbol. Trả danh sách dòng (dict) cho bảng tab LỆNH TAY; None nếu đọc lệnh MT5 lỗi."""
        raw = self._positions_get_checked(symbol=symbol) if symbol else []
        if raw is None:
            return None
        kind = "manual"
        _lbl = "Lệnh tay"
        _lbl_l = "lệnh tay"
        manual = [p for p in raw if getattr(p, "magic", None) == 0]
        all_open = {p.ticket for p in raw}
        st = self.__dict__.setdefault("_manual_be_state", {}).setdefault(symbol, {"r": {}, "done": set(), "moved": set()})
        r_map, done, moved = st["r"], st["done"], st["moved"]
        sl_req, sl_done, warned = st.setdefault("sl_req", set()), st.setdefault("sl_done", set()), st.setdefault("warned", set())
        open_t = {p.ticket for p in manual}
        for t in [t for t in r_map if t not in open_t]:
            r_map.pop(t, None)
        for s_ in (done, moved, sl_req, sl_done, warned):
            s_.intersection_update(open_t)
        tp_try_ = st.get("tp_try", {})
        for t in [t for t in tp_try_ if t not in open_t]:
            tp_try_.pop(t, None)
        for _mp in ("tr_log_ts", "sl_close_try", "tr_send_ts"):
            m_ = st.get(_mp, {})
            for t in [t for t in m_ if t not in open_t]:
                m_.pop(t, None)
        # Báo Telegram khi lệnh tay đóng (người dùng yêu cầu 02/12/2026; chỉ khi mã đang BẬT quản lý)
        self._cm_track_closed(kind, st.setdefault("known", {}), manual, act)
        if not manual:
            return []
        tols = self._get_symbol_tolerances(symbol)
        eps_eq = tols.get("eps_equal", 0.05)
        min_stop_d = tols.get("min_stop_dist", 0.0)
        with self._mt5_lock:
            sym_info = mt5.symbol_info(symbol)
        digits = sym_info.digits if sym_info else 2
        # USD lãi/lỗ khi giá đi 1 đơn vị giá với 1 lot (vàng Exness: 100 USD); 0 = không đọc được
        try:
            t_size = float(getattr(sym_info, "trade_tick_size", 0.0) or 0.0)
            t_val = float(getattr(sym_info, "trade_tick_value_loss", 0.0) or 0.0) or float(getattr(sym_info, "trade_tick_value", 0.0) or 0.0)
            usd_per_price_lot = (t_val / t_size) if t_size > 0 and t_val > 0 else 0.0
        except (TypeError, ValueError):
            usd_per_price_lot = 0.0
        is_ui_thread = (threading.current_thread() is threading.main_thread())
        # Chỉ quản lý lệnh chưa có SL/TP (người dùng yêu cầu 06/12/2026): lần đầu thấy lệnh có SL hoặc TP (người dùng tự
        # đặt) -> bot không đụng. Lệnh bot đang quản lý mà bạn kéo SL/TP -> bot VẪN quản lý theo mức mới (người dùng yêu cầu
        # 11/12/2026, trước đây bot thôi quản lý); muốn bot thôi đụng lệnh đó thì dùng /giu <ticket>.
        # Luôn theo dõi (cả khi ô tắt) để bật ô lên vẫn phân biệt đúng; chỉ áp dụng khi own_only.
        mg = self._mm_managed_map()
        hands_set = st.setdefault("hands", set())
        hands_set.intersection_update(open_t)
        hands_log = st.setdefault("hands_log", set())
        hands_log.intersection_update(open_t)
        tol_px = 1.5 * (10 ** -digits)
        mg_changed = False
        adopt = self.__dict__.get("_mm_adopt")
        for q in manual:
            key, qsl, qtp = str(q.ticket), float(getattr(q, "sl", 0.0) or 0.0), float(getattr(q, "tp", 0.0) or 0.0)
            if adopt and q.ticket in adopt:
                # Telegram /quanly (11/12/2026): nhận vào danh sách bot quản lý với SL/TP hiện tại, kể cả lệnh có SL/TP từ đầu
                adopt.discard(q.ticket)
                mg[key] = {"sym": symbol, "sl": qsl, "tp": qtp, "pend": []}
                hands_set.discard(q.ticket)
                hands_log.discard(q.ticket)
                mg_changed = True
                continue
            rec = mg.get(key)
            if rec is None:
                if q.ticket not in hands_set:
                    if qsl <= 0 and qtp <= 0:
                        mg[key] = {"sym": symbol, "sl": 0.0, "tp": 0.0, "pend": []}
                        mg_changed = True
                    else:
                        hands_set.add(q.ticket)
                continue
            sl_ok = abs(qsl - rec["sl"]) <= tol_px
            pend_hit = None if sl_ok else next((x for x in rec["pend"] if abs(qsl - x) <= tol_px), None)
            if (sl_ok or pend_hit is not None) and abs(qtp - rec["tp"]) <= tol_px:
                if pend_hit is not None:
                    rec["sl"], rec["pend"] = qsl, []
                    mg_changed = True
            else:
                rec["sl"], rec["tp"], rec["pend"] = qsl, qtp, []
                mg_changed = True
                if own_only and q.ticket not in hands_log:
                    hands_log.add(q.ticket)
                    self.log(f"[{_lbl} {symbol}] {_lbl} #{q.ticket}: bạn tự kéo SL/TP -> bot vẫn quản lý theo mức mới "
                             f"(muốn bot thôi đụng lệnh này: /giu {q.ticket})")
        for k in [k for k, r in mg.items() if r.get("sym") == symbol and int(k) not in all_open]:
            mg.pop(k, None)
            mg_changed = True
        if mg_changed:
            self._mm_managed_save()
        hands = set(hands_set) if own_only else set()
        # Lệnh lãi gánh SL lệnh vào sau (người dùng yêu cầu 06/12/2026): mỗi chiều, lệnh lãi nhiều nhất kéo SL lên khóa
        # số lãi = tổng USD các lệnh tay khác cùng chiều sẽ lỗ nếu chạm SL (+ BE+). Lãi chưa đủ thì chờ, không kéo nửa chừng.
        cover_cand, cover_note = {}, {}
        if cover and act and usd_per_price_lot > 0:
            prot_ = self._cm_protected() | hands
            for buy_side in (True, False):
                grp = [q for q in manual if (q.type == mt5.POSITION_TYPE_BUY) == buy_side and q.ticket not in prot_
                       and float(getattr(q, "volume", 0.0) or 0.0) > 0]
                if len(grp) < 2:
                    continue
                mv = lambda q: ((q.price_current - q.price_open) if buy_side else (q.price_open - q.price_current))
                top = max(grp, key=lambda q: mv(q) * float(q.volume))
                risk, unknown = 0.0, False
                for q in grp:
                    if q is top:
                        continue
                    qsl = float(getattr(q, "sl", 0.0) or 0.0)
                    if qsl > 0:
                        loss_d = (q.price_open - qsl) if buy_side else (qsl - q.price_open)
                        if loss_d > eps_eq * 0.5:
                            risk += loss_d * float(q.volume) * usd_per_price_lot
                    elif sl_usd > 0 and q.ticket not in sl_done:
                        risk += sl_usd
                    else:
                        unknown = True
                if unknown:
                    cover_note[top.ticket] = " | lệnh vào sau chưa có SL, chưa gánh được"
                    continue
                # Lệnh bot tự đặt SL vẫn gánh được; chỉ bỏ qua lệnh người dùng đã XÓA SL bot đặt (sửa 07/12/2026)
                if risk <= 0 or (float(getattr(top, "sl", 0.0) or 0.0) <= 0 and top.ticket in sl_done):
                    continue
                lock_d = risk / (float(top.volume) * usd_per_price_lot) + be_plus
                cand = round((top.price_open + lock_d) if buy_side else (top.price_open - lock_d), digits)
                tsl = float(getattr(top, "sl", 0.0) or 0.0)
                better = (tsl <= 0) or (cand > tsl + eps_eq * 0.5 if buy_side else cand < tsl - eps_eq * 0.5)
                if not better:
                    continue
                room = (cand <= top.price_current - min_stop_d) if buy_side else (cand >= top.price_current + min_stop_d)
                if room:
                    cover_cand[top.ticket] = (cand, risk, lock_d)
                else:
                    cover_note[top.ticket] = f" | chờ đủ lãi để gánh {risk:.2f} USD của lệnh vào sau"
        rows = []
        for p in manual:
            is_buy = (p.type == mt5.POSITION_TYPE_BUY)
            sl = float(getattr(p, "sl", 0.0) or 0.0)
            at_be = self._is_pos_at_be(p, eps_eq)
            one_r = r_map.get(p.ticket)
            if one_r is None and sl > 0 and not at_be and abs(p.price_open - sl) > eps_eq:
                one_r = r_map[p.ticket] = abs(p.price_open - sl)
            move = (p.price_current - p.price_open) if is_buy else (p.price_open - p.price_current)
            cur_r = (move / one_r) if one_r else None
            target = round((p.price_open + be_plus) if is_buy else (p.price_open - be_plus), digits)
            side = "BUY" if is_buy else "SELL"
            if sl > 0 and p.ticket in sl_req:
                sl_req.discard(p.ticket)
                sl_done.add(p.ticket)  # sàn đã nhận SL bot tự đặt
            profit = float(getattr(p, "profit", 0.0) or 0.0)
            vol = float(getattr(p, "volume", 0.0) or 0.0)
            sl_dist = (sl_usd / (vol * usd_per_price_lot)) if (sl_usd > 0 and vol > 0 and usd_per_price_lot > 0) else 0.0
            # Trượt SL theo lãi USD (người dùng yêu cầu 06/12/2026): mỗi bậc trail_usd USD -> bậc 1 SL về Entry + BE+,
            # bậc k >= 2 SL khóa (k - 1) x trail_usd USD; chỉ nhích theo chiều có lãi, không lùi; tính theo giá (không tính phí/swap)
            tr_target = None
            step_d = (trail_usd / (vol * usd_per_price_lot)) if (trail_usd > 0 and vol > 0 and usd_per_price_lot > 0) else 0.0
            # Lệnh bot tự đặt SL (ô SL tự đặt) vẫn trượt; chỉ bỏ qua lệnh người dùng đã XÓA SL bot đặt (sửa 06/12/2026:
            # trước đây mọi lệnh bot tự đặt SL đều bị loại -> không bao giờ trượt)
            # Có ô Chốt lời + trượt SL (người dùng yêu cầu 08/12/2026): chạm Chốt lời KHÔNG đóng, chỉ trượt SAU mốc đó:
            # lãi Chốt lời + k bậc -> SL khóa Chốt lời + (k - 1) bậc (VD TP 50, bậc 10: lãi 60 khóa 50, lãi 70 khóa 60)
            tp_d = (tp_usd / (vol * usd_per_price_lot)) if (tp_usd > 0 and vol > 0 and usd_per_price_lot > 0) else 0.0
            tr_need_usd = 0.0
            if act and step_d > 0 and not (sl <= 0 and p.ticket in sl_done):
                k_step = lock_d = None
                if tp_d > 0:
                    if move >= tp_d + step_d:
                        k_step = int((move - tp_d) / step_d + 1e-9)
                        lock_d = tp_d + (k_step - 1) * step_d
                elif move >= step_d:
                    k_step = int(move / step_d + 1e-9)
                    lock_d = max(be_plus, (k_step - 1) * step_d)
                if k_step is not None:
                    cand = round((p.price_open + lock_d) if is_buy else (p.price_open - lock_d), digits)
                    better = (sl <= 0) or (cand > sl + eps_eq * 0.5 if is_buy else cand < sl - eps_eq * 0.5)
                    room = (cand <= p.price_current - min_stop_d) if is_buy else (cand >= p.price_current + min_stop_d)
                    if better and room:
                        tr_target = (cand, k_step, lock_d)
                        tr_need_usd = (tp_usd if tp_d > 0 else 0.0) + k_step * trail_usd
            if p.ticket in cover_cand:
                c_cand, c_risk, c_lock = cover_cand[p.ticket]
                if tr_target is None or (c_cand > tr_target[0] if is_buy else c_cand < tr_target[0]):
                    tr_target = (c_cand, None, c_lock, c_risk)
            if p.ticket in self._cm_protected():
                status = "Lệnh GIỮ: bot không đụng (/bo_giu để bỏ)"
            elif p.ticket in hands:
                status = "Lệnh bạn tự đặt/sửa SL hoặc TP: bot không đụng"
            elif act and tp_usd > 0 and profit >= tp_usd and step_d <= 0:  # trượt SL bật thì chạm Chốt lời không đóng (08/12)
                status = f"Lãi {profit:.2f} USD >= {tp_usd:g} USD -> đang chốt lời"
                tp_try = st.setdefault("tp_try", {})
                now_m = time.monotonic()
                if now_m - tp_try.get(p.ticket, -1e9) >= 10.0:  # đóng lỗi (vd sàn từ chối) thì 10 giây sau mới thử lại
                    tp_try[p.ticket] = now_m
                    log_pre = f"[{_lbl} {symbol}] Chốt lời {_lbl_l} {side} #{p.ticket} (lãi >= {tp_usd:g} USD): "
                    if is_ui_thread:
                        self._dispatch_pos_action_async(("MANUAL_TP", p.ticket), self._close_single_pos, p, "MTP",
                                                        log_prefix=log_pre)
                    else:
                        ok, msg = self._close_single_pos(p, "MTP")
                        if ok:
                            self.log(f"{log_pre}{msg}")
            elif tr_target is not None:
                cand, k_step, lock_d = tr_target[:3]
                lock_usd = lock_d * vol * usd_per_price_lot
                if k_step is None:
                    status = f"Gánh SL lệnh vào sau: SL về {cand:.{digits}f}"
                    log_m = (f"[{_lbl} {symbol}] {_lbl} {side} #{p.ticket} gánh SL lệnh vào sau: SL {cand:.{digits}f} "
                             f"(khóa khoảng {lock_usd:.2f} USD, bù {tr_target[3]:.2f} USD lỗ nếu lệnh vào sau chạm SL)")
                else:
                    after_tp = tp_d > 0
                    status = f"Trượt SL {'sau Chốt lời ' if after_tp else ''}bậc {k_step}: SL về {cand:.{digits}f}"
                    log_m = (f"[{_lbl} {symbol}] Trượt SL {_lbl_l} {side} #{p.ticket} {'sau Chốt lời ' if after_tp else ''}bậc {k_step} "
                             f"(lãi >= {tr_need_usd:g} USD) -> SL {cand:.{digits}f}"
                             + (" (Entry + BE+)" if (k_step == 1 and not after_tp) else f" (khóa khoảng {lock_usd:.2f} USD)"))
                if k_step == 1 and tp_d <= 0:
                    moved.add(p.ticket)
                self._mm_expect(p.ticket, cand)
                if is_ui_thread:
                    self._dispatch_pos_action_async(("MANUAL_TRAIL", p.ticket), self._modify_position_sltp, p, cand, p.tp,
                                                    log_msg=log_m)
                elif self._modify_position_sltp(p, cand, p.tp):
                    self.log(log_m)
            elif sl <= 0:
                sl_target = round((p.price_open - sl_dist) if is_buy else (p.price_open + sl_dist), digits)
                if p.ticket in sl_done:
                    status = "Bạn đã bỏ SL bot đặt - bot không đặt lại"
                elif not act:
                    status = "Không có SL - mã đang TẮT"
                elif sl_usd <= 0:
                    status = "Không có SL - bot bỏ qua (SL tự đặt = 0)"
                elif sl_dist <= 0:
                    status = "Không có SL - không đọc được giá trị lot từ MT5, chưa đặt được SL"
                elif (is_buy and sl_target >= p.price_current - min_stop_d) or ((not is_buy) and sl_target <= p.price_current + min_stop_d):
                    status = f"Không có SL, lệnh đã lỗ quá {sl_usd:g} USD - không đặt được, hãy tự đặt SL"
                    if p.ticket not in warned:
                        warned.add(p.ticket)
                        self.log(f"[{_lbl} {symbol}] {_lbl} {side} #{p.ticket} chưa có SL nhưng đã lỗ quá "
                                 f"{sl_usd:g} USD -> bot KHÔNG đặt được SL tự động, hãy tự đặt SL")
                else:
                    log_m = (f"[{_lbl} {symbol}] {_lbl} {side} #{p.ticket} chưa có SL -> đặt SL lỗ {sl_usd:g} USD "
                             f"(cách Entry {sl_dist:.{digits}f} giá, SL {sl_target:.{digits}f})")
                    sl_req.add(p.ticket)
                    self._mm_expect(p.ticket, sl_target)
                    status = f"Chưa có SL -> đang đặt SL {sl_target:.{digits}f}"
                    tg_m = f"Đặt SL {_lbl_l} {side} #{p.ticket} ({symbol})\n- SL {sl_target:.{digits}f}, chạm là lỗ khoảng {sl_usd:g}$"
                    if is_ui_thread:
                        self._dispatch_pos_action_async(("MANUAL_SL", p.ticket), self._cm_modify_notify, p, sl_target, p.tp, kind, tg_m)
                    else:
                        self._cm_modify_notify(p, sl_target, p.tp, kind, tg_m)
            elif p.ticket in done or at_be:
                done.add(p.ticket)
                status = ("Bot đã dời SL về BE+, không đụng lại" if p.ticket in moved
                          else "SL đã ở Entry trở lên - bot không đụng")
            elif one_r is None and not trig_price:
                status = "SL quá sát Entry - bỏ qua"
            elif not act:
                status = "Đang TẮT - bot không sửa lệnh"
            elif (move < trig) if trig_price else (cur_r < trig):
                status = f"Chờ lãi {trig:g} giá" if trig_price else f"Chờ đạt {trig:g}R"
            elif (is_buy and target >= p.price_current - min_stop_d) or ((not is_buy) and target <= p.price_current + min_stop_d):
                status = f"Đủ {trig:g} giá, chờ giá cách mức BE+ đủ xa" if trig_price else f"Đủ {trig:g}R, chờ giá cách mức BE+ đủ xa"
            else:
                gain_txt = f"{move:.{digits}f} giá" if trig_price else f"{cur_r:.2f}R"
                log_m = (f"[{_lbl} {symbol} lãi {gain_txt}] Dời SL {_lbl_l} {side} #{p.ticket} về Entry+{be_plus:g} "
                         f"({target:.{digits}f})" + ("" if trig_price else f", 1R = {one_r:g} giá"))
                moved.add(p.ticket)
                self._mm_expect(p.ticket, target)
                status = f"Đang dời SL về {target:.{digits}f}"
                tg_m = (f"Dời BE {_lbl_l} {side} #{p.ticket} ({symbol})\n- SL về {target:.{digits}f} (Entry+{be_plus:g}), "
                        f"lãi đạt {gain_txt}")
                if is_ui_thread:
                    self._dispatch_pos_action_async(("MANUAL_BE", p.ticket), self._cm_modify_notify, p, target, p.tp, kind, tg_m)
                elif self._cm_modify_notify(p, target, p.tp, kind, tg_m):
                    done.add(p.ticket)
            if p.ticket in cover_note and p.ticket not in self._cm_protected():
                status += cover_note[p.ticket]
            if (act and tp_d > 0 and step_d > 0 and tr_target is None and move >= tp_d
                    and p.ticket not in hands and p.ticket not in self._cm_protected()):
                status += f" | đã đạt Chốt lời {tp_usd:g} USD, giữ lệnh chờ lãi thêm để trượt SL"
            rows.append({"ticket": p.ticket, "symbol": symbol, "time": int(getattr(p, "time", 0) or 0),
                         "type": "BUY" if is_buy else "SELL",
                         "volume": float(getattr(p, "volume", 0.0) or 0.0), "price_open": p.price_open,
                         "price_current": p.price_current, "sl": sl, "tp": float(getattr(p, "tp", 0.0) or 0.0),
                         "profit": float(getattr(p, "profit", 0.0) or 0.0), "one_r": one_r, "cur_r": cur_r,
                         "status": status, "digits": digits})
        return rows

    def _mbs_lock(self):
        """Khóa chung cho _manual_be_step (16/12/2026): mọi lần chạy dùng chung trạng thái (_manual_be_state, danh sách lệnh
        bot quản lý) -> chạy lần lượt, không chạy chồng."""
        lk = self.__dict__.get("_mbs_lk")
        if lk is None:
            lk = self.__dict__.setdefault("_mbs_lk", threading.RLock())
        return lk

    def _manual_mgr_tick(self):
        """Luồng giao diện mỗi giây: chờ tối đa 0.3 giây nếu lần quản lý lệnh trước chưa xong, quá thì để nhịp sau."""
        lk = self._mbs_lock()
        if not lk.acquire(timeout=0.3):
            return
        try:
            self._manual_mgr_tick_body()
        finally:
            lk.release()

    def _manual_mgr_tick_body(self):
        """Mỗi giây từ _realtime_tick_loop (luồng giao diện). Mã đang tắt và không mở xem tab -> không đọc MT5 cho mã đó."""
        try:
            if not hasattr(self, "manual_mgr_vars"):
                return
            try:
                self.__dict__["_cm_tg_on"] = bool(self.telegram_enabled_var.get())  # cho tin lệnh tay gửi từ luồng nền
            except Exception:
                self.__dict__["_cm_tg_on"] = False
            try:
                self.__dict__["_mm_notify_mode"] = self.MANUAL_NOTIFY_CODES.get(str(self.manual_notify_var.get()), "close")
            except Exception:
                pass
            visible = self._manual_tab_visible()
            all_rows, parts, errs, any_on, read_err = [], [], [], False, False
            done_syms = set()
            for pk in self.MANUAL_MGR_DEFAULTS:
                enabled, trig, be_plus, sl_usd, tp_usd, err = self._manual_mgr_cfg(pk)
                trail_usd, err_tr = self._mm_trail_usd(pk)
                err = "; ".join(x for x in (err, err_tr) if x)
                self.__dict__.setdefault("_mm_trail_snap", {})[pk] = trail_usd
                cover = self._mm_cover(pk)
                self.__dict__.setdefault("_mm_cover_snap", {})[pk] = cover
                own_only = self._mm_own_only(pk)
                self.__dict__.setdefault("_mm_own_snap", {})[pk] = own_only
                # Bản chụp cho lệnh Telegram 'set' (luồng nghe không đọc ô Tk)
                self.__dict__.setdefault("_mm_cfg_snap", {})[pk] = (enabled, trig, be_plus, sl_usd, tp_usd)
                self._pip_size(pk)  # bản chụp cỡ pip cho lệnh Telegram 'set be' (11/12/2026)
                name = self.MANUAL_MGR_NAMES.get(pk, pk)
                symbol = self._manual_mgr_symbol(pk)
                self.__dict__.setdefault("_pa_sym_snap", {})[pk] = symbol  # cho lệnh Telegram 'cb' (luồng nghe)
                any_on = any_on or enabled
                parts.append(f"{name} {symbol or '---'}: " + (
                    f"BẬT, lãi {self._mm_trig_text(pk, trig)} dời SL về Entry+{be_plus:g}"
                    + (f", chưa có SL thì đặt SL lỗ {sl_usd:g} USD" if sl_usd > 0 else "")
                    + (f", trượt SL mỗi {trail_usd:g} USD lãi" if trail_usd > 0 else "")
                    + (", lệnh lãi gánh SL lệnh vào sau" if cover else "")
                    + (", chỉ quản lý lệnh chưa có SL/TP" if own_only else "")
                    + (f", lãi {tp_usd:g} USD thì chốt" if tp_usd > 0 else "") if enabled else "TẮT"))
                if err:
                    errs.append(f"{name}: {err}")
                if (not enabled and not visible) or not symbol or symbol in done_syms:
                    continue
                done_syms.add(symbol)
                rows = self._manual_be_step(symbol, trig, be_plus, act=enabled, sl_usd=sl_usd, tp_usd=tp_usd,
                                            trig_price=self._mm_trig_price(pk), trail_usd=trail_usd, cover=cover,
                                            own_only=own_only)
                if rows is None:
                    read_err = True
                else:
                    all_rows.extend(rows)
            if visible:
                head = " | ".join(parts)
                head += (" | Không đọc được lệnh từ MT5, thử lại sau 1 giây" if read_err
                         else f" | {len(all_rows)} lệnh tay đang mở")
                if errs:
                    head += " | " + "; ".join(errs)
                fg = "#f59e0b" if errs else (GREEN_UP if any_on else "#94a3b8")
                self._manual_tab_render(None if read_err and not all_rows else all_rows, head, fg)
        except Exception as e:
            now_m = time.monotonic()
            if now_m - self.__dict__.get("_manual_be_err_ts", -1e9) >= 60.0:
                self.__dict__["_manual_be_err_ts"] = now_m
                self._write_file_log(f"[LỆNH TAY] Lỗi quản lý lệnh vào tay: {e}", is_error=True)

    def _manual_mgr_on_change(self, *_a):
        """Bấm ô bật/tắt hoặc sửa ô số trên tab LỆNH TAY: lưu cài đặt và vẽ lại bảng ngay."""
        if self._loading_settings:
            return
        self.save_user_settings()
        last = self.__dict__.setdefault("_manual_mgr_last_on", {})
        for pk in self.MANUAL_MGR_DEFAULTS:
            on, trig, be_plus, sl_usd, tp_usd, _ = self._manual_mgr_cfg(pk)
            if last.get(pk) is not None and last.get(pk) != on:
                name = self.MANUAL_MGR_NAMES.get(pk, pk)
                self.log(f"[Lệnh tay] {'ĐÃ BẬT' if on else 'ĐÃ TẮT'} quản lý lệnh vào tay {name}"
                         + (f" (lãi {self._mm_trig_text(pk, trig)} thì dời SL về Entry+{be_plus:g}"
                            + (f"; chưa có SL thì đặt SL lỗ {sl_usd:g} USD" if sl_usd > 0 else "")
                            + (f"; lãi {tp_usd:g} USD thì chốt" if tp_usd > 0 else "") + ")" if on else ""))
            last[pk] = on
        self._manual_mgr_tick()

    def _build_menu_manual_sigcopy(self, menu_body):
        """Menu trái Mục 3 (Lệnh tay) và Mục 4 (Copy kèo): ô cài đặt chuyển từ 2 tab dưới lên menu (người dùng yêu cầu
        01/12/2026). Dùng chung biến manual_mgr_vars / sigcopy_vars, đổi ô là lưu ngay như trước (không theo nút Lưu,
        không theo ổ khóa thông số, không xuất/nhập theo tab)."""
        def _row(parent, label, hkey):
            row = tk.Frame(parent, bg=PANEL_BG)
            row.pack(fill=tk.X, pady=2)
            lf = tk.Frame(row, bg=PANEL_BG)
            lf.pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(lf, text=label, bg=PANEL_BG, fg=TEXT_MAIN, font=("Segoe UI", 8), anchor="w").pack(side=tk.LEFT)
            if hkey and hkey in PARAM_HELP_GUIDE:
                self._create_help_badge(lf, hkey)
            return row

        def _entry(parent, label, var, hkey, on_change, width=8, pip_pk=None, hint=None):
            # pip_pk (11/12/2026): ô hiện / nhận số pip của mã đó, biến thật vẫn là giá
            # hint (14/12/2026): dòng chữ mờ quy đổi ra giá nằm ngay bên dưới ô
            wrap = tk.Frame(parent, bg=PANEL_BG)
            wrap.pack(fill=tk.X, pady=2)
            row_ = tk.Frame(wrap, bg=PANEL_BG)
            row_.pack(fill=tk.X)
            lf = tk.Frame(row_, bg=PANEL_BG)
            lf.pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(lf, text=label, bg=PANEL_BG, fg=TEXT_MAIN, font=("Segoe UI", 8), anchor="w").pack(side=tk.LEFT)
            if hkey and hkey in PARAM_HELP_GUIDE:
                self._create_help_badge(lf, hkey)
            ent = tk.Entry(row_, textvariable=var, bg="#10141d", fg=TEXT_MAIN, insertbackground=TEXT_MAIN,
                           relief=tk.FLAT, font=("Consolas", 8), width=width, justify="center")
            ent.pack(side=tk.RIGHT)
            _commit = self._bind_buffered_entry(
                ent, var, scale=((lambda _pk=pip_pk: self._pip_size(_pk)) if pip_pk else None))
            if pip_pk:
                self._pip_hint(wrap, var, ent=ent, pip_pk=pip_pk)
            elif hint:
                self._attach_price_hint(wrap, var, ent, hint)
            ent.bind("<FocusOut>", lambda e: (_commit(), on_change(e)))
            ent.bind("<Return>", lambda e: (_commit(), on_change(e)))
            return ent

        def _combo(parent, label, var, values, hkey, on_change, width):
            cb = ttk.Combobox(_row(parent, label, hkey), textvariable=var, values=values, state="readonly",
                              width=width, font=("Segoe UI", 8))
            cb.pack(side=tk.RIGHT)
            cb.bind("<<ComboboxSelected>>", on_change)

        def _check(parent, text, var, hkey, on_change):
            row = tk.Frame(parent, bg=PANEL_BG)
            row.pack(fill=tk.X, pady=(4, 2))
            tk.Checkbutton(row, text=text, variable=var, bg=PANEL_BG, fg=GOLD_ACCENT, selectcolor=BG_DARK,
                           activebackground=PANEL_BG, font=("Segoe UI", 8, "bold"), anchor="w",
                           command=on_change).pack(side=tk.LEFT)
            if hkey and hkey in PARAM_HELP_GUIDE:
                self._create_help_badge(row, hkey)

        def _note(parent, text):
            tk.Label(parent, text=text, bg=PANEL_BG, fg="#64748b", font=("Segoe UI", 7, "italic"), justify=tk.LEFT,
                     anchor="w", wraplength=420).pack(fill=tk.X, pady=(2, 4))

        sec6 = CollapsibleSection(menu_body, "3. Lệnh tay (quản lý lệnh bạn tự vào)", initially_open=False,
                                  group_list=self.accordion_sections)
        on_m = self._manual_mgr_on_change

        def _opt(parent, text, var, hkey, on_change):
            """Ô tích tùy chọn trong thẻ mã: chữ thường (không đậm, không màu vàng) để không lẫn với ô Bật của mã."""
            row = tk.Frame(parent, bg=PANEL_BG)
            row.pack(fill=tk.X, pady=1)
            tk.Checkbutton(row, text=text, variable=var, bg=PANEL_BG, fg=TEXT_MAIN, selectcolor=BG_DARK,
                           activebackground=PANEL_BG, font=("Segoe UI", 8), anchor="w",
                           command=on_change).pack(side=tk.LEFT)
            if hkey and hkey in PARAM_HELP_GUIDE:
                self._create_help_badge(row, hkey)

        # Mỗi mã 1 thẻ có viền + thanh tiêu đề màu riêng (người dùng yêu cầu 06/12/2026: khó phân biệt Vàng / BTC / Dầu)
        mm_colors = {"XAUUSD": "#facc15", "BTCUSD": "#fb923c", "USOIL": "#38bdf8"}
        hdr_bg = "#1b2230"
        for pk in self.MANUAL_MGR_DEFAULTS:
            v = self.manual_mgr_vars[pk]
            acc = mm_colors.get(pk, GOLD_ACCENT)
            card = tk.Frame(sec6.content, bg=PANEL_BG, highlightthickness=1, highlightbackground="#334155",
                            highlightcolor="#334155")
            card.pack(fill=tk.X, pady=(6, 2))
            hdr = tk.Frame(card, bg=hdr_bg)
            hdr.pack(fill=tk.X)
            tk.Frame(hdr, bg=acc, width=4).pack(side=tk.LEFT, fill=tk.Y)
            tk.Label(hdr, text=self.MANUAL_MGR_NAMES.get(pk, pk).upper(), bg=hdr_bg, fg=acc,
                     font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=(8, 4), pady=4)
            tk.Label(hdr, text=pk, bg=hdr_bg, fg="#94a3b8",
                     font=("Segoe UI", 8)).pack(side=tk.LEFT)
            badge = self._create_help_badge(hdr, "manual_be")
            badge.pack_forget()
            badge.config(bg=hdr_bg)
            badge.pack(side=tk.RIGHT, padx=(0, 6))
            st_lbl = tk.Label(hdr, bg=hdr_bg, font=("Segoe UI", 8, "bold"), width=8, anchor="e")
            tk.Checkbutton(hdr, text="Bật", variable=v["enabled"], bg=hdr_bg, fg=TEXT_MAIN, selectcolor=BG_DARK,
                           activebackground=hdr_bg, activeforeground=TEXT_MAIN, font=("Segoe UI", 8, "bold"),
                           command=on_m).pack(side=tk.RIGHT)
            st_lbl.pack(side=tk.RIGHT, padx=(0, 2))

            def _paint(*_a, _v=v["enabled"], _l=st_lbl):
                try:
                    on = bool(_v.get())
                    _l.config(text="ĐANG BẬT" if on else "ĐANG TẮT", fg=GREEN_UP if on else "#64748b")
                except Exception:
                    pass
            _paint()
            try:
                v["enabled"].trace_add("write", _paint)
            except Exception:
                pass
            body = tk.Frame(card, bg=PANEL_BG)
            body.pack(fill=tk.X, padx=(10, 6), pady=(3, 5))
            if "symbol" in v:
                ent_sym_m = _entry(body, "Mã trên MT5:", v["symbol"], "manual_symbol", on_m, 10)
                def _on_mm_sym(*_a):
                    self.__dict__.get("_hint_upl_cache", {}).clear()
                    self._refresh_all_price_hints()
                v["symbol"].trace_add("write", _on_mm_sym)
                if getattr(ent_sym_m, "_kr_buf", None) is not None:
                    ent_sym_m._kr_buf.trace_add("write", _on_mm_sym)
            # Ô Mục 3/4 gõ theo pip (người dùng yêu cầu 11/12/2026): cỡ 1 pip mỗi mã tùy sàn
            ent_pip_m = _entry(body, "1 pip = ? giá:", v["pip"], "manual_pip", on_m)
            v["pip"].trace_add("write", self._pip_refresh_all)
            if getattr(ent_pip_m, "_kr_buf", None) is not None:
                ent_pip_m._kr_buf.trace_add("write", self._refresh_all_price_hints)
            _mm_sym_fn = (lambda _pk=pk: self._manual_mgr_symbol(_pk))
            if self._mm_trig_price(pk):
                _entry(body, "Dời BE khi lãi (pip):", v["trigger_r"], "manual_be_trigger_price", on_m, pip_pk=pk)
            else:
                _entry(body, "Mức kích hoạt dời BE (R):", v["trigger_r"], "manual_be_trigger_r", on_m,
                       hint={"mode": "r", "pk": pk})
            _entry(body, "BE+ (pip):", v["be_plus"], "manual_be_plus", on_m, pip_pk=pk)
            _entry(body, "SL tự đặt nếu chưa có (USD, 0=Tắt):", v["sl_usd"], "manual_auto_sl", on_m,
                   hint={"mode": "usd", "pk": pk, "symbol_fn": _mm_sym_fn, "zero_off": True})
            _entry(body, "Chốt lời (USD, 0=Tắt):", v["tp_usd"], "manual_tp_usd", on_m,
                   hint={"mode": "usd", "pk": pk, "symbol_fn": _mm_sym_fn, "zero_off": True})
            _entry(body, "Trượt SL mỗi bậc lãi (USD, 0=Tắt):", v["trail_usd"], "manual_trail_usd", on_m,
                   hint={"mode": "usd", "pk": pk, "symbol_fn": _mm_sym_fn, "zero_off": True})
            tk.Frame(body, bg="#273244", height=1).pack(fill=tk.X, pady=(4, 2))
            _opt(body, "Lệnh lãi gánh SL lệnh vào sau", v["cover"], "manual_cover", on_m)
            _opt(body, "Chỉ quản lý lệnh chưa có SL/TP", v["own_only"], "manual_own_only", on_m)
        # Cài đặt chung cho cả 3 mã
        common = tk.Frame(sec6.content, bg=PANEL_BG, highlightthickness=1, highlightbackground="#334155",
                          highlightcolor="#334155")
        common.pack(fill=tk.X, pady=(6, 2))
        tk.Label(common, text="CÀI ĐẶT CHUNG (cả 3 mã)", bg=hdr_bg, fg="#cbd5e1", font=("Segoe UI", 8, "bold"),
                 anchor="w").pack(fill=tk.X, ipady=3, ipadx=8)
        common_body = tk.Frame(common, bg=PANEL_BG)
        common_body.pack(fill=tk.X, padx=(10, 6), pady=(3, 5))
        _combo(common_body, "Báo Telegram lệnh tay:", self.manual_notify_var, list(self.MANUAL_NOTIFY_MODES),
               "manual_notify", on_m, 18)
        _note(sec6.content, "Chỉ xét lệnh bạn tự vào trên MT5/điện thoại (Magic = 0). Đổi ô là lưu ngay. "
                            "Bảng lệnh và trạng thái xem ở tab LỆNH TAY phía dưới.")

        sec7 = CollapsibleSection(menu_body, "4. Copy kèo Telegram", initially_open=False, group_list=self.accordion_sections)
        sv, on_s = self.sigcopy_vars, self._sigcopy_on_change
        _check(sec7.content, "BẬT copy kèo (Vàng)", sv["enabled"], "sigcopy_enabled", on_s)
        _entry(sec7.content, "ID nhóm bắn kèo (trống = chỉ kèo gửi riêng):", sv["group_id"], "sigcopy_group_id", on_s, 15)
        _entry(sec7.content, "ID người bắn kèo (trống = admin nhóm):", sv["sender_ids"], "sigcopy_sender_ids", on_s, 15)
        _entry(sec7.content, "Số lệnh mỗi kèo:", sv["num_orders"], "sigcopy_num_orders", on_s)
        _entry(sec7.content, "Lot mỗi lệnh:", sv["lot"], "sigcopy_lot", on_s)
        _combo(sec7.content, "Cách vào:", sv["entry_mode"], list(self.SIGCOPY_ENTRY_MODES), "sigcopy_entry_mode", on_s, 22)
        _entry(sec7.content, "Bước giữa các lệnh (pip, 0 = theo Entry admin):", sv["entry_step"], "sigcopy_entry_step", on_s,
               pip_pk="XAUUSD")
        _entry(sec7.content, "Dời Entry 1 số chẵn ra số lẻ (tối đa, pip, 0 = tắt):", sv["round_offset"],
               "sigcopy_round_offset", on_s, pip_pk="XAUUSD")
        _entry(sec7.content, "Thời gian chờ khớp (giờ, 0 = không hủy):", sv["pending_hours"], "sigcopy_pending_hours", on_s)
        _check(sec7.content, "Hủy lệnh chờ còn lại khi chạm TP1 / lệnh 1 dời BE", sv["cancel_on_tp1"],
               "sigcopy_cancel_on_tp1", on_s)
        _check(sec7.content, "Làm theo tin dời BE của admin (SL BE)", sv["follow_be_msg"], "sigcopy_follow_be_msg", on_s)
        _check(sec7.content, "Cho admin nhóm bấm nút Dời BE / Chốt 50% / Đóng hết", sv["admin_buttons"],
               "sigcopy_admin_buttons", on_s)
        _check(sec7.content, "Cho MỌI thành viên nhóm bấm nút Dời BE / Chốt 50% / Đóng hết", sv["all_buttons"],
               "sigcopy_all_buttons", on_s)
        ent_dev = _entry(sec7.content, "Lệch tối đa (pip, chỉ khi 'Vào ngay'):", sv["max_dev"], "sigcopy_max_dev", on_s,
                         pip_pk="XAUUSD")

        # Ô 'Lệch tối đa' chỉ dùng cho cách vào 'Vào ngay giá hiện tại': cách vào lệnh chờ thì làm mờ, khóa (01/12/2026)
        def _sync_dev(*_a):
            try:
                on = self.SIGCOPY_ENTRY_MODES.get(str(sv["entry_mode"].get()).strip()) == "market"
                ent_dev.config(state=(tk.NORMAL if on else tk.DISABLED), disabledbackground="#1a1f2b",
                               disabledforeground="#5b6475")
            except Exception:
                pass
        sv["entry_mode"].trace_add("write", _sync_dev)
        _sync_dev()
        _combo(sec7.content, "TP:", sv["tp_mode"], list(self.SIGCOPY_TP_MODES), "sigcopy_tp_mode", on_s, 34)
        _combo(sec7.content, "Dời SL về Entry:", sv["be_mode"], list(self.SIGCOPY_BE_MODES), "sigcopy_be_mode", on_s, 18)
        ent_bep = _entry(sec7.content, "Số pip lãi để dời BE (từng lệnh):", sv["be_price"], "sigcopy_be_price", on_s,
                         pip_pk="XAUUSD")

        def _sync_bep(*_a):
            try:
                on = self.SIGCOPY_BE_MODES.get(str(sv["be_mode"].get()).strip()) == "price"
                ent_bep.config(state=(tk.NORMAL if on else tk.DISABLED), disabledbackground="#1a1f2b",
                               disabledforeground="#5b6475")
            except Exception:
                pass
        sv["be_mode"].trace_add("write", _sync_bep)
        _sync_bep()
        _entry(sec7.content, "BE+ (pip):", sv["be_plus"], "sigcopy_be_plus", on_s, pip_pk="XAUUSD")
        _entry(sec7.content, "Trượt SL sau TP mỗi bước (pip, 0=Tắt):", sv["trail_price"], "sigcopy_trail_price", on_s,
               pip_pk="XAUUSD")
        _note(sec7.content, "Chép hoặc chuyển tiếp tin kèo của admin vào chat riêng với bot là bot vào lệnh. Đổi ô là lưu ngay. "
                            "Bảng lệnh, kèo gần đây xem ở tab COPY KÈO phía dưới.")

    def _build_manual_tab_ui(self, tab: tk.Frame):
        """Tab LỆNH TAY: mỗi mã (Vàng, BTC) 1 dòng: ô bật/tắt riêng + 2 ô số; dòng trạng thái; bảng lệnh vào tay đang mở."""
        last = self.__dict__.setdefault("_manual_mgr_last_on", {})
        for pk in self.MANUAL_MGR_DEFAULTS:
            last[pk] = bool(self.manual_mgr_vars[pk]["enabled"].get())
        # Ô cài đặt ở Menu trái Mục 3; dòng gợi ý + đoạn mô tả dài đã bỏ (người dùng yêu cầu 01/12/2026), giải thích xem nút (?) ở menu
        self.manual_status_lbl = tk.Label(tab, text="", bg=PANEL_BG, fg="#94a3b8", font=("Segoe UI", 8, "bold"),
                                          anchor="w", padx=8)
        self.manual_status_lbl.pack(fill=tk.X, pady=(2, 0))
        box = tk.Frame(tab, bg=PANEL_BG)
        box.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 6))
        cols = ("ticket", "symbol", "time", "type", "volume", "open_price", "current_price", "sl", "tp", "profit", "r", "status")
        heads = {"ticket": "Ticket", "symbol": "Mã", "time": "Giờ vào", "type": "Loại", "volume": "Lot",
                 "open_price": "Giá vào", "current_price": "Giá hiện tại", "sl": "SL", "tp": "TP",
                 "profit": "Lãi / Lỗ (USD)", "r": "R hiện tại", "status": "Trạng thái"}
        widths = {"ticket": 85, "symbol": 75, "time": 75, "type": 45, "volume": 45, "open_price": 80, "current_price": 85,
                  "sl": 75, "tp": 75, "profit": 90, "r": 120}
        tree = ttk.Treeview(box, columns=cols, show="headings", height=5)
        sb = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for c in cols:
            tree.heading(c, text=heads[c])
            if c == "status":
                tree.column(c, width=300, minwidth=220, anchor=tk.W)
            else:
                tree.column(c, width=widths[c], anchor=tk.CENTER)
        tree.tag_configure("profit_pos", foreground=GREEN_UP)
        tree.tag_configure("profit_neg", foreground=RED_DOWN)
        self.manual_tree = tree
        self._manual_tab_render([], "Đang chờ kết nối MT5...", "#94a3b8")

    def _manual_tab_render(self, rows, head: str, fg: str):
        """Vẽ bảng + dòng trạng thái tab LỆNH TAY (luồng giao diện). rows=None: giữ bảng cũ (đọc MT5 lỗi)."""
        tree = getattr(self, "manual_tree", None)
        if tree is None or not tree.winfo_exists():
            return
        try:
            self.manual_status_lbl.config(text=head, fg=fg)
        except Exception:
            pass
        if rows is None:
            return
        seen = set()
        for r in rows:
            iid = str(r["ticket"])
            seen.add(iid)
            dg = r.get("digits", 2)
            t_txt = datetime.fromtimestamp(r["time"]).strftime("%H:%M:%S") if r["time"] > 0 else "---"
            r_txt = f"{r['cur_r']:+.2f}R (1R={r['one_r']:g})" if r["cur_r"] is not None else "---"
            vals = (iid, r.get("symbol", ""), t_txt, r["type"], f"{r['volume']:.2f}", f"{r['price_open']:.{dg}f}",
                    f"{r['price_current']:.{dg}f}", f"{r['sl']:.{dg}f}" if r["sl"] > 0 else "---",
                    f"{r['tp']:.{dg}f}" if r["tp"] > 0 else "---", f"{r['profit']:+.2f} $", r_txt, r["status"])
            tag = ("profit_pos" if r["profit"] >= 0 else "profit_neg",)
            if tree.exists(iid):
                tree.item(iid, values=vals, tags=tag)
            else:
                tree.insert("", tk.END, iid=iid, values=vals, tags=tag)
        for iid in tree.get_children():
            if iid not in seen:
                tree.delete(iid)

    # ── Tab COPY KÈO: đọc tin bắn kèo của admin trong 1 nhóm Telegram, tự vào lệnh Vàng (người dùng yêu cầu 01/12/2026) ──
    # Cài đặt lưu khóa "signal_copy" trong user_settings.json (không thuộc hồ sơ tab, không xuất/nhập, không có trong Backtest).
    # Bot KHÔNG BAO GIỜ gửi tin vào nhóm bắn kèo (chốt ở _telegram_api_call / _telegram_send_photo).
    # Lệnh copy dùng Magic riêng SIGCOPY_MAGIC: tab LỆNH TAY (Magic = 0) không đụng tới.
    # Luồng nghe Telegram (nền) chỉ đọc bản sao cài đặt _sigcopy_snap (luồng giao diện cập nhật mỗi giây), không đọc ô Tk.
    SIGCOPY_MAGIC = 20261201
    SIGCOPY_TP_MODES = {
        "Theo tin (lệnh 1 TP1, lệnh 2 TP2...)": "each",
        "Tất cả lệnh lấy TP1": "tp1",
        "Chốt 50% tại TP1, còn lại gồng lãi": "half_tp1",
        "Không đặt TP": "none",
    }
    # "price" (người dùng yêu cầu 01/12/2026): lệnh nào lãi đủ N giá thì riêng lệnh đó dời SL về Entry + BE+
    SIGCOPY_BE_MODES = {"Khi giá chạm TP1": "tp1", "Khi lãi đạt số giá": "price", "Khi lãi đạt 1R": "1r", "Tắt": "off"}
    # Cách vào (01/12/2026, người dùng muốn vào từng bước theo các mức Entry admin nhắn): lệnh chờ Limit ở từng mức
    SIGCOPY_ENTRY_MODES = {"Từng mức Entry (lệnh chờ)": "levels", "Vào ngay giá hiện tại": "market"}
    SIGCOPY_DEFAULTS = {"enabled": False, "group_id": "", "sender_ids": "", "num_orders": "1", "lot": "0.01",
                        "tp_mode": "Theo tin (lệnh 1 TP1, lệnh 2 TP2...)", "max_dev": "2.0",
                        "be_mode": "Khi giá chạm TP1", "be_plus": "0.2", "be_price": "5",
                        "entry_mode": "Từng mức Entry (lệnh chờ)", "entry_step": "0", "pending_hours": "2",
                        # Người dùng yêu cầu 01/12/2026: hủy lệnh chờ còn lại khi chạm TP1/lệnh 1 BE; làm theo tin BE admin
                        "cancel_on_tp1": False, "follow_be_msg": False,
                        # Cho admin nhóm Telegram bấm 3 nút Dời BE / Chốt 50% / Đóng hết (người dùng yêu cầu ô bật/tắt 01/12/2026)
                        "admin_buttons": False,
                        # Cho MỌI thành viên nhóm Mục 2 bấm 3 nút đó (người dùng yêu cầu 01/12/2026)
                        "all_buttons": False,
                        # Trượt SL theo bước giá sau TP của từng lệnh (người dùng yêu cầu 09/12/2026; 0 = tắt)
                        "trail_price": "0",
                        # Entry số chẵn -> dời ra số lẻ để khớp sớm hơn (người dùng yêu cầu + chọn 0.3 ngày 11/12/2026; 0 = tắt)
                        "round_offset": "0.3"}
    SIGCOPY_TIN_COUNT_MAX = 10  # số lệnh ghi trong tin kèo lớn hơn mức này -> bỏ, dùng ô Số lệnh mỗi kèo (10/12/2026)
    SIGCOPY_TIN_LOT_MAX = 1.0  # lot ghi trong tin kèo lớn hơn mức này (admin gõ nhầm) -> bỏ, dùng ô Lot mỗi lệnh
    SIGCOPY_MAX_AGE_S = 180.0  # tin kèo cũ hơn 3 phút (app vừa mở lại, mạng chậm) -> không vào
    # Lệnh Telegram bật/tắt từ xa (chỉ người điều khiển; gõ đúng nguyên lệnh)
    SIGCOPY_CMD_ON = ("/copy_on", "bật copy")
    SIGCOPY_CMD_OFF = ("/copy_off", "tắt copy")
    SIGCOPY_CMD_STATUS = ("/copy",)
    SIGCOPY_CMD_CANCEL = ("/copy_cancel", "hủy lệnh chờ")
    # Nút Telegram quản lý lệnh copy (01/12/2026): chỉ lệnh Magic SIGCOPY_MAGIC, chỉ người điều khiển
    # Hàng 1: 3 nút cũ; hàng 2: đóng/hủy theo chiều (người dùng yêu cầu 02/12/2026: có kèo BUY + SELL cùng lúc)
    SIGCOPY_BUTTONS = (("Dời BE", "cp_be"), ("Chốt 50%", "cp_half"), ("Đóng hết", "cp_close"),
                       ("Đóng/Hủy BUY", "cp_close_buy"), ("Đóng/Hủy SELL", "cp_close_sell"))
    _SIGCOPY_CLOSE_SIDE = {"cp_close": None, "cp_close_buy": True, "cp_close_sell": False}
    # Nút trả lời câu hỏi xác nhận Đóng hết (người dùng yêu cầu 13/12/2026)
    _SIGCOPY_CONFIRM = ("cp_close_ok", "cp_close_no")
    _CP_CLOSE_CONFIRM_SECS = 60

    def _sigcopy_set_enabled(self, on: bool):
        """Lệnh Telegram /copy_on, /copy_off (luồng giao diện): đổi ô bật, lưu cài đặt, ghi log như bấm tay."""
        try:
            self.sigcopy_vars["enabled"].set(bool(on))
            self._sigcopy_on_change()
        except Exception as e:
            self._write_file_log(f"[COPY KÈO] Lỗi bật/tắt từ Telegram: {e}", is_error=True)

    def _sigcopy_settings_dict(self) -> dict:
        out = {}
        for k, d in self.SIGCOPY_DEFAULTS.items():
            try:
                val = self.sigcopy_vars[k].get()
                out[k] = bool(val) if isinstance(d, bool) else str(val).strip()
            except Exception:
                out[k] = d
        return out

    def _sigcopy_apply_saved(self, data: dict):
        try:
            sc = data.get("signal_copy") if isinstance(data, dict) else None
            if not hasattr(self, "sigcopy_vars") or not isinstance(sc, dict):
                return
            for k, d in self.SIGCOPY_DEFAULTS.items():
                if k not in sc:
                    continue
                if isinstance(d, bool):
                    self.sigcopy_vars[k].set(self._cfg_flag(sc, k))
                    continue
                val = str(sc.get(k, d)).strip()
                if (k == "tp_mode" and val not in self.SIGCOPY_TP_MODES) or (k == "be_mode" and val not in self.SIGCOPY_BE_MODES) \
                        or (k == "entry_mode" and val not in self.SIGCOPY_ENTRY_MODES):
                    val = d
                if k in ("num_orders", "lot", "max_dev", "be_plus", "be_price", "entry_step", "pending_hours", "trail_price",
                         "round_offset") and not val:
                    val = d
                self.sigcopy_vars[k].set(val)
            self.__dict__["_sigcopy_last_on"] = bool(self.sigcopy_vars["enabled"].get())
            self._sigcopy_snap = self._sigcopy_cfg()
        except Exception as e:
            self._write_file_log(f"[COPY KÈO] Lỗi nạp cài đặt: {e}", is_error=True)

    def _sigcopy_cfg(self) -> dict:
        """Đọc ô tab COPY KÈO (luồng giao diện). Ô sai -> dùng mặc định và ghi lời nhắc vào 'errs'."""
        v = self.sigcopy_vars
        errs = []

        def _num(key, name, lo, hi, as_int=False):
            d = float(self.SIGCOPY_DEFAULTS[key])
            try:
                x = float(str(v[key].get()).strip().replace(",", "."))
                if as_int:
                    x = float(int(x))
                if not (lo <= x <= hi):
                    raise ValueError
            except (TypeError, ValueError):
                x = d
                errs.append(f"{name} sai, đang dùng {d:g}")
            return int(x) if as_int else x

        n = _num("num_orders", "Số lệnh mỗi kèo (1-10)", 1, 10, as_int=True)
        lot = _num("lot", "Lot (0.01-100)", 0.01, 100.0)
        max_dev = _num("max_dev", "Lệch tối đa (>= 0)", 0.0, 100000.0)
        be_plus = _num("be_plus", "Giá BE+ (>= 0)", 0.0, 100000.0)
        be_price = _num("be_price", "Số giá lãi để dời BE (> 0)", 0.01, 100000.0)
        entry_step = _num("entry_step", "Bước giá giữa các lệnh (>= 0)", 0.0, 100000.0)
        pending_hours = _num("pending_hours", "Thời gian chờ (0-72 giờ)", 0.0, 72.0)
        trail_price = _num("trail_price", "Trượt SL mỗi bước giá (>= 0)", 0.0, 100000.0)
        round_offset = _num("round_offset", "Dời Entry số chẵn (0-5 giá)", 0.0, 5.0)
        gid =str(v["group_id"].get()).strip()
        if gid and not re.fullmatch(r"-\d+", gid):
            errs.append("ID nhóm bắn kèo phải là số âm (vd -100...)")
            gid = ""
        senders = [x for x in re.split(r"[\s,;]+", str(v["sender_ids"].get()).strip()) if re.fullmatch(r"-?\d+", x or "")]
        try:
            own = str(self.telegram_chat_id_var.get()).strip() if hasattr(self, "telegram_chat_id_var") else ""
        except Exception:
            own = ""
        if gid and own == gid:
            errs.append("ID nhóm bắn kèo TRÙNG 'ID nhóm chat' Mục 2: mọi thông báo sẽ bị chặn, hãy để Mục 2 là nhóm riêng của bạn")
        return {"enabled": bool(v["enabled"].get()), "group_id": gid, "senders": senders, "n": n, "lot": lot,
                "tp_mode": self.SIGCOPY_TP_MODES.get(str(v["tp_mode"].get()).strip(), "each"), "max_dev": max_dev,
                "be_mode": self.SIGCOPY_BE_MODES.get(str(v["be_mode"].get()).strip(), "tp1"), "be_plus": be_plus,
                "be_price": be_price,
                "cancel_on_tp1": bool(v["cancel_on_tp1"].get()), "follow_be_msg": bool(v["follow_be_msg"].get()),
                "admin_buttons": bool(v["admin_buttons"].get()), "all_buttons": bool(v["all_buttons"].get()),
                "entry_mode": self.SIGCOPY_ENTRY_MODES.get(str(v["entry_mode"].get()).strip(), "levels"),
                "entry_step": entry_step, "pending_hours": pending_hours, "trail_price": trail_price,
                "round_offset": round_offset,
                "symbol": self._manual_mgr_symbol("XAUUSD"), "errs": "; ".join(errs)}

    def _sigcopy_event(self, text: str, notify: bool = True):
        """Ghi 1 dòng sự kiện copy kèo: nhật ký app + danh sách trên tab + (notify) Telegram nhóm RIÊNG của bạn. Gọi được từ luồng nền."""
        try:
            now_s = datetime.now(tz=VN_TZ).strftime("%H:%M:%S")
            ev = self.__dict__.setdefault("_sigcopy_events", [])
            one = " | ".join(x.strip() for x in str(text).splitlines() if x.strip())  # nhật ký / tab: 1 dòng; Telegram: nhiều dòng
            ev.append(f"{now_s}  {one}")
            del ev[:-50]
            self.__dict__["_sigcopy_ev_ver"] = int(self.__dict__.get("_sigcopy_ev_ver", 0)) + 1
            self.log(f"[Copy kèo] {one}")
            q = getattr(self, "_telegram_queue", None)
            if notify and q is not None:
                q.put((text, None))  # tin Telegram không ghi "[COPY KÈO]" (người dùng yêu cầu 01/12/2026); dispatcher gửi vào ID nhóm chat Mục 2 / chat riêng, không bao giờ vào nhóm bắn kèo
        except Exception:
            pass

    def _tg_group_admin_ids(self, token: str, gid: str) -> set:
        """ID admin của nhóm Telegram (getChatAdministrators, nhớ 10 phút; lỗi -> danh sách cũ, thử lại sau 1 phút). Luồng nền."""
        cache = self.__dict__.setdefault("_tg_grp_admins", {})
        ts, ids = cache.get(gid, (0.0, set()))
        if time.time() - ts >= 600.0:
            res = self._telegram_api_call(token, "getChatAdministrators", {"chat_id": gid}, timeout=15)
            if isinstance(res, dict) and res.get("ok"):
                ids = {str((m.get("user") or {}).get("id", "")) for m in (res.get("result") or []) if isinstance(m, dict)}
                ids.discard("")
                cache[gid] = (time.time(), ids)
            else:
                cache[gid] = (time.time() - 540.0, ids)
        return ids

    def _sigcopy_admin_ids(self, token: str, gid: str) -> set:
        """ID admin nhóm bắn kèo (getChatAdministrators, nhớ 10 phút; lỗi thì thử lại sau 1 phút). Luồng nền."""
        cache = self.__dict__.setdefault("_sigcopy_admins", {})
        ts, ids = cache.get(gid, (0.0, set()))
        if time.time() - ts >= 600.0:
            res = self._telegram_api_call(token, "getChatAdministrators", {"chat_id": gid}, timeout=15)
            if isinstance(res, dict) and res.get("ok"):
                ids = {str((m.get("user") or {}).get("id", "")) for m in (res.get("result") or []) if isinstance(m, dict)}
                ids.discard("")
                cache[gid] = (time.time(), ids)
            else:
                cache[gid] = (time.time() - 540.0, ids)
                self._tg_diag("sigcopy_adm", "Copy kèo: không lấy được danh sách admin nhóm bắn kèo -> hãy điền ô 'ID người bắn kèo'.", 600.0)
        return ids

    def _sigcopy_sender_ok(self, msg: dict, from_id: str, gid: str, snap: dict, token: str) -> bool:
        senders = snap.get("senders") or []
        sc_id = str((msg.get("sender_chat") or {}).get("id", "") or "")
        if senders:
            return from_id in senders or (bool(sc_id) and sc_id in senders)
        if str((msg.get("chat") or {}).get("type", "")) == "channel":
            return True  # kênh: chỉ admin đăng được
        if sc_id and (sc_id == gid or msg.get("is_automatic_forward")):
            return True  # admin gửi ẩn danh / bài tự chuyển từ kênh liên kết
        return bool(from_id) and from_id in self._sigcopy_admin_ids(token, gid)

    def _sigcopy_route(self, msg: dict, sender: str, from_id: str, chat_id: str, token: str) -> bool:
        """Luồng nghe Telegram gọi cho mỗi tin. True = tin thuộc nhóm bắn kèo (đã xử lý, KHÔNG trả lời gì);
        False = tin khác, luồng nghe xử lý như cũ. Nhóm lạ khi chưa cài ID nhóm bắn kèo: ghi ID nhóm vào nhật ký để người dùng chép."""
        snap = self.__dict__.get("_sigcopy_snap") or {}
        gid = str(snap.get("group_id", "") or "")
        try:
            if not str(sender).startswith("-") or str(sender) == str(chat_id):
                return False
            if not gid or sender != gid:
                if not gid:
                    title = str((msg.get("chat") or {}).get("title", "") or "")[:40]
                    self._tg_diag(f"sigcopy_grp{sender}", f"Copy kèo: bot đang ở nhóm '{title}' ID {sender} "
                                                          f"(nếu đây là nhóm bắn kèo: chép số này vào ô 'ID nhóm bắn kèo').", 3600.0)
                return False
            text = str(msg.get("text") or msg.get("caption") or "").strip()
            if not text or not snap.get("enabled"):
                return True
            if not self._sigcopy_sender_ok(msg, from_id, gid, snap, token):
                fr = msg.get("from") or {}
                name = (str(fr.get("first_name", "") or "") + " " + str(fr.get("last_name", "") or "")).strip()[:30]
                self._tg_diag(f"sigcopy_snd{from_id}", f"Copy kèo: bỏ qua tin của '{name}' (ID {from_id}) vì không phải người bắn kèo.", 3600.0)
                return True
            key = (sender, msg.get("message_id"))
            seen = self.__dict__.setdefault("_sigcopy_seen", [])
            if key in seen:
                return True
            seen.append(key)
            del seen[:-200]
            age = time.time() - float(msg.get("date", 0) or 0)
            threading.Thread(target=self._sigcopy_handle, args=(text, msg.get("message_id"), age, dict(snap)), daemon=True).start()
            return True
        except Exception as e:
            self._tg_diag("sigcopy_exc", f"Copy kèo: lỗi đọc tin nhóm bắn kèo: {type(e).__name__}: {str(e)[:120]}", 60.0)
            return bool(gid) and str(sender) == gid

    def _sigcopy_private(self, msg: dict, sender: str, from_id: str, chat_id: str, token: str) -> bool:
        """Kèo gửi riêng (người dùng yêu cầu 01/12/2026: không thêm được bot vào nhóm bắn kèo): người điều khiển chép hoặc
        chuyển tiếp tin của admin vào chat RIÊNG với bot -> xử lý y như tin trong nhóm bắn kèo (cùng cài đặt tab COPY KÈO).
        True = tin kèo (đã xử lý); False = tin khác (lệnh /..., chữ thường), luồng nghe xử lý như cũ. Không cần ID nhóm bắn kèo."""
        try:
            if str(sender).startswith("-") or not self._tg_can_control(chat_id, from_id):
                return False
            text = str(msg.get("text") or msg.get("caption") or "").strip()
            if not text or text.startswith("/"):
                return False
            _sig, why = parse_signal(text)
            snap = self.__dict__.get("_sigcopy_snap") or {}
            be_msg = (why != "" and bool(snap.get("enabled")) and bool(snap.get("follow_be_msg")) and is_be_message(text))
            if why == "not_signal" and not be_msg:
                return False
            if not snap.get("enabled"):
                self._telegram_api_call(token, "sendMessage", {"chat_id": sender, "text": (
                    "Đã nhận tin kèo nhưng Copy kèo đang TẮT nên không vào lệnh. Gõ /copy_on để bật rồi gửi lại tin.")})
                return True
            key = (sender, msg.get("message_id"))
            seen = self.__dict__.setdefault("_sigcopy_seen", [])
            if key in seen:
                return True
            seen.append(key)
            del seen[:-200]
            self._sigcopy_event("Nhận kèo gửi riêng từ người điều khiển, đang xử lý.", notify=False)
            age = time.time() - float(msg.get("date", 0) or 0)  # lúc BẠN gửi cho bot (tin chuyển tiếp cũng tính lúc chuyển)
            threading.Thread(target=self._sigcopy_handle, args=(text, msg.get("message_id"), age, dict(snap)), daemon=True).start()
            return True
        except Exception as e:
            self._tg_diag("sigcopy_pv_exc", f"Copy kèo: lỗi đọc kèo gửi riêng: {type(e).__name__}: {str(e)[:120]}", 60.0)
            return False

    def _sigcopy_handle(self, text: str, mid, age: float, snap: dict):
        """Luồng nền: đọc 1 tin kèo và vào lệnh. Các kèo xử lý lần lượt (khóa riêng) để không vào chồng."""
        lock = self.__dict__.setdefault("_sigcopy_lock", threading.Lock())
        with lock:
            try:
                self._sigcopy_handle_inner(text, mid, age, snap)
            except Exception as e:
                self._sigcopy_event(f"Lỗi khi xử lý kèo: {type(e).__name__}: {str(e)[:150]}")
                self._write_file_log(f"[COPY KÈO] Lỗi xử lý kèo: {e}", is_error=True)

    def _sigcopy_handle_inner(self, text: str, mid, age: float, snap: dict):
        short = " / ".join(ln.strip() for ln in str(text).splitlines() if ln.strip())[:160]
        sig, why = parse_signal(text)
        if sig is None and snap.get("follow_be_msg") and is_be_message(text):
            # Tin admin "SL BE / dời SL về entry" (người dùng yêu cầu 01/12/2026)
            if age > self.SIGCOPY_MAX_AGE_S:
                self._sigcopy_event(f"Bỏ tin dời BE: tin đã gửi {int(age)} giây trước. Tin: {short}")
                return
            self._sigcopy_event(f"Admin nhắn dời BE ({short}).\n" + self._sigcopy_be_command("admin nhắn dời SL về Entry"))
            return
        if sig is None:
            if why != "not_signal":
                self._sigcopy_event(f"Tin của admin giống kèo nhưng KHÔNG vào: {why}. Tin: {short}")
            return
        side, lo, hi, sl = sig["side"], sig["entry_lo"], sig["entry_hi"], sig["sl"]
        desc = f"{side} {lo:g}" + (f"-{hi:g}" if hi != lo else "") + f" SL {sl:g}" + \
               (f" TP {', '.join(f'{x:g}' for x in sig['tps'])}" if sig["tps"] else " (không có TP hợp lệ)")
        if sig["bad_tps"]:
            desc += f" [bỏ TP sai phía: {', '.join(f'{x:g}' for x in sig['bad_tps'])}]"
        if age > self.SIGCOPY_MAX_AGE_S:
            self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: tin đã gửi {int(age)} giây trước (quá {int(self.SIGCOPY_MAX_AGE_S)} giây).")
            return
        symbol = snap.get("symbol") or ""
        if not symbol:
            self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: chưa có mã Vàng ở tab XAUUSD.")
            return
        is_buy = (side == "BUY")
        with self._mt5_lock:
            mt5.symbol_select(symbol, True)
            tick = mt5.symbol_info_tick(symbol)
            info = mt5.symbol_info(symbol)
        if tick is None or info is None or not (tick.bid > 0 and tick.ask > 0):
            self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: không đọc được giá {symbol} từ MT5 (chưa kết nối / thị trường đóng).")
            return
        digits = int(getattr(info, "digits", 2) or 2)
        price = float(tick.ask if is_buy else tick.bid)
        mode = str(snap.get("entry_mode", "levels"))
        min_stop = float(self._get_symbol_tolerances(symbol, tick).get("min_stop_dist", 0.0) or 0.0)
        if (is_buy and not sl < float(tick.bid) - min_stop) or ((not is_buy) and not sl > float(tick.ask) + min_stop):
            self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: giá hiện tại {price:.{digits}f} đã quá sát hoặc vượt SL.")
            return
        tps_all = list(sig["tps"])
        if mode == "market":
            dev = zone_deviation(price, lo, hi)
            if dev > float(snap.get("max_dev", 2.0)):
                self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: giá hiện tại {price:.{digits}f} cách vùng vào {dev:.2f} giá "
                                    f"(quá mức lệch tối đa {float(snap.get('max_dev', 2.0)):g}).")
                return
            tps_ok = [x for x in tps_all if ((x > price + min_stop) if is_buy else (x < price - min_stop))]
        else:
            # Lệnh chờ: TP xét theo mức Entry. Giá đã chạy quá TP1 vẫn đặt lệnh chờ ở vùng Entry, đợi giá quay về
            # (người dùng yêu cầu 01/12/2026: làm đúng theo tin, không bỏ kèo khi giá đã vượt TP1)
            tps_ok = tps_all
        tp1 = tps_ok[0] if tps_ok else 0.0
        # Chặn kèo trùng (người dùng chọn 01/12/2026): kèo cùng chiều, cùng SL và TP1 đang còn lệnh chờ/lệnh mở -> không vào thêm
        dup = self._sigcopy_count_dup(symbol, is_buy, sl, tp1)
        if dup is None:
            self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: không đọc được lệnh trên MT5 để kiểm tra kèo trùng, hãy gửi lại sau.")
            return
        if dup:
            self._sigcopy_event(f"Bỏ kèo {desc}\n- Lý do: kèo này đã có {dup} lệnh copy (lệnh chờ hoặc đang mở), không vào thêm.")
            return
        step = float(getattr(info, "volume_step", 0.01) or 0.01)
        vmin = float(getattr(info, "volume_min", step) or step)
        vmax = float(getattr(info, "volume_max", 100.0) or 100.0)
        # Tin có "lot 0.1" (người dùng yêu cầu 07/12/2026): mỗi lệnh của kèo đi lot theo tin; quá SIGCOPY_TIN_LOT_MAX thì bỏ
        lot_use, lot_note = float(snap.get("lot", 0.01)), ""
        tin_lot = sig.get("lot")
        if tin_lot:
            if tin_lot <= self.SIGCOPY_TIN_LOT_MAX:
                lot_use, lot_note = float(tin_lot), f"\n- Lot theo tin: {tin_lot:g}"
            else:
                lot_note = (f"\n- Tin ghi lot {tin_lot:g} lớn hơn {self.SIGCOPY_TIN_LOT_MAX:g} nên bỏ qua, "
                            f"dùng lot cài đặt {lot_use:g}")
        vol = round(max(vmin, min(vmax, round(lot_use / step) * step)), 8)
        n = max(1, min(10, int(snap.get("n", 1))))
        # Tin có "3 lệnh" (người dùng yêu cầu 10/12/2026): kèo này vào đúng số lệnh đó; quá SIGCOPY_TIN_COUNT_MAX thì bỏ, dùng ô
        tin_n = sig.get("count")
        if tin_n:
            if tin_n <= self.SIGCOPY_TIN_COUNT_MAX:
                n = int(tin_n)
                lot_note += f"\n- Số lệnh theo tin: {n}"
            else:
                lot_note += (f"\n- Tin ghi {tin_n} lệnh, nhiều hơn {self.SIGCOPY_TIN_COUNT_MAX} nên bỏ qua, "
                             f"dùng ô Số lệnh mỗi kèo {n}")
        levels = entry_levels(side, lo, hi, n, float(snap.get("entry_step", 0.0) or 0.0))
        # Entry số chẵn hay bị quét rồi quay đầu (11/12/2026): dời Entry 1 ra số lẻ để khớp sớm hơn (BUY +, SELL -)
        levels = shift_round_levels(side, levels, float(snap.get("round_offset", 0.0) or 0.0), rnd=random.random)
        point = float(getattr(info, "point", 0.01) or 0.01)
        dev_pts = max(25, int(math.ceil(max(float(tick.ask - tick.bid), 0.0) * 2.0 / point)))
        tp1_map = self.__dict__.setdefault("_sigcopy_tp1", {})
        done_txt = []
        for i in range(n):
            tp = pick_tp(tps_ok, i, str(snap.get("tp_mode", "each")))
            with self._mt5_lock:
                t2 = mt5.symbol_info_tick(symbol)
            bid2 = float(t2.bid) if t2 is not None else float(tick.bid)
            ask2 = float(t2.ask) if t2 is not None else float(tick.ask)
            px = ask2 if is_buy else bid2
            lvl = round(levels[i], digits)
            # Mức Entry đã chạm/vượt (giá đang ở vùng tốt hơn) -> vào ngay; chưa tới -> đặt lệnh chờ Limit tại mức đó
            use_market = mode == "market" or (lvl >= ask2 - min_stop if is_buy else lvl <= bid2 + min_stop)
            if not use_market and (lvl <= sl + min_stop if is_buy else lvl >= sl - min_stop):
                done_txt.append(f"lệnh {i + 1}: mức {lvl:g} quá sát SL, bỏ các lệnh còn lại")
                break
            tp_r = round(tp, digits) if tp > 0 else 0.0
            if tp_r > 0 and not use_market and ((tp_r <= lvl) if is_buy else (tp_r >= lvl)):
                tp_r = 0.0
            # Trượt SL sau TP (09/12/2026): không đặt TP trên sàn (sàn sẽ đóng ngay ở TP), ghi mốc TP vào comment
            # 'KRCP <TP1> <TP lệnh>' để _sigcopy_be_step kéo SL khi giá chạy quá mốc đó
            trailing = float(snap.get("trail_price", 0.0) or 0.0) > 0
            tp_send = 0.0 if trailing else tp_r
            cmt = (f"KRCP {tp1:.2f} {tp_r:.2f}" if (trailing and tp_r > 0) else f"KRCP {tp1:.2f}")[:31]
            if use_market:
                req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": symbol, "volume": vol,
                       "type": mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL, "price": round(px, digits),
                       "sl": round(sl, digits), "tp": tp_send, "deviation": dev_pts, "magic": self.SIGCOPY_MAGIC,
                       "comment": cmt, "type_time": mt5.ORDER_TIME_GTC, "type_filling": mt5.ORDER_FILLING_IOC}
                ok, res, err = self._send_mt5_order_with_retry(req, symbol, context_tag=f"SIGCOPY_{mid}_{i + 1}", max_retries=2)
            else:
                req = {"action": mt5.TRADE_ACTION_PENDING, "symbol": symbol, "volume": vol,
                       "type": mt5.ORDER_TYPE_BUY_LIMIT if is_buy else mt5.ORDER_TYPE_SELL_LIMIT, "price": lvl,
                       "sl": round(sl, digits), "tp": tp_send, "magic": self.SIGCOPY_MAGIC,
                       "comment": cmt, "type_time": mt5.ORDER_TIME_GTC}
                ok, res, err = self._sigcopy_send_pending(req, symbol, f"SIGCOPY_{mid}_{i + 1}")
            if not ok:
                done_txt.append(f"lệnh {i + 1} LỖI ({err or 'sàn từ chối'}), dừng kèo này")
                break
            ticket = int(getattr(res, "order", 0) or 0)
            if ticket:
                tp1_map[ticket] = tp1
                self.__dict__.setdefault("_sigcopy_eno", {})[ticket] = i + 1
            tp_mode_cur = str(snap.get("tp_mode", "each"))
            tp_txt = f" SL {round(sl, digits):g}" + (f" TP {tp_r:g}" if tp_r > 0 else " không TP")
            if tp_mode_cur == "half_tp1" and tp1 > 0:
                tp_txt = f" SL {round(sl, digits):g} (chốt 50% tại TP1 {tp1:g}, còn lại gồng tự do - không trượt SL, không TP)"
            elif trailing:
                tp_txt += " (trượt SL sau TP, không đặt TP trên sàn)" if tp_r > 0 else " (trượt SL bật)"
            if use_market:
                fill = float(getattr(res, "price", 0.0) or 0.0) or px
                done_txt.append(f"{self._sigcopy_tk(ticket)} vào ngay {vol:g} lot giá {fill:.{digits}f}{tp_txt}")
            else:
                done_txt.append(f"{self._sigcopy_tk(ticket)} lệnh chờ {side} LIMIT {vol:g} lot ở {lvl:.{digits}f}{tp_txt}")
        # Mỗi lệnh 1 dòng (người dùng yêu cầu 02/12/2026)
        self._sigcopy_event(f"{desc}{lot_note}\n" + "\n".join(f"- {x}" for x in done_txt))

    def _sigcopy_count_dup(self, symbol: str, is_buy: bool, sl: float, tp1: float):
        """Số lệnh copy (Magic SIGCOPY_MAGIC) của CÙNG kèo đang còn: cùng chiều, cùng TP1 (comment 'KRCP <TP1>'),
        lệnh chờ thì cùng SL; lệnh đang mở thì SL có thể đã dời BE nên chỉ cần cùng SL khi kèo không có TP1.
        None = đọc MT5 lỗi. Luồng nền."""
        tol = 0.005
        fn = getattr(mt5, "orders_get", None)
        with self._mt5_lock:
            orders = fn(symbol=symbol) if fn is not None else []
            if orders is None:
                err = mt5.last_error() if hasattr(mt5, "last_error") else (0, "")
                if not (isinstance(err, tuple) and err and err[0] == 1):
                    return None
                orders = []
        pos = self._positions_get_checked(symbol=symbol)
        if pos is None:
            return None
        tp1_map = self.__dict__.get("_sigcopy_tp1", {})

        def _tp1_of(x):
            m = re.match(r"KRCP\s+([\d.]+)", str(getattr(x, "comment", "") or ""))
            try:
                return float(m.group(1)) if m else float(tp1_map.get(x.ticket, 0.0) or 0.0)
            except ValueError:
                return 0.0

        lim_type = getattr(mt5, "ORDER_TYPE_BUY_LIMIT", 2) if is_buy else getattr(mt5, "ORDER_TYPE_SELL_LIMIT", 3)
        n = 0
        for o in orders:
            if getattr(o, "magic", None) == self.SIGCOPY_MAGIC and o.type == lim_type \
                    and abs(float(getattr(o, "sl", 0.0) or 0.0) - sl) < tol and abs(_tp1_of(o) - tp1) < tol:
                n += 1
        for p in pos:
            if getattr(p, "magic", None) != self.SIGCOPY_MAGIC or (p.type == mt5.POSITION_TYPE_BUY) != is_buy:
                continue
            if abs(_tp1_of(p) - tp1) < tol and (tp1 > 0 or abs(float(getattr(p, "sl", 0.0) or 0.0) - sl) < tol):
                n += 1
        return n

    def _sigcopy_send_pending(self, req: dict, symbol: str, tag: str) -> tuple:
        """Đặt lệnh chờ; sàn báo sai kiểu khớp (10030) thì thử kiểu khác (RETURN -> IOC -> FOK)."""
        bad_fill = getattr(mt5, "TRADE_RETCODE_INVALID_FILL", 10030)
        last = (False, None, "")
        for fm in (getattr(mt5, "ORDER_FILLING_RETURN", 2), getattr(mt5, "ORDER_FILLING_IOC", 1), getattr(mt5, "ORDER_FILLING_FOK", 0)):
            r = dict(req, type_filling=fm)
            last = self._send_mt5_order_with_retry(r, symbol, context_tag=tag, max_retries=2)
            if last[0] or getattr(last[1], "retcode", None) != bad_fill:
                return last
        return last

    def _sigcopy_remove_order(self, order, why: str) -> bool:
        """Hủy 1 lệnh chờ copy kèo (luồng nền). Ghi lý do để bước theo dõi báo đúng khi lệnh biến mất."""
        self.__dict__.setdefault("_sigcopy_rm_why", {})[order.ticket] = why
        req = {"action": mt5.TRADE_ACTION_REMOVE, "order": order.ticket}
        ok, _res, err = self._send_mt5_order_with_retry(req, order.symbol, context_tag=f"SIGCOPY_RM_#{order.ticket}", max_retries=2)
        if not ok:
            self.__dict__["_sigcopy_rm_why"].pop(order.ticket, None)
            self._sigcopy_event(f"Hủy lệnh chờ #{order.ticket} THẤT BẠI ({err or 'sàn từ chối'}), sẽ thử lại.", notify=False)
        return ok

    def _sigcopy_button(self, data: str, cq_id: str, chat_id: str, token: str, who: str = "bạn"):
        """Nút Dời BE / Chốt 50% / Đóng hết (luồng nghe Telegram, đã kiểm quyền). Bấm 1 lần là làm.
        Việc gửi lệnh MT5 chạy ở luồng riêng; đang chạy dở thì bỏ lần bấm mới (chống bấm đúp)."""
        def _ans(text, alert=False):
            self._telegram_api_call(token, "answerCallbackQuery", {"callback_query_id": cq_id, "text": text, "show_alert": alert})
        if data == "cp_close":
            # 'Đóng hết' (người dùng yêu cầu 13/12/2026): đóng MỌI lệnh mọi mã nên hỏi xác nhận trước;
            # bấm 'Xác nhận đóng hết' trong 60 giây mới làm
            self.__dict__["_cp_close_ask"] = time.time()
            _ans("Bấm 'Xác nhận đóng hết' để làm.")
            syms = ", ".join(self._cp_all_symbols()) or "chưa có mã"
            head = f"{who} bấm Đóng hết." if who else "Bạn bấm Đóng hết."
            self._telegram_send_with_keyboard(
                token, chat_id,
                f"{head}\nXác nhận ĐÓNG MỌI LỆNH đang mở và HỦY MỌI LỆNH CHỜ ({syms}), gồm cả lệnh Magic khác, "
                f"lệnh copy và lệnh tay? Chỉ chừa lệnh GIỮ.\nNút xác nhận hết hạn sau {self._CP_CLOSE_CONFIRM_SECS} giây.",
                reply_markup={"inline_keyboard": [[{"text": "Xác nhận đóng hết", "callback_data": "cp_close_ok"},
                                                   {"text": "Không", "callback_data": "cp_close_no"}]]})
            return
        if data == "cp_close_no":
            self.__dict__["_cp_close_ask"] = 0
            _ans("Đã hủy, không đóng lệnh nào.")
            self._telegram_send_with_keyboard(token, chat_id, (f"{who}: " if who else "") + "Đã hủy Đóng hết, không đóng lệnh nào.")
            return
        if self.__dict__.get("_sigcopy_btn_busy"):
            _ans("Đang xử lý lần bấm trước, chờ chút.")
            return
        if data == "cp_close_ok":
            t0 = float(self.__dict__.get("_cp_close_ask") or 0)
            if time.time() - t0 > self._CP_CLOSE_CONFIRM_SECS:
                _ans("Hết hạn xác nhận, bấm lại Đóng hết.", alert=True)
                return
            self.__dict__["_cp_close_ask"] = 0
            data = "cp_close"
        self.__dict__["_sigcopy_btn_busy"] = True
        _ans("Đang xử lý...")
        threading.Thread(target=self._sigcopy_button_run, args=(data, chat_id, token, who), daemon=True).start()

    def _sigcopy_button_run(self, data: str, chat_id: str, token: str, who: str = "bạn"):
        try:
            label = dict((d, t) for t, d in self.SIGCOPY_BUTTONS).get(data, data)
            text = self._sigcopy_manual_action(data, who=who)
            if who and who not in text:
                text = f"{who} bấm nút {label}.\n" + text
        except Exception as e:
            text = f"Lỗi khi xử lý nút: {type(e).__name__}: {str(e)[:120]}"
            self._write_file_log(f"[COPY KÈO] Lỗi nút Telegram {data}: {e}", is_error=True)
        finally:
            self.__dict__["_sigcopy_btn_busy"] = False
        self._sigcopy_event(text, notify=False)
        try:
            self._telegram_send_with_keyboard(token, chat_id, text)
        except Exception:
            pass

    def _cp_all_symbols(self) -> list:
        """Các mã bot biết (Vàng, BTC, Dầu) cho nút Đóng hết. Luồng nền: chỉ đọc bản chụp / dict, không đọc ô Tk."""
        snap = self.__dict__.get("_sigcopy_snap") or {}
        prof = getattr(self, "profile_settings", None) or {}
        cands = [snap.get("symbol")] + [(prof.get(pk) or {}).get("symbol") for pk in ("XAUUSD", "BTCUSD")]
        cands.append((self.__dict__.get("_mm_sym_snap") or {}).get("USOIL") or self.MANUAL_MGR_DEFAULTS["USOIL"]["symbol"])
        out = []
        for s in cands:
            s = str(s or "").strip()
            if s and s not in out:
                out.append(s)
        return out

    def _cp_close_everything(self, who: str = "") -> str:
        """Nút Đóng hết (người dùng yêu cầu 13/12/2026, chạy sau khi bấm xác nhận): hủy MỌI lệnh chờ rồi đóng MỌI lệnh
        đang mở của các mã Vàng / BTC / Dầu, mọi Magic (copy kèo, lệnh tay, lệnh khác). Chỉ chừa lệnh GIỮ (/giu).
        Luồng nền; trả câu báo kết quả."""
        why = f"{who} bấm Đóng hết trên Telegram" if who else "bấm Đóng hết trên Telegram"
        syms = self._cp_all_symbols()
        if not syms:
            return "Đóng hết: chưa có mã nào để đóng."
        prot = self._cm_protected()
        fn = getattr(mt5, "orders_get", None)
        n_rm, rm_bad, ok_n, n_pos, pnl, bad, kept, unread = 0, [], 0, 0, 0.0, [], [], []
        for sym in syms:
            # Hủy lệnh chờ trước để không khớp thêm lệnh trong lúc đóng
            if fn is not None:
                with self._mt5_lock:
                    ords = fn(symbol=sym)
                for o in (ords or []):
                    if o.ticket in prot:
                        kept.append(f"#{o.ticket}")
                        continue
                    if getattr(o, "magic", None) == self.SIGCOPY_MAGIC:
                        ok = self._sigcopy_remove_order(o, why)
                    else:
                        ok, _r, _e = self._send_mt5_order_with_retry({"action": mt5.TRADE_ACTION_REMOVE, "order": o.ticket}, sym,
                                                                      context_tag=f"CPALL_RM_#{o.ticket}", max_retries=2)
                    if ok:
                        n_rm += 1
                    else:
                        rm_bad.append(f"#{o.ticket}")
            raw = self._positions_get_checked(symbol=sym)
            if raw is None:
                unread.append(sym)
                continue
            for p in raw:
                if p.ticket in prot:
                    kept.append(f"#{p.ticket}")
                    continue
                n_pos += 1
                ok, _m = self._close_single_pos(p, reason="CPALL")
                if ok:
                    ok_n += 1
                    pnl += float(getattr(p, "profit", 0.0) or 0.0)
                else:
                    bad.append(f"#{p.ticket}")
        self.log(f"🧹 [Đóng hết] {why}: đóng {ok_n}/{n_pos} lệnh, hủy {n_rm} lệnh chờ ({', '.join(syms)})")
        return (f"Đóng hết ({', '.join(syms)}):\n- Đã đóng {ok_n}/{n_pos} lệnh (mọi loại), lãi/lỗ khoảng {pnl:+.2f}$\n"
                f"- Hủy {n_rm} lệnh chờ"
                + (f"\n- KHÔNG đóng được: {', '.join(bad)}" if bad else "")
                + (f"\n- KHÔNG hủy được lệnh chờ: {', '.join(rm_bad)}" if rm_bad else "")
                + (f"\n- Không đọc được lệnh mã: {', '.join(unread)} (bấm lại sau)" if unread else "")
                + (f"\n- Giữ nguyên (lệnh GIỮ): {', '.join(kept)}" if kept else ""))

    def _sigcopy_manual_action(self, data: str, who: str = "bạn") -> str:
        """Làm việc của 1 nút trên mọi lệnh copy kèo (Magic SIGCOPY_MAGIC) mã Vàng đang mở. Trả câu báo kết quả. Luồng nền.
        who: người bấm (ghi vào lý do hủy lệnh chờ / dời BE)."""
        if data == "cp_close":
            # Đóng hết (người dùng yêu cầu 13/12/2026, đã bấm xác nhận): mọi lệnh mọi mã, xem _cp_close_everything
            return self._cp_close_everything(who)
        snap = self.__dict__.get("_sigcopy_snap") or {}
        symbol = str(snap.get("symbol", "") or "")
        if not symbol:
            return "Chưa có mã Vàng ở tab XAUUSD."
        raw = self._positions_get_checked(symbol=symbol)
        if raw is None:
            return "Không đọc được lệnh từ MT5, bấm lại sau."
        prot = self._cm_protected()
        kept = [p for p in raw if p.ticket in prot and getattr(p, "magic", None) == self.SIGCOPY_MAGIC]
        raw = [p for p in raw if p.ticket not in prot]
        mine = [p for p in raw if getattr(p, "magic", None) == self.SIGCOPY_MAGIC]
        if data in self._SIGCOPY_CLOSE_SIDE:
            # Đóng/Hủy BUY, Đóng/Hủy SELL (người dùng yêu cầu 13/12/2026, thay bản 02/12): CHỈ lệnh copy kèo + lệnh chờ
            # copy kèo đúng chiều đó. Lệnh tay (Magic 0) và lệnh Magic khác KHÔNG đụng.
            want = self._SIGCOPY_CLOSE_SIDE[data]
            buy_t = getattr(mt5, "POSITION_TYPE_BUY", 0)
            sel = [p for p in mine if (getattr(p, "type", -1) == buy_t) == want]
            kept = [p for p in kept if (getattr(p, "type", -1) == buy_t) == want]
            word = "Đóng/Hủy BUY" if want else "Đóng/Hủy SELL"
            n_rm = self._sigcopy_cancel_all(f"{who} bấm {word} trên Telegram" if who else f"bấm {word} trên Telegram",
                                            include_manual=False, side=want)
            sw = " BUY" if want else " SELL"
            ok_n, pnl, bad = 0, 0.0, []
            for p in sel:
                ok, _m = self._close_single_pos(p, reason="CPALL")
                if ok:
                    ok_n += 1
                    pnl += float(getattr(p, "profit", 0.0) or 0.0)
                else:
                    bad.append(f"#{p.ticket}")
            return (f"{word}:\n- Đã đóng {ok_n}/{len(sel)} lệnh copy kèo{sw}, lãi/lỗ khoảng {pnl:+.2f}$\n"
                    f"- Hủy {n_rm} lệnh chờ copy kèo{sw}\n- Lệnh tay không đụng"
                    + (f"\n- KHÔNG đóng được: {', '.join(bad)}" if bad else "")
                    + (f"\n- Giữ nguyên (lệnh GIỮ): {', '.join(f'#{p.ticket}' for p in kept)}" if kept else ""))
        if not mine:
            return "Không có lệnh copy kèo nào đang mở."
        with self._mt5_lock:
            info = mt5.symbol_info(symbol)
        digits = int(getattr(info, "digits", 2) or 2) if info else 2
        done, skip = [], []
        if data == "cp_be":
            # Nút Dời BE (01/12/2026): lệnh lãi đủ xa -> dời SL về Entry + BE+; lệnh đang lỗ -> dời TP về Entry + BE+
            return self._sigcopy_be_command(f"{who} bấm Dời BE trên Telegram" if who else "bấm trên Telegram")
        elif data == "cp_half":
            # Chốt 50% thống nhất cơ cấu (15/12/2026): nhiều lệnh cùng chiều -> đóng ceil(N/2) lệnh Entry xấu nhất
            # (5 đóng 3, 4 đóng 2, 3 đóng 2, 2 đóng 1); chỉ có 1 lệnh -> cắt 50% lot. Các lệnh đẹp còn lại chuyển gồng tự do
            # (không trượt SL, xóa TP cứng trên sàn để không quản lý TP nữa).
            step = float(getattr(info, "volume_step", 0.01) or 0.01) if info else 0.01
            vmin = float(getattr(info, "volume_min", step) or step) if info else step
            pnl = 0.0
            kept_free = []
            free_set = self._sigcopy_free_run()
            free_changed = False
            by_side = {}
            for p in mine:
                by_side.setdefault(p.type == mt5.POSITION_TYPE_BUY, []).append(p)
            for is_buy_g, grp in by_side.items():
                to_close, to_keep, is_single = self._sigcopy_pick_worst_half(grp, is_buy_g)
                if not is_single:
                    for p in to_close:
                        ok, _m = self._close_single_pos(p, reason="CPHALF")
                        if ok:
                            done.append(f"{self._sigcopy_tk(p.ticket)} ({float(p.volume):g} lot @ {float(p.price_open):.{digits}f})")
                            pnl += float(getattr(p, "profit", 0.0) or 0.0)
                        else:
                            skip.append(f"#{p.ticket} MT5 từ chối")
                    for p in to_keep:
                        if p.ticket not in free_set:
                            free_set.add(p.ticket)
                            free_changed = True
                        if float(getattr(p, "tp", 0.0) or 0.0) > 0:
                            try:
                                self._modify_position_sltp(p, float(getattr(p, "sl", 0.0) or 0.0), 0.0)
                            except Exception:
                                pass
                        kept_free.append(f"{self._sigcopy_tk(p.ticket)} ({float(p.volume):g} lot @ {float(p.price_open):.{digits}f})")
                else:
                    p = to_keep[0]
                    half = round(math.floor(float(p.volume) / 2.0 / step + 1e-9) * step, 8)
                    if half < vmin - 1e-9:
                        skip.append(f"#{p.ticket} lot {float(p.volume):g} quá nhỏ, không chia đôi được")
                        continue
                    part = types.SimpleNamespace(ticket=p.ticket, symbol=p.symbol, type=p.type, volume=half,
                                                 magic=p.magic, profit=float(getattr(p, "profit", 0.0) or 0.0))
                    ok, _m = self._close_single_pos(part, reason="CPHALF")
                    if ok:
                        done.append(f"{self._sigcopy_tk(p.ticket)} (cắt {half:g}/{float(p.volume):g} lot)")
                        pnl += part.profit * half / float(p.volume)
                        if p.ticket not in free_set:
                            free_set.add(p.ticket)
                            free_changed = True
                        if float(getattr(p, "tp", 0.0) or 0.0) > 0:
                            try:
                                self._modify_position_sltp(p, float(getattr(p, "sl", 0.0) or 0.0), 0.0)
                            except Exception:
                                pass
                        rem_v = max(round(float(p.volume) - half, 8), 0.0)
                        kept_free.append(f"{self._sigcopy_tk(p.ticket)} (còn {rem_v:g} lot)")
                    else:
                        skip.append(f"#{p.ticket} MT5 từ chối")
            if free_changed:
                self._sigcopy_free_run_save()
            head = f"Chốt 50%: đã chốt {len(done)}/{len(mine)} lệnh copy (lãi/lỗ khoảng {pnl:+.2f}$)"
            return (head
                    + "".join(f"\n- Đóng (Entry xấu): {x}" for x in done)
                    + (("\n- Giữ gồng tự do (tắt trượt SL, bỏ TP): " + ", ".join(kept_free)) if kept_free else "")
                    + "".join(f"\n- Bỏ qua {x}" for x in skip))
        else:
            return "Nút không rõ."
        return head + "".join(f"\n- {x}" for x in done) + "".join(f"\n- Bỏ qua {x}" for x in skip)

    def _sigcopy_key(self, obj, is_order: bool = False) -> tuple:
        """Khóa nhận kèo của 1 lệnh copy: (BUY?, TP1). TP1 lấy ở comment 'KRCP <TP1>' hoặc bảng _sigcopy_tp1."""
        if is_order:
            is_buy = int(getattr(obj, "type", -1)) in (2, 4, 6)
        else:
            is_buy = (getattr(obj, "type", -1) == getattr(mt5, "POSITION_TYPE_BUY", 0))
        m = re.match(r"KRCP\s+([\d.]+)", str(getattr(obj, "comment", "") or ""))
        try:
            tp1 = float(m.group(1)) if m else float(self.__dict__.get("_sigcopy_tp1", {}).get(obj.ticket, 0.0) or 0.0)
        except (TypeError, ValueError):
            tp1 = 0.0
        return (bool(is_buy), round(tp1, 2))

    def _sigcopy_be_try(self, p, be_plus: float, min_d: float, digits: int) -> str:
        """Dời BE 1 lệnh copy theo lệnh (nút / tin admin): giá đã qua Entry + BE+ đủ xa -> dời SL về đó ('sl');
        giá còn ở phía lỗ đủ xa -> dời TP về Entry + BE+ để giá quay về hòa vốn là thoát ('tp');
        giá quá sát mức đó -> 'wait' (thử lại sau); MT5 từ chối -> 'fail'. Luồng nền."""
        is_buy = (p.type == mt5.POSITION_TYPE_BUY)
        target = round((p.price_open + be_plus) if is_buy else (p.price_open - be_plus), digits)
        cur = float(p.price_current)
        if (is_buy and target < cur - min_d) or ((not is_buy) and target > cur + min_d):
            return "sl" if self._modify_position_sltp(p, target, p.tp) else "fail"
        if (is_buy and target > cur + min_d) or ((not is_buy) and target < cur - min_d):
            return "tp" if self._modify_position_sltp(p, p.sl, target) else "fail"
        return "wait"

    def _sigcopy_be_watch_apply(self, p, be_plus: float, min_d: float, digits: int) -> bool:
        """Thử lại dời BE cho lệnh đang chờ (danh sách _sigcopy_be_watch). Luồng nền (qua _dispatch_pos_action_async)."""
        res = self._sigcopy_be_try(p, be_plus, min_d, digits)
        st = self.__dict__.setdefault("_sigcopy_be_state", {"r": {}, "done": set(), "moved": set()})
        watch = self.__dict__.setdefault("_sigcopy_be_watch", set())
        side = "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL"
        if res == "sl":
            st["done"].add(p.ticket)
            st["moved"].add(p.ticket)
            watch.discard(p.ticket)
            self._sigcopy_event(f"Dời BE lệnh copy {side} {self._sigcopy_tk(p.ticket)}\n- SL về Entry+{be_plus:g}")
            return True
        if res == "tp":
            self.__dict__.setdefault("_sigcopy_be_tp", set()).add(p.ticket)
            watch.discard(p.ticket)
            self._sigcopy_event(f"Dời BE lệnh copy {side} {self._sigcopy_tk(p.ticket)}\n- Đang lỗ: TP về Entry+{be_plus:g} (giá về hòa vốn là thoát)")
            return True
        return False

    def _sigcopy_be_command(self, why: str) -> str:
        """Lệnh dời BE cho MỌI lệnh copy đang mở (nút Dời BE / tin 'SL BE' của admin, người dùng yêu cầu 01/12/2026).
        Lệnh lãi đủ xa: SL về Entry + BE+. Lệnh đang lỗ: TP về Entry + BE+ (chờ giá về hòa vốn thì thoát).
        Lệnh quá sát mức đó: ghi vào danh sách chờ, _sigcopy_be_step thử lại mỗi giây. Kèo của các lệnh này được
        đánh dấu 'đã BE' để hủy lệnh chờ còn lại (nếu bật ô). Luồng nền; trả câu báo kết quả."""
        snap = self.__dict__.get("_sigcopy_snap") or {}
        symbol = str(snap.get("symbol", "") or "")
        if not symbol:
            return "Chưa có mã Vàng ở tab XAUUSD."
        raw = self._positions_get_checked(symbol=symbol)
        if raw is None:
            return "Không đọc được lệnh từ MT5, thử lại sau."
        prot = self._cm_protected()
        mine = [p for p in raw if getattr(p, "magic", None) == self.SIGCOPY_MAGIC and p.ticket not in prot]
        if not mine:
            return "Không có lệnh copy kèo nào đang mở."
        with self._mt5_lock:
            info = mt5.symbol_info(symbol)
        digits = int(getattr(info, "digits", 2) or 2) if info else 2
        tols = self._get_symbol_tolerances(symbol)
        min_d, eps = float(tols.get("min_stop_dist", 0.0) or 0.0), tols.get("eps_equal", 0.05)
        be_plus = float(snap.get("be_plus", 0.2) or 0.0)
        st = self.__dict__.setdefault("_sigcopy_be_state", {"r": {}, "done": set(), "moved": set()})
        watch = self.__dict__.setdefault("_sigcopy_be_watch", set())
        tp_set = self.__dict__.setdefault("_sigcopy_be_tp", set())
        be_keys = self.__dict__.setdefault("_sigcopy_be_keys", set())
        sl_n, tp_n, wait_n, skip = [], [], [], []
        for p in mine:
            be_keys.add(self._sigcopy_key(p))
            if self._is_pos_at_be(p, eps):
                skip.append(f"{self._sigcopy_tk(p.ticket)} SL đã ở Entry")
                continue
            res = self._sigcopy_be_try(p, be_plus, min_d, digits)
            if res == "sl":
                st["done"].add(p.ticket)
                st["moved"].add(p.ticket)
                watch.discard(p.ticket)
                sl_n.append(f"{self._sigcopy_tk(p.ticket)}")
            elif res == "tp":
                tp_set.add(p.ticket)
                watch.discard(p.ticket)
                tp_n.append(f"{self._sigcopy_tk(p.ticket)}")
            else:
                watch.add(p.ticket)
                wait_n.append(f"{self._sigcopy_tk(p.ticket)}" + (" (MT5 từ chối, thử lại)" if res == "fail" else ""))
        self.log(f"[Copy kèo {symbol}] Dời BE ({why}): SL về Entry+{be_plus:g}: {len(sl_n)} lệnh, "
                 f"chờ giá về Entry+{be_plus:g} thoát: {len(tp_n)} lệnh, đang chờ: {len(wait_n)} lệnh")
        parts = [f"Dời BE ({why}):"]
        if sl_n:
            parts.append(f"dời SL về Entry+{be_plus:g}: {', '.join(sl_n)}.")
        if tp_n:
            parts.append(f"đang lỗ, đã dời TP về Entry+{be_plus:g} (giá về hòa vốn là thoát): {', '.join(tp_n)}.")
        if wait_n:
            parts.append(f"giá đang sát Entry, bot tự làm tiếp khi giá cách đủ xa: {', '.join(wait_n)}.")
        if skip:
            parts.append(f"Bỏ qua: {'; '.join(skip)}.")
        return "\n- ".join(parts)

    def _sigcopy_cancel_all(self, why: str = "bạn hủy bằng lệnh /copy_cancel", include_manual: bool = False, side=None) -> int:
        """Lệnh Telegram /copy_cancel (luồng nền): hủy mọi lệnh chờ copy kèo của mã Vàng. include_manual=True (nút Đóng hết,
        người dùng yêu cầu 01/12/2026): hủy cả lệnh chờ bạn tự đặt (Magic 0). side True/False: chỉ lệnh chờ BUY/SELL
        (nút Đóng/Hủy BUY, SELL 02/12/2026); None = mọi chiều. Trả số lệnh đã gửi hủy."""
        symbol = str((self.__dict__.get("_sigcopy_snap") or {}).get("symbol", "") or "")
        fn = getattr(mt5, "orders_get", None)
        if not symbol or fn is None:
            return 0
        with self._mt5_lock:
            raw = fn(symbol=symbol)
        n = 0
        for o in (raw or []):
            mg = getattr(o, "magic", None)
            if side is not None and (int(getattr(o, "type", -1)) in (2, 4, 6)) != side:
                continue
            if o.ticket in self._cm_protected():
                continue  # lệnh chờ GIỮ (/giu): không hủy
            if (mg == self.SIGCOPY_MAGIC or (include_manual and mg == 0)) and self._sigcopy_remove_order(o, why):
                n += 1
        return n

    def _sigcopy_kill_keys(self, symbol: str, tick, orders: list) -> dict:
        """Kèo (khóa (BUY?, TP1)) cần hủy lệnh chờ còn lại -> lý do (người dùng yêu cầu 01/12/2026):
        kèo đã có lệnh KHỚP và giá chạm TP1 (nhớ cả khi lệnh đã đóng ở TP1), hoặc lệnh của kèo đã dời SL về Entry
        (tự dời / nút Dời BE / tin BE admin). Kèo không còn lệnh chờ lẫn lệnh mở thì quên. Đọc lệnh MT5 lỗi -> {} (không hủy)."""
        filled = self.__dict__.setdefault("_sigcopy_filled_keys", set())
        be_keys = self.__dict__.setdefault("_sigcopy_be_keys", set())
        tp1_hit = self.__dict__.setdefault("_sigcopy_tp1_hit_keys", set())
        try:
            pos = self._positions_get_checked(symbol=symbol)
            if pos is None:
                return {}
            eps = self._get_symbol_tolerances(symbol).get("eps_equal", 0.05)
            live = {self._sigcopy_key(o, is_order=True) for o in orders}
            for p in pos:
                if getattr(p, "magic", None) != self.SIGCOPY_MAGIC:
                    continue
                k = self._sigcopy_key(p)
                live.add(k)
                filled.add(k)
                if self._is_pos_at_be(p, eps):
                    be_keys.add(k)
            for st in (filled, be_keys, tp1_hit):
                st.intersection_update(live)
            bid = float(getattr(tick, "bid", 0.0) or 0.0) if tick is not None else 0.0
            ask = float(getattr(tick, "ask", 0.0) or 0.0) if tick is not None else 0.0
            out = {}
            for k in filled:
                is_buy, tp1 = k
                if k not in tp1_hit and tp1 > 0 and bid > 0 and ((is_buy and bid >= tp1) or ((not is_buy) and ask <= tp1)):
                    tp1_hit.add(k)
                if k in tp1_hit:
                    out[k] = f"kèo đã có lệnh khớp và giá đã chạm TP1 {tp1:g}"
            for k in be_keys:
                out.setdefault(k, "lệnh của kèo đã dời SL về Entry")
            return out
        except Exception:
            return {}

    def _sigcopy_tk(self, ticket) -> str:
        """'Entry N #ticket' cho lệnh copy bot đặt (người dùng yêu cầu 11/12/2026: phân biệt Entry 1, 2...); lệnh không rõ
        (lệnh tay, đặt trước khi mở app) -> '#ticket'. Nhớ trong bộ nhớ, tắt app là mất nhãn."""
        try:
            n = self.__dict__.get("_sigcopy_eno", {}).get(int(ticket))
        except Exception:
            n = None
        return f"Entry {n} #{ticket}" if n else f"#{ticket}"

    def _sigcopy_gone_flush(self):
        """Báo 1 tin cho mọi lệnh chờ copy kèo vừa biến mất (đã hủy / đã khớp / không còn trên MT5). 1 lệnh: tin như cũ."""
        buf = self.__dict__.get("_sigcopy_gone_buf") or []
        items, buf[:] = list(buf), []
        if not items:
            return
        if len(items) == 1:
            kind, t, info, why = items[0]
            if kind == "rm":
                self._sigcopy_event(f"Đã hủy lệnh chờ {self._sigcopy_tk(t)} ({info})\n- Lý do: {why}.")
            elif kind == "fill":
                self._sigcopy_event(f"Lệnh chờ {self._sigcopy_tk(t)} ({info}) ĐÃ KHỚP.")
            else:
                self._sigcopy_event(f"Lệnh chờ {self._sigcopy_tk(t)} ({info}) không còn trên MT5 (đã khớp rồi đóng, hoặc bị hủy ngoài bot).")
            return
        parts = []
        rm = [x for x in items if x[0] == "rm"]
        if rm:
            whys = {x[3] for x in rm}
            head = f"Đã hủy {len(rm)} lệnh chờ" + (f" (lý do: {rm[0][3]})" if len(whys) == 1 else "") + ":"
            parts.append(head + "".join(f"\n- {self._sigcopy_tk(t)} ({info})" + ("" if len(whys) == 1 else f": {why}")
                                        for _k, t, info, why in rm))
        fill = [x for x in items if x[0] == "fill"]
        if fill:
            parts.append(f"{len(fill)} lệnh chờ ĐÃ KHỚP:" + "".join(f"\n- {self._sigcopy_tk(t)} ({info})" for _k, t, info, _w in fill))
        lost = [x for x in items if x[0] == "lost"]
        if lost:
            parts.append(f"{len(lost)} lệnh chờ không còn trên MT5 (đã khớp rồi đóng, hoặc bị hủy ngoài bot):"
                         + "".join(f"\n- {self._sigcopy_tk(t)} ({info})" for _k, t, info, _w in lost))
        self._sigcopy_event("\n".join(parts))

    def _sigcopy_pending_step(self, cfg: dict, act: bool):
        """Lệnh chờ copy kèo đang treo (luồng giao diện, mỗi giây): báo khi khớp / bị hủy; act=True thì tự hủy khi
        quá 'Thời gian chờ' (giờ, theo giờ server MT5) hoặc giá chạy tới TP1 trước khi khớp. Trả dòng bảng; None nếu đọc MT5 lỗi.
        Tự hủy chỉ chạy khi app mở: tắt app thì lệnh chờ vẫn nằm trên MT5."""
        symbol = cfg.get("symbol") or ""
        fn = getattr(mt5, "orders_get", None)
        if not symbol or fn is None:
            return []
        with self._mt5_lock:
            raw = fn(symbol=symbol)
            tick = mt5.symbol_info_tick(symbol)
        if raw is None:
            return None
        mine = {o.ticket: o for o in raw if getattr(o, "magic", None) == self.SIGCOPY_MAGIC}
        known = self.__dict__.setdefault("_sigcopy_pend_known", {})
        rm_why = self.__dict__.setdefault("_sigcopy_rm_why", {})
        gone = [t for t in known if t not in mine]
        # Gộp tin (người dùng yêu cầu 11/12/2026: hủy nhiều lệnh chờ báo 1 tin thôi): gom lệnh chờ biến mất,
        # đủ 2 giây không có lệnh mới biến mất thì báo 1 tin
        buf = self.__dict__.setdefault("_sigcopy_gone_buf", [])
        if gone:
            pos = self._positions_get_checked(symbol=symbol)
            if pos is not None:
                pos_t = {p.ticket for p in pos}
                for t in gone:
                    info = known.pop(t)
                    why = rm_why.pop(t, None)
                    buf.append(("rm", t, info, why) if why else (("fill" if t in pos_t else "lost"), t, info, None))
                self.__dict__["_sigcopy_gone_ts"] = time.monotonic()
        if buf and time.monotonic() - self.__dict__.get("_sigcopy_gone_ts", 0.0) >= 2.0:
            self._sigcopy_gone_flush()
        hours = float(cfg.get("pending_hours", 2.0) or 0.0)
        is_ui_thread = (threading.current_thread() is threading.main_thread())
        # Kèo đã có lệnh khớp mà giá chạm TP1, hoặc lệnh của kèo đã dời BE -> hủy lệnh chờ còn lại (ô cancel_on_tp1, 01/12/2026)
        kill_why = self._sigcopy_kill_keys(symbol, tick, list(mine.values()))
        if not cfg.get("cancel_on_tp1"):
            kill_why = {}
        rows = []
        for t, o in mine.items():
            is_buy = (o.type == getattr(mt5, "ORDER_TYPE_BUY_LIMIT", 2))
            side = "BUY LIMIT" if is_buy else "SELL LIMIT"
            known.setdefault(t, f"{side} {o.price_open:g}")
            age_s = (float(tick.time) - float(getattr(o, "time_setup", 0) or 0)) if tick is not None else 0.0
            why = None
            # Giá chạy tới TP1 mà CHƯA khớp lệnh nào của kèo: KHÔNG hủy, đợi giá quay về vùng Entry (người dùng yêu cầu 01/12/2026)
            if hours > 0 and age_s > hours * 3600.0:
                why = f"quá {hours:g} giờ chưa khớp"
            if why is None:
                why = kill_why.get(self._sigcopy_key(o, is_order=True))
            if t in self._cm_protected():
                why = None
                status = "Lệnh GIỮ: bot không tự hủy (/bo_giu để bỏ)"
            elif t in rm_why:
                status = "Đang hủy..."
            elif why and act:
                status = f"Đang hủy: {why}"
                if is_ui_thread:
                    self._dispatch_pos_action_async(("SIGCOPY_RM", t), self._sigcopy_remove_order, o, why)
                else:
                    self._sigcopy_remove_order(o, why)
            elif not act:
                status = "Copy kèo đang TẮT - bot không tự hủy lệnh chờ"
            else:
                left = (f", tự hủy sau {max(0.0, hours * 60 - age_s / 60):.0f} phút" if hours > 0 else ", không tự hủy")
                status = f"Chờ khớp{left}"
            rows.append({"ticket": t, "symbol": symbol, "time": 0, "type": side,
                         "volume": float(getattr(o, "volume_current", 0.0) or getattr(o, "volume_initial", 0.0) or 0.0),
                         "price_open": float(o.price_open), "price_current": float(getattr(o, "price_current", 0.0) or 0.0),
                         "sl": float(getattr(o, "sl", 0.0) or 0.0), "tp": float(getattr(o, "tp", 0.0) or 0.0),
                         "profit": 0.0, "one_r": None, "cur_r": None, "status": status, "digits": 2})
        return rows

    def _sigcopy_tab_visible(self) -> bool:
        try:
            return str(self.bottom_notebook.select()) == str(self.sigcopy_tab)
        except Exception:
            return False

    def _sigcopy_be_step(self, cfg: dict, act: bool):
        """Lệnh copy (Magic SIGCOPY_MAGIC, mã Vàng) đang mở: dời SL về Entry + BE+ đúng 1 lần khi giá chạm TP1 của kèo
        (lưu ở comment 'KRCP <TP1>') hoặc khi lãi đạt 1R, tùy ô. Không đóng lệnh, không nới SL. act=False: chỉ đọc để hiện bảng.
        Trả danh sách dòng bảng; None nếu đọc lệnh MT5 lỗi."""
        symbol = cfg.get("symbol") or ""
        raw = self._positions_get_checked(symbol=symbol) if symbol else []
        if raw is None:
            return None
        mine = [p for p in raw if getattr(p, "magic", None) == self.SIGCOPY_MAGIC]
        st = self.__dict__.setdefault("_sigcopy_be_state", {"r": {}, "done": set(), "moved": set()})
        open_t = {p.ticket for p in mine}
        for t in [t for t in st["r"] if t not in open_t]:
            st["r"].pop(t, None)
        st["done"].intersection_update(open_t)
        st["moved"].intersection_update(open_t)
        # Lệnh đã nhận lệnh dời BE (nút / tin admin): chờ giá cách Entry đủ xa (watch) hoặc đã dời TP về Entry+ (tp_set)
        watch = self.__dict__.setdefault("_sigcopy_be_watch", set())
        tp_set = self.__dict__.setdefault("_sigcopy_be_tp", set())
        watch.intersection_update(open_t)
        tp_set.intersection_update(open_t)
        # Mốc TP (để trượt SL) của lệnh mở trước khi bật trượt: ticket -> TP trên sàn lúc bot bỏ TP
        anc_map = self.__dict__.setdefault("_sigcopy_anchor", {})
        for t in [t for t in anc_map if t not in open_t]:
            anc_map.pop(t, None)
        # Chốt 50% tại TP1 & chế độ gồng tự do sau chốt 50% (15/12/2026): không trượt SL, không quản lý TP nữa
        free_run = self._sigcopy_free_run()
        free_n0 = len(free_run)
        free_run.intersection_update(open_t)
        if len(free_run) != free_n0:
            self._sigcopy_free_run_save()
        half_done = self.__dict__.setdefault("_sigcopy_tp1_half_done", set())
        half_inflight = self.__dict__.setdefault("_sigcopy_tp1_half_inflight", set())
        half_done.intersection_update(open_t)
        half_inflight.intersection_update(open_t)
        half_done.update(free_run)
        # Báo Telegram khi lệnh copy đóng (người dùng yêu cầu 02/12/2026; chỉ khi Copy kèo BẬT)
        self._cm_track_closed("copy", self.__dict__.setdefault("_sigcopy_open_known", {}), mine, act)
        if not mine:
            return []
        tols = self._get_symbol_tolerances(symbol)
        eps_eq = tols.get("eps_equal", 0.05)
        min_stop_d = tols.get("min_stop_dist", 0.0)
        with self._mt5_lock:
            sym_info = mt5.symbol_info(symbol)
        digits = sym_info.digits if sym_info else 2
        pt_sym = float(getattr(sym_info, "point", 0.0) or 0.0) or (10 ** -digits)
        broker_stop_d = max(float(getattr(sym_info, "trade_stops_level", 0) or 0) * pt_sym, pt_sym)
        scalp_step_d = max(eps_eq, pt_sym)
        vol_step = float(getattr(sym_info, "volume_step", 0.01) or 0.01) if sym_info else 0.01
        vol_min = float(getattr(sym_info, "volume_min", vol_step) or vol_step) if sym_info else vol_step
        be_mode, be_plus = cfg.get("be_mode", "tp1"), float(cfg.get("be_plus", 0.2))
        tp_mode = str(cfg.get("tp_mode", "each"))
        be_price = float(cfg.get("be_price", 5.0))
        tp1_map = self.__dict__.get("_sigcopy_tp1", {})
        trail = float(cfg.get("trail_price", 0.0) or 0.0)
        is_ui_thread = (threading.current_thread() is threading.main_thread())
        prot_set = self._cm_protected()
        # Chốt 50% tại TP1 (15/12/2026): cùng cơ cấu với nút Chốt 50% Telegram:
        # gom theo từng kèo (chiều, TP1) khi chạm TP1 -> nếu >= 2 lệnh thì đóng ceil(N/2) lệnh Entry xấu nhất (5->3, 3->2, 2->1)
        # và chuyển các lệnh Entry đẹp còn lại sang gồng tự do (tắt trượt SL, bỏ TP); nếu chỉ 1 lệnh thì cắt 50% lot.
        half_tp1_just_dispatched = set()
        if act and tp_mode == "half_tp1":
            tp1_groups = {}
            for p_h in mine:
                if p_h.ticket in prot_set or p_h.ticket in half_done or p_h.ticket in half_inflight:
                    continue
                is_buy_h = (p_h.type == mt5.POSITION_TYPE_BUY)
                mh = re.match(r"KRCP\s+([\d.]+)", str(getattr(p_h, "comment", "") or ""))
                try:
                    tp1_h = float(mh.group(1)) if mh else float(tp1_map.get(p_h.ticket, 0.0) or 0.0)
                except ValueError:
                    tp1_h = 0.0
                if tp1_h <= 0:
                    continue
                hit_tp1 = (p_h.price_current >= tp1_h - 1e-9) if is_buy_h else (p_h.price_current <= tp1_h + 1e-9)
                if not hit_tp1:
                    continue
                gkey = (is_buy_h, round(tp1_h, digits))
                tp1_groups.setdefault(gkey, []).append((p_h, tp1_h))
            free_dirty = False
            for (is_buy_g, _tp1_r), items in tp1_groups.items():
                tp1_g = items[0][1]
                to_close, to_keep, is_single = self._sigcopy_pick_worst_half([x[0] for x in items], is_buy_g)
                if not is_single:
                    for p_c in to_close:
                        half_inflight.add(p_c.ticket)
                        half_tp1_just_dispatched.add(p_c.ticket)
                        vol_c = float(getattr(p_c, "volume", 0.0) or 0.0)
                        if is_ui_thread:
                            self._dispatch_pos_action_async(
                                ("SIGCOPY_TP1H", p_c.ticket), self._sigcopy_tp1_half_exec,
                                p_c, vol_c, tp1_g, digits, True
                            )
                        else:
                            self._sigcopy_tp1_half_exec(p_c, vol_c, tp1_g, digits, True)
                    for p_k in to_keep:
                        half_done.add(p_k.ticket)
                        if p_k.ticket not in free_run:
                            free_run.add(p_k.ticket)
                            free_dirty = True
                else:
                    p0 = to_keep[0]
                    vol_h = float(getattr(p0, "volume", 0.0) or 0.0)
                    half_v = round(math.floor(vol_h / 2.0 / vol_step + 1e-9) * vol_step, 8)
                    if half_v >= vol_min - 1e-9:
                        half_inflight.add(p0.ticket)
                        half_tp1_just_dispatched.add(p0.ticket)
                        if is_ui_thread:
                            self._dispatch_pos_action_async(
                                ("SIGCOPY_TP1H", p0.ticket), self._sigcopy_tp1_half_exec,
                                p0, half_v, tp1_g, digits, False
                            )
                        else:
                            self._sigcopy_tp1_half_exec(p0, half_v, tp1_g, digits, False)
                    else:
                        half_done.add(p0.ticket)
                        if p0.ticket not in free_run:
                            free_run.add(p0.ticket)
                            free_dirty = True
                        self.log(f"[Copy kèo {symbol}] Chạm TP1 {tp1_g:g}: {self._sigcopy_tk(p0.ticket)} lot {vol_h:g} quá nhỏ không chia đôi được -> giữ gồng tự do")
            if free_dirty:
                self._sigcopy_free_run_save()
        rows = []
        for p in mine:
            is_buy = (p.type == mt5.POSITION_TYPE_BUY)
            side = "BUY" if is_buy else "SELL"
            sl = float(getattr(p, "sl", 0.0) or 0.0)
            at_be = self._is_pos_at_be(p, eps_eq)
            one_r = st["r"].get(p.ticket)
            if one_r is None and sl > 0 and not at_be and abs(p.price_open - sl) > eps_eq:
                one_r = st["r"][p.ticket] = abs(p.price_open - sl)
            move = (p.price_current - p.price_open) if is_buy else (p.price_open - p.price_current)
            cur_r = (move / one_r) if one_r else None
            m = re.match(r"KRCP\s+([\d.]+)", str(getattr(p, "comment", "") or ""))
            try:
                tp1 = float(m.group(1)) if m else float(tp1_map.get(p.ticket, 0.0) or 0.0)
            except ValueError:
                tp1 = 0.0
            target = round((p.price_open + be_plus) if is_buy else (p.price_open - be_plus), digits)
            # Trượt SL sau TP (người dùng yêu cầu 09/12/2026): mốc = TP riêng của lệnh (comment 'KRCP <TP1> <TP lệnh>');
            # giá đi quá mốc k bước -> SL khóa mốc + (k - 1) bước (VD mốc 10, bước 2: đi 12 khóa 10, đi 14 khóa 12).
            # Không có mốc -> TP1 của kèo; không có TP1 -> trượt từ Entry (bước 1 về Entry + BE+). Chỉ nhích lên, không lùi.
            cur_tp = float(getattr(p, "tp", 0.0) or 0.0)
            tr_cand, tp_rm, anchor = None, False, 0.0
            in_free_run = (p.ticket in free_run)
            trail_eff = 0.0 if (in_free_run or tp_mode == "half_tp1") else trail
            if trail_eff > 0:
                m2 = re.match(r"KRCP\s+[\d.]+\s+([\d.]+)", str(getattr(p, "comment", "") or ""))
                try:
                    anchor = float(m2.group(1)) if m2 else float(anc_map.get(p.ticket, 0.0) or 0.0)
                except ValueError:
                    anchor = 0.0
                if anchor <= 0 and cur_tp > 0 and tp1 > 0 and p.ticket not in tp_set:
                    # Lệnh mở trước khi bật trượt: TP trên sàn xa ít nhất bằng TP1 = TP của admin -> lấy làm mốc, bỏ TP trên sàn
                    # (TP về Entry+BE+ của lệnh lỗ do nút Dời BE thì gần hơn TP1 -> giữ nguyên)
                    if ((cur_tp - p.price_open) if is_buy else (p.price_open - cur_tp)) >= abs(tp1 - p.price_open) - eps_eq:
                        anchor = anc_map[p.ticket] = cur_tp
                if anchor <= 0:
                    anchor = tp1
                tp_rm = act and anchor > 0 and cur_tp > 0 and round(cur_tp, digits) == round(anchor, digits)
                anc_d = ((anchor - p.price_open) if is_buy else (p.price_open - anchor)) if anchor > 0 else 0.0
                k_step = lock_d = None
                if anc_d > 0:
                    if move >= anc_d + trail_eff - 1e-9:
                        k_step = int((move - anc_d) / trail_eff + 1e-9)
                        lock_d = anc_d + (k_step - 1) * trail_eff
                elif move >= trail_eff - 1e-9:
                    k_step = int(move / trail_eff + 1e-9)
                    lock_d = max(be_plus, (k_step - 1) * trail_eff)
                if act and k_step:
                    cand = round((p.price_open + lock_d) if is_buy else (p.price_open - lock_d), digits)
                    better = (sl <= 0) or (cand > sl + eps_eq * 0.5 if is_buy else cand < sl - eps_eq * 0.5)
                    room = (cand <= p.price_current - min_stop_d) if is_buy else (cand >= p.price_current + min_stop_d)
                    if better and room:
                        tr_cand = (cand, k_step)
            if act and cur_tp > 0 and p.ticket not in tp_set and (
                in_free_run or (tp_mode == "half_tp1" and tp1 > 0 and round(cur_tp, digits) == round(tp1, digits))
            ):
                tp_rm = True
            if p.ticket in prot_set:
                status = "Lệnh GIỮ: bot không đụng (/bo_giu để bỏ)"
            elif p.ticket in half_tp1_just_dispatched:
                status = f"Chạm TP1 {tp1:g}: đang chốt 50%, phần còn lại gồng lãi"
            elif tr_cand is not None:
                cand, k_step = tr_cand
                new_tp = 0.0 if tp_rm else cur_tp
                mk = f"sau TP {anchor:g}" if anchor > 0 else "từ Entry"
                status = f"Trượt SL {mk} bước {k_step}: SL về {cand:.{digits}f}"
                log_m = (f"[Copy kèo {symbol}] Trượt SL lệnh copy {side} {self._sigcopy_tk(p.ticket)} {mk} bước {k_step} "
                         f"(mỗi bước {trail:g} giá) -> SL {cand:.{digits}f}")
                if is_ui_thread:
                    self._dispatch_pos_action_async(("SIGCOPY_TRAIL", p.ticket), self._modify_position_sltp, p, cand, new_tp,
                                                    log_msg=log_m)
                elif self._modify_position_sltp(p, cand, new_tp):
                    self.log(log_m)
            elif tp_rm:
                why_rm = "Đã chốt 50% (gồng tự do)" if in_free_run else (
                    "Chốt 50% tại TP1 bật" if tp_mode == "half_tp1" else "Trượt SL bật"
                )
                status = f"{why_rm}: bỏ TP {cur_tp:g} trên sàn để giữ gồng lãi"
                log_m = (f"[Copy kèo {symbol}] Bỏ TP {cur_tp:g} trên sàn của lệnh copy {side} {self._sigcopy_tk(p.ticket)} "
                         f"({why_rm})")
                if is_ui_thread:
                    self._dispatch_pos_action_async(("SIGCOPY_TPRM", p.ticket), self._modify_position_sltp, p, sl, 0.0,
                                                    log_msg=log_m)
                elif self._modify_position_sltp(p, sl, 0.0):
                    self.log(log_m)
            elif p.ticket in st["done"] or at_be:
                st["done"].add(p.ticket)
                watch.discard(p.ticket)
                status = "Bot đã dời SL về Entry, không đụng lại" if p.ticket in st["moved"] else "SL đã ở Entry trở lên"
            elif p.ticket in tp_set:
                status = f"Đang lỗ: chờ giá về Entry+{be_plus:g} để thoát (TP đã dời về đó)"
            elif p.ticket in watch:
                status = "Đã nhận lệnh dời BE: chờ giá cách Entry đủ xa để dời"
                if act:
                    if is_ui_thread:
                        self._dispatch_pos_action_async(("SIGCOPY_BEW", p.ticket), self._sigcopy_be_watch_apply,
                                                        p, be_plus, min_stop_d, digits)
                    else:
                        self._sigcopy_be_watch_apply(p, be_plus, min_stop_d, digits)
            elif be_mode == "off":
                status = "Dời SL về Entry: Tắt"
            elif not act:
                status = "Copy kèo đang TẮT - bot không sửa lệnh"
            else:
                hit = False
                if be_mode == "tp1":
                    if tp1 <= 0:
                        status = "Kèo không có TP1 - không dời SL theo TP1"
                    else:
                        hit = (p.price_current >= tp1) if is_buy else (p.price_current <= tp1)
                        status = f"Chờ giá chạm TP1 {tp1:g}"
                elif be_mode == "price":
                    # Từng lệnh riêng: giá đi có lợi >= be_price tính từ giá vào của chính lệnh đó
                    hit = move >= be_price - 1e-9
                    status = f"Chờ lãi {be_price:g} giá (đang {move:+.2f})"
                elif one_r is None:
                    status = "Không có SL - không tính được 1R"
                else:
                    hit = cur_r >= 1.0
                    status = "Chờ lãi 1R"
                if hit:
                    if (is_buy and target >= p.price_current - min_stop_d) or ((not is_buy) and target <= p.price_current + min_stop_d):
                        status = "Đủ điều kiện, chờ giá cách mức BE+ đủ xa"
                    else:
                        log_m = (f"[Copy kèo {symbol}] Dời SL lệnh copy {side} {self._sigcopy_tk(p.ticket)} về Entry+{be_plus:g} "
                                 f"({target:.{digits}f}) ({'giá chạm TP1' if be_mode == 'tp1' else (f'lãi {be_price:g} giá' if be_mode == 'price' else 'lãi 1R')})")
                        st["moved"].add(p.ticket)
                        status = f"Đang dời SL về {target:.{digits}f}"
                        tg_m = log_m.replace(f"[Copy kèo {symbol}] ", "").replace(f" về Entry+{be_plus:g} ", f" về Entry+{be_plus:g}\n- SL ", 1)
                        if is_ui_thread:
                            self._dispatch_pos_action_async(("SIGCOPY_BE", p.ticket), self._cm_modify_notify, p, target, p.tp, "copy", tg_m)
                        elif self._cm_modify_notify(p, target, p.tp, "copy", tg_m):
                            st["done"].add(p.ticket)
            if in_free_run and p.ticket not in prot_set and p.ticket not in half_tp1_just_dispatched:
                status += " | Đã chốt 50% - gồng tự do (không trượt SL, không TP)"
            elif tp_mode == "half_tp1" and tp1 > 0 and p.ticket not in prot_set and p.ticket not in half_tp1_just_dispatched:
                status += f" | Chờ TP1 {tp1:g} chốt 50% (sau đó gồng tự do)"
            if trail_eff > 0 and tr_cand is None and not tp_rm and p.ticket not in prot_set:
                status += (f" | Trượt SL mỗi {trail_eff:g} giá sau TP {anchor:g}" if anchor > 0
                           else f" | Trượt SL mỗi {trail_eff:g} giá từ Entry")
            rows.append({"ticket": p.ticket, "symbol": symbol, "time": int(getattr(p, "time", 0) or 0), "type": side,
                         "volume": float(getattr(p, "volume", 0.0) or 0.0), "price_open": p.price_open,
                         "price_current": p.price_current, "sl": sl, "tp": float(getattr(p, "tp", 0.0) or 0.0),
                         "profit": float(getattr(p, "profit", 0.0) or 0.0), "one_r": one_r, "cur_r": cur_r,
                         "status": status, "digits": digits})
        return rows

    @staticmethod
    def _sigcopy_pick_worst_half(positions: list, is_buy: bool) -> tuple:
        """Cơ cấu Chốt 50% thống nhất (15/12/2026):
        - Nhóm >= 2 lệnh: sắp từ Entry xấu nhất (BUY: giá vào cao nhất; SELL: giá vào thấp nhất),
          đóng nguyên ceil(N/2) = (N+1)//2 lệnh xấu nhất (5->3, 4->2, 3->2, 2->1), giữ phần đẹp nhất gồng tự do.
        - Nhóm 1 lệnh duy nhất: trả is_single=True để cắt 50% khối lượng."""
        if len(positions) <= 1:
            return [], list(positions), True
        ordered = sorted(
            positions,
            key=lambda p: ((-float(getattr(p, "price_open", 0.0) or 0.0)) if is_buy else float(getattr(p, "price_open", 0.0) or 0.0),
                           int(getattr(p, "ticket", 0) or 0)),
        )
        n_close = (len(ordered) + 1) // 2
        return ordered[:n_close], ordered[n_close:], False

    def _sigcopy_free_run(self) -> set:
        """Danh sách ticket copy đã chốt 50% -> gồng tự do (tắt trượt SL, bỏ TP) tới khi người dùng tự đóng (15/12/2026)."""
        st = self.__dict__.get("_sigcopy_free_run_set")
        if st is None:
            st = set()
            path = self.__dict__.get("_sigcopy_free_run_path")
            if path:
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        st = {int(x) for x in (json.load(f) or [])}
                except Exception:
                    st = set()
            self.__dict__["_sigcopy_free_run_set"] = st
        return st

    def _sigcopy_free_run_save(self):
        path = self.__dict__.get("_sigcopy_free_run_path")
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(sorted(self._sigcopy_free_run())[-200:], f)
            os.replace(tmp, path)
        except Exception as e:
            self._write_file_log(f"[COPY KÈO] Không lưu được danh sách gồng tự do: {e}", is_error=True)

    def _sigcopy_tp1_half_exec(self, p, close_vol: float, tp1: float, digits: int, is_full_close: bool = False) -> bool:
        """Chốt 50% tại TP1 cho 1 lệnh copy kèo (15/12/2026). Kiểm tra lịch sử MT5 trước để tuyệt đối không chốt đúp
        sau khi khởi động lại app; phần còn lại tự chuyển sang gồng tự do (không trượt SL, không TP)."""
        half_done = self.__dict__.setdefault("_sigcopy_tp1_half_done", set())
        half_inflight = self.__dict__.setdefault("_sigcopy_tp1_half_inflight", set())
        free_run = self._sigcopy_free_run()
        try:
            if not is_full_close and MT5_AVAILABLE and getattr(mt5, "history_deals_get", None) is not None:
                try:
                    with self._mt5_lock:
                        deals = mt5.history_deals_get(position=int(p.ticket))
                    if deals and any(int(getattr(d, "entry", 0) or 0) in (1, 3) for d in deals):
                        half_done.add(p.ticket)
                        free_run.add(p.ticket)
                        self._sigcopy_free_run_save()
                        return False
                except Exception:
                    pass
            orig_vol = float(getattr(p, "volume", 0.0) or 0.0)
            part = types.SimpleNamespace(
                ticket=p.ticket, symbol=p.symbol, type=p.type, volume=close_vol,
                magic=p.magic, profit=float(getattr(p, "profit", 0.0) or 0.0)
            )
            ok, msg = self._close_single_pos(part, reason="CPTP1H")
            if ok:
                half_done.add(p.ticket)
                side = "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL"
                est_pnl = (part.profit * close_vol / orig_vol) if orig_vol > 0 else part.profit
                rem = max(round(orig_vol - close_vol, 8), 0.0)
                if is_full_close:
                    self.log(f"[Copy kèo {p.symbol}] Chốt 50% (Entry xấu) tại TP1 {tp1:.{digits}f}: đóng {side} "
                             f"{self._sigcopy_tk(p.ticket)} ({close_vol:g} lot @ {float(p.price_open):.{digits}f}, lãi ~{est_pnl:+.2f}$)")
                else:
                    free_run.add(p.ticket)
                    self._sigcopy_free_run_save()
                    txt = (f"Chốt 50% tại TP1 {tp1:.{digits}f}: lệnh copy {side} {self._sigcopy_tk(p.ticket)}\n"
                           f"- Đã đóng {close_vol:g} lot (lãi ~{est_pnl:+.2f}$), giữ lại {rem:g} lot gồng tự do (tắt trượt SL, không TP)")
                    self._cm_notify("copy", txt)
                return True
            self.log(f"[Copy kèo {p.symbol}] Không chốt 50% tại TP1 được cho {self._sigcopy_tk(p.ticket)}: {msg}")
            return False
        finally:
            half_inflight.discard(p.ticket)

    # ===== Hẹn chốt 50% theo mức giá qua Telegram: '<ID> chot 50 <giá>' (15/12/2026) — áp dụng cho MỌI lệnh (tay, copy, bot) =====
    def _p50_lock_obj(self):
        lk = self.__dict__.get("_p50_lock")
        if lk is None:
            lk = self.__dict__["_p50_lock"] = threading.Lock()
        return lk

    def _p50_targets(self) -> dict:
        """Từ điển {ticket_int: {ticket, symbol, side, target, dir, digits}} đang hẹn chốt 50% theo giá."""
        tmap = self.__dict__.get("_p50_map")
        if tmap is None:
            tmap = {}
            path = self.__dict__.get("_p50_path")
            if path:
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        raw = json.load(f) or {}
                    for k, v in (raw.items() if isinstance(raw, dict) else []):
                        if isinstance(v, dict) and v.get("target") is not None:
                            tk_i = int(v.get("ticket", k))
                            tmap[tk_i] = {
                                "ticket": tk_i,
                                "symbol": str(v.get("symbol", "")),
                                "side": str(v.get("side", "")),
                                "target": float(v["target"]),
                                "dir": ">=" if str(v.get("dir", ">=")) == ">=" else "<=",
                                "digits": int(v.get("digits", 2) or 2),
                            }
                except Exception:
                    tmap = {}
            self.__dict__["_p50_map"] = tmap
        return tmap

    def _p50_save(self):
        path = self.__dict__.get("_p50_path")
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            data = {str(k): v for k, v in self._p50_targets().items()}
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            self._write_file_log(f"[CHỐT 50% GIÁ] Không lưu được danh sách hẹn chốt 50%: {e}", is_error=True)

    def _p50_command(self, norm_txt: str) -> str:
        """Xử lý lệnh Telegram '<ID> chot 50 <mức giá>', '<ID> huy chot 50', '<ID> chot 50 0', 'chot 50'.
        Áp dụng chung cho MỌI lệnh đang mở trên MT5 (không phân biệt lệnh tay, copy kèo hay bot)."""
        s = norm_txt.strip()
        usage = ("Cú pháp: <ID> chot 50 <mức giá> (vd: 2459523604 chot 50 3720)\n"
                 "- Hủy hẹn: <ID> huy chot 50 (hoặc <ID> chot 50 0)\n"
                 "- Xem danh sách đang hẹn: chot 50")
        if re.match(r"^/?(?:chot|chốt)\s*50%?$", s):
            with self._p50_lock_obj():
                items = list(self._p50_targets().values())
            if not items:
                return f"Chưa có lệnh nào đang hẹn chốt 50% theo giá.\n{usage}"
            lines = ["Danh sách hẹn chốt 50% theo giá:"]
            for it in sorted(items, key=lambda x: x["ticket"]):
                dg = it.get("digits", 2)
                arr = "≥" if it["dir"] == ">=" else "≤"
                lines.append(f"- #{it['ticket']} ({it['side']} {it['symbol']}): giá {arr} {it['target']:.{dg}f}")
            lines.append(usage)
            return "\n".join(lines)

        m_can = re.match(r"^[#/]?(\d{5,})\s+(?:huy|hủy)\s+(?:chot|chốt)\s*50%?\s*$", s)
        if m_can:
            tk_i = int(m_can.group(1))
            with self._p50_lock_obj():
                tmap = self._p50_targets()
                if tk_i not in tmap:
                    return f"Lệnh #{tk_i} không có hẹn chốt 50% nào."
                tmap.pop(tk_i, None)
                self._p50_save()
            self.log(f"[Chốt 50% giá] Đã hủy hẹn chốt 50% cho lệnh #{tk_i}")
            return f"Đã HỦY hẹn chốt 50% theo giá cho lệnh #{tk_i}."

        m = re.match(r"^[#/]?(\d{5,})\s+(?:chot|chốt)\s*50%?\s+([\d.,]+|huy|hủy|xoa|xóa)\s*$", s)
        if not m:
            return usage
        tk_i = int(m.group(1))
        arg = m.group(2).strip()
        if arg in ("huy", "hủy", "xoa", "xóa"):
            return self._p50_command(f"{tk_i} huy chot 50")
        try:
            target = float(arg.replace(",", "."))
        except ValueError:
            return f"Mức giá '{arg}' không hợp lệ.\n{usage}"
        if target <= 0:
            return self._p50_command(f"{tk_i} huy chot 50")

        if not MT5_AVAILABLE:
            return "Chưa kết nối MT5."
        pos_list = self._positions_get_checked()
        if pos_list is None:
            return "Không đọc được danh sách lệnh từ MT5."
        pos = next((p for p in pos_list if int(getattr(p, "ticket", 0) or 0) == tk_i), None)
        if pos is None:
            return f"Không tìm thấy lệnh #{tk_i} đang mở trên MT5 (hãy kiểm tra lại số ID lệnh)."
        sym = str(getattr(pos, "symbol", "") or "")
        with self._mt5_lock:
            info = mt5.symbol_info(sym) if sym else None
            tick = mt5.symbol_info_tick(sym) if sym else None
        digits = int(getattr(info, "digits", 2) or 2) if info else 2
        step = float(getattr(info, "volume_step", 0.01) or 0.01) if info else 0.01
        vmin = float(getattr(info, "volume_min", step) or step) if info else step
        point = float(getattr(info, "point", 0.01) or 0.01) if info else 0.01
        vol = float(getattr(pos, "volume", 0.0) or 0.0)
        half = round(math.floor(vol / 2.0 / step + 1e-9) * step, 8)
        if half < vmin - 1e-9:
            return f"Lệnh #{tk_i} ({sym}) chỉ có {vol:g} lot, quá nhỏ không chốt 50% được (tối thiểu {vmin:g} lot)."
        is_buy = (pos.type == mt5.POSITION_TYPE_BUY)
        side = "BUY" if is_buy else "SELL"
        cur_px = (float(tick.bid) if is_buy else float(tick.ask)) if tick else float(getattr(pos, "price_current", 0.0) or 0.0)
        if cur_px > 0 and abs(target - cur_px) <= max(point, 1e-9):
            # Giá hiện tại đã chạm đúng mức đặt -> chốt 50% ngay lập tức
            item = {"ticket": tk_i, "symbol": sym, "side": side, "target": target, "dir": ">=", "digits": digits}
            ok, res_txt = self._p50_exec(pos, item, notify_tg=False)
            return res_txt if ok else f"Không chốt 50% ngay được cho #{tk_i}: {res_txt}"
        direction = ">=" if target > cur_px else "<="
        item = {"ticket": tk_i, "symbol": sym, "side": side, "target": round(target, digits), "dir": direction, "digits": digits}
        with self._p50_lock_obj():
            self._p50_targets()[tk_i] = item
            self._p50_save()
        arr = "≥" if direction == ">=" else "≤"
        kind_lbl = "lệnh tay" if getattr(pos, "magic", 0) == 0 else ("copy kèo" if getattr(pos, "magic", 0) == self.SIGCOPY_MAGIC else "bot")
        self.log(f"[Chốt 50% giá] Đã hẹn chốt 50% ({half:g}/{vol:g} lot) cho #{tk_i} ({side} {sym}, {kind_lbl}) khi giá {arr} {target:.{digits}f}")
        return (f"Đã hẹn CHỐT 50% cho #{tk_i} ({side} {sym} · {kind_lbl})\n"
                f"- Mức kích hoạt: giá {arr} {target:.{digits}f} (hiện tại {cur_px:.{digits}f})\n"
                f"- Khối lượng sẽ chốt: {half:g} / {vol:g} lot (giữ {max(round(vol - half, 8), 0.0):g} lot gồng tiếp)\n"
                f"- Hủy hẹn: {tk_i} huy chot 50")

    def _p50_exec(self, p, item: dict, notify_tg: bool = True) -> tuple:
        """Thực thi chốt 50% cho 1 lệnh theo mức giá đã hẹn (<ID> chot 50 <giá>)."""
        inflight = self.__dict__.setdefault("_p50_inflight", set())
        tk_i = int(item["ticket"])
        try:
            sym = str(getattr(p, "symbol", "") or item.get("symbol", ""))
            with self._mt5_lock:
                info = mt5.symbol_info(sym) if sym else None
            digits = int(getattr(info, "digits", item.get("digits", 2)) or 2) if info else int(item.get("digits", 2))
            step = float(getattr(info, "volume_step", 0.01) or 0.01) if info else 0.01
            vmin = float(getattr(info, "volume_min", step) or step) if info else step
            orig_vol = float(getattr(p, "volume", 0.0) or 0.0)
            half = round(math.floor(orig_vol / 2.0 / step + 1e-9) * step, 8)
            if half < vmin - 1e-9:
                with self._p50_lock_obj():
                    self._p50_targets().pop(tk_i, None)
                    self._p50_save()
                msg = f"Lệnh #{tk_i} ({sym}) còn {orig_vol:g} lot quá nhỏ, không chốt 50% được -> đã hủy hẹn."
                self.log(f"[Chốt 50% giá] {msg}")
                return False, msg
            part = types.SimpleNamespace(
                ticket=p.ticket, symbol=sym, type=p.type, volume=half,
                magic=p.magic, profit=float(getattr(p, "profit", 0.0) or 0.0)
            )
            ok, err_m = self._close_single_pos(part, reason="P50PX")
            if not ok:
                self.log(f"[Chốt 50% giá] Không chốt 50% được cho #{tk_i}: {err_m}")
                return False, str(err_m)
            with self._p50_lock_obj():
                self._p50_targets().pop(tk_i, None)
                self._p50_save()
            # Nếu là lệnh copy kèo: chuyển phần còn lại sang gồng tự do (tắt trượt SL, xóa TP)
            if getattr(p, "magic", None) == self.SIGCOPY_MAGIC:
                fr = self._sigcopy_free_run()
                if tk_i not in fr:
                    fr.add(tk_i)
                    self._sigcopy_free_run_save()
                if float(getattr(p, "tp", 0.0) or 0.0) > 0:
                    try:
                        self._modify_position_sltp(p, float(getattr(p, "sl", 0.0) or 0.0), 0.0)
                    except Exception:
                        pass
            side = "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL"
            est_pnl = (part.profit * half / orig_vol) if orig_vol > 0 else part.profit
            rem = max(round(orig_vol - half, 8), 0.0)
            tk_lbl = self._sigcopy_tk(tk_i) if getattr(p, "magic", None) == self.SIGCOPY_MAGIC else f"#{tk_i}"
            msg = (f"Chốt 50% tại {item['target']:.{digits}f}: {side} {tk_lbl} ({sym}) "
                   f"đóng {half:g} lot ({est_pnl:+.2f}$), còn {rem:g} lot gồng tiếp")
            self.log("[Chốt 50% giá] " + msg)
            if notify_tg:
                if getattr(p, "magic", None) == self.SIGCOPY_MAGIC:
                    self._cm_notify("copy", msg)
                else:
                    q = getattr(self, "_telegram_queue", None)
                    if q is not None and self.__dict__.get("_cm_tg_on", True):
                        q.put((msg, None))
            return True, msg
        finally:
            inflight.discard(tk_i)

    def _p50_tick(self):
        """Mỗi giây từ _realtime_tick_loop: kiểm tra các lệnh đã hẹn '<ID> chot 50 <giá>' (chạy cho mọi lệnh tay & kèo)."""
        try:
            with self._p50_lock_obj():
                tmap = self._p50_targets()
                if not tmap:
                    return
                items = list(tmap.values())
            if not MT5_AVAILABLE:
                return
            pos_list = self._positions_get_checked()
            if pos_list is None:
                return
            by_tk = {int(getattr(p, "ticket", 0) or 0): p for p in pos_list}
            inflight = self.__dict__.setdefault("_p50_inflight", set())
            is_ui_thread = (threading.current_thread() is threading.main_thread())
            # Dọn các lệnh đã đóng hẳn
            stale = [it["ticket"] for it in items if it["ticket"] not in by_tk]
            if stale:
                with self._p50_lock_obj():
                    tmap2 = self._p50_targets()
                    for t_rm in stale:
                        tmap2.pop(t_rm, None)
                    self._p50_save()
            for it in items:
                tk_i = it["ticket"]
                p = by_tk.get(tk_i)
                if p is None or tk_i in inflight:
                    continue
                px = float(getattr(p, "price_current", 0.0) or 0.0)
                if px <= 0:
                    continue
                hit = (px >= it["target"] - 1e-9) if it["dir"] == ">=" else (px <= it["target"] + 1e-9)
                if not hit:
                    continue
                inflight.add(tk_i)
                if is_ui_thread:
                    self._dispatch_pos_action_async(("P50PX", tk_i), self._p50_exec, p, dict(it), True)
                else:
                    self._p50_exec(p, dict(it), True)
        except Exception as e:
            now_m = time.monotonic()
            if now_m - self.__dict__.get("_p50_err_ts", -1e9) >= 60.0:
                self.__dict__["_p50_err_ts"] = now_m
                self._write_file_log(f"[CHỐT 50% GIÁ] Lỗi theo dõi: {e}", is_error=True)

    def _sigcopy_tick(self):
        """Mỗi giây từ _realtime_tick_loop (luồng giao diện): cập nhật bản sao cài đặt cho luồng nghe Telegram,
        dời SL về Entry cho lệnh copy, vẽ tab. Tắt và không mở xem tab -> không đọc MT5."""
        try:
            if not hasattr(self, "sigcopy_vars"):
                return
            cfg = self._sigcopy_cfg()
            self._sigcopy_snap = cfg
            visible = self._sigcopy_tab_visible()
            if not cfg["enabled"] and not visible:
                return
            rows = self._sigcopy_be_step(cfg, act=cfg["enabled"]) if cfg["symbol"] else []
            pend = self._sigcopy_pending_step(cfg, act=cfg["enabled"]) if cfg["symbol"] else []
            if rows is not None and pend is not None:
                rows = rows + pend
            elif pend is None:
                rows = None
            if visible:
                try:
                    tg_on = bool(self.telegram_enabled_var.get())
                except Exception:
                    tg_on = False
                head = (f"Copy kèo {'BẬT' if cfg['enabled'] else 'TẮT'} | Mã {cfg['symbol'] or '---'} | "
                        f"Nhóm bắn kèo {cfg['group_id'] or 'không (nhận kèo gửi riêng cho bot)'} | {cfg['n']} lệnh x {cfg['lot']:g} lot")
                if cfg["enabled"] and not tg_on:
                    head += " | Telegram (Mục 2) đang TẮT: bot không nghe được tin"
                head += (" | Không đọc được lệnh từ MT5" if rows is None else
                         f" | {len(rows) - len(pend or [])} lệnh copy đang mở, {len(pend or [])} lệnh chờ")
                if cfg["errs"]:
                    head += " | " + cfg["errs"]
                fg = "#f59e0b" if (cfg["errs"] or (cfg["enabled"] and not tg_on)) else \
                    (GREEN_UP if cfg["enabled"] else "#94a3b8")
                self._sigcopy_tab_render(rows, head, fg)
        except Exception as e:
            now_m = time.monotonic()
            if now_m - self.__dict__.get("_sigcopy_err_ts", -1e9) >= 60.0:
                self.__dict__["_sigcopy_err_ts"] = now_m
                self._write_file_log(f"[COPY KÈO] Lỗi: {e}", is_error=True)

    def _sigcopy_on_change(self, *_a):
        if self._loading_settings:
            return
        self.save_user_settings()
        cfg = self._sigcopy_cfg()
        self._sigcopy_snap = cfg
        last = self.__dict__.get("_sigcopy_last_on")
        if last is not None and last != cfg["enabled"]:
            self.log(f"[Copy kèo] {'ĐÃ BẬT' if cfg['enabled'] else 'ĐÃ TẮT'} copy kèo"
                     + (f" (nhóm {cfg['group_id'] or 'CHƯA ĐIỀN'}, {cfg['n']} lệnh x {cfg['lot']:g} lot, lệch tối đa {cfg['max_dev']:g})"
                        if cfg["enabled"] else ""))
        self.__dict__["_sigcopy_last_on"] = cfg["enabled"]
        self._sigcopy_tick()

    def _build_sigcopy_tab_ui(self, tab: tk.Frame):
        """Tab COPY KÈO: 2 dòng cài đặt, dòng trạng thái, bảng lệnh copy đang mở, danh sách kèo gần đây."""
        self.__dict__["_sigcopy_last_on"] = bool(self.sigcopy_vars["enabled"].get())
        # Ô cài đặt ở Menu trái Mục 4; dòng gợi ý + đoạn mô tả dài đã bỏ (người dùng yêu cầu 01/12/2026), giải thích xem nút (?) ở menu
        self.sigcopy_status_lbl = tk.Label(tab, text="", bg=PANEL_BG, fg="#94a3b8", font=("Segoe UI", 8, "bold"), anchor="w", padx=8)
        self.sigcopy_status_lbl.pack(fill=tk.X, pady=(2, 0))
        body = tk.Frame(tab, bg=PANEL_BG)
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 6))
        ev_box = tk.Listbox(body, height=4, bg="#10141d", fg=TEXT_MAIN, font=("Consolas", 8), relief=tk.FLAT,
                            activestyle="none", highlightthickness=0)
        ev_box.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 0))
        self.sigcopy_ev_box = ev_box
        cols = ("ticket", "time", "type", "volume", "open_price", "current_price", "sl", "tp", "profit", "status")
        heads = {"ticket": "Ticket", "time": "Giờ vào", "type": "Loại", "volume": "Lot", "open_price": "Giá vào",
                 "current_price": "Giá hiện tại", "sl": "SL", "tp": "TP", "profit": "Lãi / Lỗ (USD)", "status": "Trạng thái"}
        widths = {"ticket": 85, "time": 75, "type": 45, "volume": 45, "open_price": 80, "current_price": 85, "sl": 75,
                  "tp": 75, "profit": 90}
        tree = ttk.Treeview(body, columns=cols, show="headings", height=4)
        sb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for c in cols:
            tree.heading(c, text=heads[c])
            if c == "status":
                tree.column(c, width=300, minwidth=220, anchor=tk.W)
            else:
                tree.column(c, width=widths[c], anchor=tk.CENTER)
        tree.tag_configure("profit_pos", foreground=GREEN_UP)
        tree.tag_configure("profit_neg", foreground=RED_DOWN)
        self.sigcopy_tree = tree
        self._sigcopy_tab_render([], "Đang chờ kết nối MT5...", "#94a3b8")

    def _sigcopy_tab_render(self, rows, head: str, fg: str):
        """Vẽ tab COPY KÈO (luồng giao diện). rows=None: giữ bảng cũ (đọc MT5 lỗi)."""
        tree = getattr(self, "sigcopy_tree", None)
        if tree is None or not tree.winfo_exists():
            return
        try:
            self.sigcopy_status_lbl.config(text=head, fg=fg)
            ver = int(self.__dict__.get("_sigcopy_ev_ver", 0))
            if ver != self.__dict__.get("_sigcopy_ev_drawn"):
                self.__dict__["_sigcopy_ev_drawn"] = ver
                box = self.sigcopy_ev_box
                box.delete(0, tk.END)
                for line in reversed(list(self.__dict__.get("_sigcopy_events", []))):
                    box.insert(tk.END, line)
        except Exception:
            pass
        if rows is None:
            return
        seen = set()
        for r in rows:
            iid = str(r["ticket"])
            seen.add(iid)
            dg = r.get("digits", 2)
            t_txt = datetime.fromtimestamp(r["time"]).strftime("%H:%M:%S") if r["time"] > 0 else "---"
            vals = (iid, t_txt, r["type"], f"{r['volume']:.2f}", f"{r['price_open']:.{dg}f}", f"{r['price_current']:.{dg}f}",
                    f"{r['sl']:.{dg}f}" if r["sl"] > 0 else "---", f"{r['tp']:.{dg}f}" if r["tp"] > 0 else "---",
                    f"{r['profit']:+.2f} $", r["status"])
            tag = ("profit_pos" if r["profit"] >= 0 else "profit_neg",)
            if tree.exists(iid):
                tree.item(iid, values=vals, tags=tag)
            else:
                tree.insert("", tk.END, iid=iid, values=vals, tags=tag)
        for iid in tree.get_children():
            if iid not in seen:
                tree.delete(iid)

    def _dispatch_pos_action_async(self, action_key: tuple, fn, *args, log_msg: str = None, log_prefix: str = None):
        """Thực thi đóng/sửa SL-TP bất đồng bộ trên luồng nền có cờ chống trùng lặp để không bao giờ gây đơ UI chính."""
        if action_key in self._pos_action_in_flight:
            return
        self._pos_action_in_flight.add(action_key)

        def _worker():
            try:
                res = fn(*args)
                if isinstance(res, tuple):
                    ok, msg = res[0], res[1]
                    if ok:
                        if log_prefix:
                            self.log(f"{log_prefix}{msg}")
                        elif log_msg:
                            self.log(log_msg)
                elif res and log_msg:
                    self.log(log_msg)
            except Exception:
                pass
            finally:
                self._pos_action_in_flight.discard(action_key)

        threading.Thread(target=_worker, daemon=True).start()

    # Ngưỡng tuổi tối đa của tick (giây) khi dùng giá để tính SL mới (tighten_sl)
    TICK_MAX_AGE_SEC = 10.0

    def _modify_position_sltp(self, pos, new_sl: float, new_tp: float, allow_widen_sl: bool = False,
                              fail_backoff: float = 15.0) -> bool:
        # fail_backoff (16/12/2026): số giây nghỉ sau khi sàn từ chối sửa SL/TP
        with self._mt5_lock:
            sym_info = mt5.symbol_info(pos.symbol)
            digits = sym_info.digits if sym_info else 2
            r_sl = round(new_sl, digits) if new_sl > 0 else 0.0
            r_tp = round(new_tp, digits) if new_tp > 0 else 0.0
            cur_sl = round(float(getattr(pos, "sl", 0.0) or 0.0), digits)
            cur_tp = round(float(getattr(pos, "tp", 0.0) or 0.0), digits)
            if r_sl == cur_sl and r_tp == cur_tp:
                self._modify_fail_until.pop(pos.ticket, None)
                return True
            # Backoff: ticket vừa sửa SL/TP thất bại -> bỏ qua, không gửi MT5 trong fail_backoff giây (mặc định 15)
            if time.monotonic() < self._modify_fail_until.get(pos.ticket, 0.0):
                return False
            # A37: đọc lại vị thế mới nhất theo ticket; snapshot `pos` có thể cũ (SL đã dời BE/trailing)
            fresh_list = self._positions_get_checked(ticket=pos.ticket)
            if not fresh_list:
                self.log(f"⚠️ [MODIFY_SLTP] #{pos.ticket}: không đọc lại được vị thế (đã đóng hoặc lỗi MT5) -> bỏ qua sửa SL/TP.")
                return False
            fresh = fresh_list[0]
            f_sl = round(float(getattr(fresh, "sl", 0.0) or 0.0), digits)
            f_tp = round(float(getattr(fresh, "tp", 0.0) or 0.0), digits)
            # Chỉ đổi trường mà lời gọi muốn đổi (khác snapshot); trường còn lại lấy từ vị thế vừa đọc
            r_sl = r_sl if r_sl != cur_sl else f_sl
            r_tp = r_tp if r_tp != cur_tp else f_tp
            # Chốt chặn: không nới SL ra xa hơn SL hiện tại (trừ khi allow_widen_sl)
            widen_blocked = False
            if (not allow_widen_sl) and f_sl > 0 and r_sl != f_sl:
                is_buy_f = (fresh.type == mt5.POSITION_TYPE_BUY)
                if r_sl <= 0 or (r_sl < f_sl if is_buy_f else r_sl > f_sl):
                    now_g = time.monotonic()
                    gkey = f"guard{pos.ticket}"
                    if now_g - self._modify_fail_log_ts.get(gkey, -1e9) >= 15.0:
                        self._modify_fail_log_ts[gkey] = now_g
                        self.log(f"🛡️ [MODIFY_SLTP] #{pos.ticket}: SL mới {r_sl} sẽ nới xa SL hiện tại {f_sl} -> bỏ qua (giữ SL hiện tại).")
                    r_sl = f_sl
                    widen_blocked = True
            if r_sl == f_sl and r_tp == f_tp:
                # Không còn gì để đổi so với vị thế hiện tại: không gửi lệnh
                return not widen_blocked
            req = {
                "action": mt5.TRADE_ACTION_SLTP,
                "position": pos.ticket,
                "symbol": pos.symbol,
                "sl": r_sl,
                "tp": r_tp
            }
            ok, res_m, _ = self._send_mt5_order_with_retry(req, pos.symbol, context_tag=f"MODIFY_SLTP_#{pos.ticket}", max_retries=2)
            if ok:
                self._modify_fail_until.pop(pos.ticket, None)
                self._modify_fail_log_ts.pop(pos.ticket, None)
            else:
                now_m = time.monotonic()
                back = max(float(fail_backoff), 0.0)
                self._modify_fail_until[pos.ticket] = now_m + back
                if back > 0 and now_m - self._modify_fail_log_ts.get(pos.ticket, -1e9) >= 15.0:
                    self._modify_fail_log_ts[pos.ticket] = now_m
                    self.log(f"⚠️ [MODIFY_SLTP] Sửa SL/TP #{pos.ticket} thất bại -> tạm nghỉ {back:g} giây rồi mới thử lại.")
            return ok

    def _close_single_pos(self, pos, reason: str = None) -> tuple:
        """Đóng 1 lệnh. reason: mã lý do ngắn (TIME, BE, GOV, REV...) ghi vào comment MT5 dạng KR_<mã> để tra lại."""
        with self._mt5_lock:
            tick = mt5.symbol_info_tick(pos.symbol)
            sym_info = mt5.symbol_info(pos.symbol)
            if tick is None or sym_info is None:
                self.log_error(f"CLOSE_POS_#{pos.ticket}", extra_info=f"Không lấy được tick/symbol_info cho {pos.symbol}", show_in_ui=False)
                return False, f"Không lấy được giá đóng cho #{pos.ticket}"
            digits = sym_info.digits
            is_buy = (pos.type == mt5.POSITION_TYPE_BUY)
            close_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY
            price = tick.bid if is_buy else tick.ask

            spread = max(float(tick.ask - tick.bid), 0.0)
            point = getattr(sym_info, "point", 0.01) or 0.01
            dev_val = max(25, int(math.ceil(spread * 2.0 / point)))

            req = {
                "action": mt5.TRADE_ACTION_DEAL,
                "position": pos.ticket,
                "symbol": pos.symbol,
                "volume": pos.volume,
                "type": close_type,
                "price": round(price, digits),
                "deviation": dev_val,
                "magic": pos.magic,
                "comment": (f"KR_{reason}"[:31] if reason else "AI_Close"),
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }
            ok, _, err_detail = self._send_mt5_order_with_retry(req, pos.symbol, context_tag=f"CLOSE_POS_#{pos.ticket}", max_retries=3)
            if not ok:
                return False, f"Không đóng được #{pos.ticket} ({err_detail})"
            return True, f"Đã đóng lệnh #{pos.ticket} ({pos.symbol}) | Lãi/Lỗ: {pos.profit:+.2f}$"

    def _algo_trading_on(self, acc):
        """Algo thật = quyền EA của tài khoản (acc.trade_expert) VÀ nút Algo Trading của terminal MT5 (terminal_info().trade_allowed)."""
        try:
            with self._mt5_lock:
                ti = mt5.terminal_info()
            term_ok = bool(ti.trade_allowed) if ti is not None else True
            return bool(acc.trade_expert) and term_ok
        except Exception:
            return bool(getattr(acc, "trade_expert", False))

    def _mt5_initialize(self) -> bool:
        """mt5.initialize theo 'Đường dẫn MT5' trong cài đặt (mặc định DEFAULT_MT5_PATH); nếu file không tồn tại thì
        dùng MT5 đã gắn được lần trước (tự tìm), cuối cùng là initialize() mặc định. Gọi bên trong _mt5_lock."""
        try:
            cfg_path = str(self._get_profile_cfg(getattr(self, "active_profile_key", "XAUUSD")).get("mt5_path", DEFAULT_MT5_PATH) or "").strip().strip('"')
        except Exception:
            cfg_path = DEFAULT_MT5_PATH
        for pth in (cfg_path, getattr(self, "_mt5_found_path", "")):
            if pth and os.path.isfile(pth):
                if mt5.initialize(path=pth):
                    return True
        return bool(mt5.initialize())

    def _schedule_mt5_reconnect(self):
        """Tự thử kết nối MT5 lại khi lỗi (MT5 đang khởi động/đăng nhập): 5s/lần trong 2 phút đầu, sau đó 30s/lần."""
        try:
            if getattr(self, "_app_closing", False) or getattr(self, "_mt5_retry_pending", False):
                return
            self._mt5_retry_count = getattr(self, "_mt5_retry_count", 0) + 1
            delay_ms = 5000 if self._mt5_retry_count <= 24 else 30000
            self._mt5_retry_pending = True

            def _retry():
                self._mt5_retry_pending = False
                if not getattr(self, "_app_closing", False):
                    self.check_mt5_connection()

            self.root.after(delay_ms, _retry)
        except Exception:
            self._mt5_retry_pending = False

    def check_mt5_connection(self):
        if not MT5_AVAILABLE:
            self.mt5_status_lbl.config(text="Chưa cài MetaTrader5", fg=RED_DOWN)
            return False
        with self._mt5_lock:
            _init_ok = self._mt5_initialize()
            if not _init_ok:
                err_c = mt5.last_error()
                # Máy có thể có nhiều bộ cài MT5: thử gắn thẳng vào từng terminal64.exe ĐANG CHẠY,
                # dùng MT5 nào đang đăng nhập được tài khoản (tài khoản người dùng đang bật trên MT5, DEMO hay THẬT đều được)
                _diag = []
                for _pth in _running_mt5_terminal_paths():
                    try:
                        mt5.shutdown()
                        if mt5.initialize(path=_pth) and mt5.account_info() is not None:
                            _diag.append(f"{_pth}: OK")
                            _init_ok = True
                            self._mt5_found_path = _pth
                            break
                        _diag.append(f"{_pth}: {mt5.last_error()}")
                    except Exception as _e:
                        _diag.append(f"{_pth}: {_e}")
                if getattr(self, "_mt5_retry_count", 0) % 20 == 0:
                    try:
                        self.log(f"🔎 [MT5] Kết nối mặc định lỗi {err_c}. MT5 đang chạy trên máy: {'; '.join(_diag) if _diag else 'không thấy terminal64.exe nào'}")
                    except Exception:
                        pass
            if not _init_ok:
                try:
                    _auth_fail = int(err_c[0]) == -6
                except Exception:
                    _auth_fail = False
                _mt5_msg = (f"MT5 đã mở nhưng CHƯA ĐĂNG NHẬP được tài khoản ({err_c})" if _auth_fail
                            else f"Chưa mở MT5 Exness ({err_c})")
                self.mt5_status_lbl.config(text=_mt5_msg, fg=RED_DOWN)
                if getattr(self, "_mt5_retry_count", 0) % 20 == 0:  # giới hạn tần suất ghi log lỗi khi tự thử lại
                    self.log_error("MT5_INIT", extra_info=_mt5_msg, show_in_ui=False)
                self._schedule_mt5_reconnect()
                return False
            acc = mt5.account_info()
            try:
                _term_path = str(getattr(mt5.terminal_info(), "path", "") or "")
            except Exception:
                _term_path = ""
        if acc is None:
            self.mt5_status_lbl.config(text="Chưa đăng nhập TK Exness", fg=RED_DOWN)
            self._schedule_mt5_reconnect()
            return False
        if getattr(self, "_mt5_retry_count", 0) > 0:
            self.log(f"🔌 [MT5] Tự kết nối lại thành công sau {self._mt5_retry_count} lần thử.")
        self._mt5_retry_count = 0
        algo_on = self._algo_trading_on(acc)
        algo_str = "Algo:BẬT" if algo_on else "Algo:TẮT (bật nút Algo Trading trên MT5!)"
        self.mt5_status_lbl.config(
            text=f"TK: {acc.login} ({'THẬT' if getattr(acc, 'trade_mode', 0) == 2 else 'DEMO'}) | Dư: {acc.balance:.2f}$ | Eq: {acc.equity:.2f}$ | {algo_str}",
            fg=GREEN_UP if algo_on else RED_DOWN
        )
        self.__dict__["_mt5_connected_hint"] = True
        self.__dict__.get("_hint_upl_cache", {}).clear()
        self._refresh_all_price_hints()
        self.log(f"Kết nối MT5 thành công: TK {acc.login} ({acc.server}) | Số dư {acc.balance:.2f} {acc.currency} | MT5: {_term_path}")
        return True

    def fetch_mt5_candles(self, symbol: str, timeframe_str: str, count: int, include_forming: bool = False):
        tf_map = {
            "M1": mt5.TIMEFRAME_M1,
            "M5": mt5.TIMEFRAME_M5,
            "M15": mt5.TIMEFRAME_M15,
            "H1": mt5.TIMEFRAME_H1
        }
        tf = tf_map.get(timeframe_str, mt5.TIMEFRAME_M5)
        start_pos = 0 if include_forming else 1

        rates = None
        for attempt in range(3):
            with self._mt5_lock:
                if not self._mt5_initialize():
                    raise RuntimeError("Không kết nối được phần mềm MT5 Exness.")
                if not mt5.symbol_select(symbol, True):
                    raise RuntimeError(f"Không tìm thấy mã '{symbol}' trên MT5.")
                rates = mt5.copy_rates_from_pos(symbol, tf, start_pos, count)
            if rates is not None and len(rates) > 0:
                break
            if attempt < 2:
                time.sleep(0.04)

        if rates is None or len(rates) == 0:
            raise RuntimeError(f"Không lấy được nến {symbol} ({timeframe_str}) từ MT5.")

        df = pd.DataFrame(rates)
        df["timestamps"] = pd.to_datetime(df["time"], unit="s")
        df["volume"] = df["tick_volume"].astype(float)
        df = df[["timestamps", "open", "high", "low", "close", "volume"]].dropna()
        return df.sort_values("timestamps").reset_index(drop=True)

    def _refresh_realtime_chart(self, symbol: str = None, tf_str: str = None, force_full_redraw: bool = False):
        active_pk = self.active_profile_key
        cfg_cur = self._get_profile_cfg(active_pk)
        symbol = symbol or str(cfg_cur.get("symbol", active_pk)).strip()
        tf_str = tf_str or str(cfg_cur.get("tf", "M5")).strip() or "M5"
        view_tf = getattr(self, "chart_view_tf_by_profile", {}).get(active_pk, tf_str)
        active_tf = view_tf

        # Fast-path: Nếu vẫn đang cùng 1 cây nến hiện tại và không có thay đổi lệnh/SL/TP/lệnh chọn -> chỉ cập nhật tại chỗ cây nến cuối (< 2ms, siêu mượt 60 FPS)
        if (
            not force_full_redraw
            and self._chart_hist_df is not None
            and len(self._chart_hist_df) > 0
            and self._forming_wick_line is not None
            and self._forming_body_rect is not None
        ):
            try:
                df_tail = self.fetch_mt5_candles(symbol, active_tf, 2, include_forming=True)
                last_row = df_tail.iloc[-1]
                last_ts = last_row["timestamps"]
                cur_key = (symbol, active_tf, last_ts)
                sel_sig = tuple(sorted(self._get_selected_tickets_for_profile(active_pk)))
                # Lệnh TAY/SIGNAL/lệnh chờ/lịch sử đổi -> vẽ lại cả biểu đồ (01/12/2026)
                ex_now = self._chart_extra_orders(symbol)
                ex_sig = self._chart_extra_sig(ex_now)
                if cur_key == self._last_drawn_chart_key and (sel_sig, ex_sig) == self._last_drawn_pos_sig:
                    # Cập nhật số lãi/lỗ trên nhãn lệnh TAY/SIGNAL
                    try:
                        lbls = getattr(self, "_chart_extra_entry_lbls", {}) or {}
                        for p_x in ex_now.get("pos", []):
                            it = lbls.get(p_x.ticket)
                            if it is not None:
                                it[0].set_text(self._chart_extra_entry_text(it[1], p_x, it[2]))
                    except Exception:
                        pass
                    idx_last = len(self._chart_hist_df) - 1
                    o = float(last_row["open"])
                    h = float(last_row["high"])
                    l = float(last_row["low"])
                    c = float(last_row["close"])
                    v = float(last_row["volume"])
                    self._chart_hist_df.loc[idx_last, ["open", "high", "low", "close", "volume"]] = [o, h, l, c, v]

                    col = CYAN_LIVE if c >= o else "#ff4081"
                    self._forming_wick_line.set_ydata([l, h])
                    self._forming_wick_line.set_color(col)
                    bottom = min(o, c)
                    height = max(abs(c - o), 0.05)
                    self._forming_body_rect.set_y(bottom)
                    self._forming_body_rect.set_height(height)
                    self._forming_body_rect.set_facecolor(col)
                    self._forming_body_rect.set_edgecolor(col)

                    last_candle_ts = last_row["timestamps"]
                    cd_str = self._get_candle_countdown_str(last_candle_ts, active_tf, symbol=symbol)

                    if self._live_price_hline is not None:
                        self._live_price_hline.set_ydata([c, c])
                    if self._live_price_annot is not None:
                        self._live_price_annot.xy = (1.0, c)
                        self._live_price_annot.set_text(f" {c:.2f} ")
                    if self._candle_countdown_annot is not None:
                        self._candle_countdown_annot.xy = (1.0, c)
                        self._candle_countdown_annot.set_text(f" {cd_str} ")

                    # ── TỰ ĐỘNG KÉO TRỤC GIÁ Y THEO NẾN VÀ GIÁ LIVE KHI ĐÂM XUYÊN BIÊN ──
                    cur_y0, cur_y1 = self.ax.get_ylim()
                    span_y = max(cur_y1 - cur_y0, 1.0)
                    margin_edge = span_y * 0.04  # Vùng an toàn 4% biên trên/dưới
                    x_lim = self.ax.get_xlim()
                    n_hist = len(self._chart_hist_df) if self._chart_hist_df is not None else getattr(self, "_chart_n_hist", 0)
                    is_viewing_live_tail = (x_lim[1] >= (n_hist - 5))

                    if not self.user_zoomed:
                        # Chế độ tự động: nếu giá/râu nến chạm sát hoặc vượt biên thì tự động ôm khít lại
                        if l < cur_y0 + margin_edge or h > cur_y1 - margin_edge or c < cur_y0 + margin_edge or c > cur_y1 - margin_edge:
                            new_ylim = self._compute_visible_ylim(x_lim[0], x_lim[1])
                            if new_ylim is not None:
                                self.saved_ylim = new_ylim
                                self.ax.set_ylim(new_ylim)
                    elif is_viewing_live_tail:
                        # Chế độ thu phóng thủ công ở vùng Live: nếu giá đâm xuyên qua thì tự động tịnh tiến kéo trục Y theo giá
                        if l < cur_y0 + margin_edge:
                            shift = (cur_y0 + margin_edge) - l + (span_y * 0.06)
                            self.saved_ylim = (cur_y0 - shift, cur_y1 - shift)
                            self.ax.set_ylim(self.saved_ylim)
                        elif h > cur_y1 - margin_edge:
                            shift = h - (cur_y1 - margin_edge) + (span_y * 0.06)
                            self.saved_ylim = (cur_y0 + shift, cur_y1 + shift)
                            self.ax.set_ylim(self.saved_ylim)

                    mode_label = "BIỂU ĐỒ LỆNH REAL-TIME"
                    zoom_hint = " [Nháy đúp để Reset]" if self.user_zoomed else ""
                    self.ax.set_title(
                        f"[{mode_label}] {symbol} ({active_tf}) — Giá Live: {c:.2f} ({cd_str}){zoom_hint}",
                        color=GOLD_ACCENT, fontsize=9, fontweight="bold"
                    )
                    self._request_canvas_redraw()
                    return
            except Exception:
                pass

        chart_bars = 450

        # Nếu đang soi nến của một lệnh đã đóng, đảm bảo số nến tải về đủ dài để bao quát nến khớp lệnh
        sel_f_ticket = getattr(self, "_selected_deal_ticket_focus", None)
        if sel_f_ticket:
            cd_focus = self._get_closed_deal_info(sel_f_ticket, symbol=symbol)
            if cd_focus and cd_focus.get("open_ts"):
                tf_sec_m = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600}
                t_sec = tf_sec_m.get(active_tf, 300)
                bars_needed = int((time.time() - cd_focus["open_ts"]) / t_sec) + 40
                if bars_needed > chart_bars:
                    chart_bars = min(5000, max(chart_bars, bars_needed))

        df_live = self.fetch_mt5_candles(symbol, active_tf, chart_bars, include_forming=True)
        if df_live is not None:
            self._draw_candlestick_chart(df_hist=df_live, symbol=symbol, tf=active_tf, has_forming_candle=True)

    # =========================================================================
    # VẼ BIỂU ĐỒ HỢP NHẤT REAL-TIME & DỰ BÁO AI (400 NẾN LỊCH SỬ + CROSSHAIR TRADINGVIEW)
    # =========================================================================
    # ── Biểu đồ lệnh (người dùng yêu cầu 01/12/2026): thay dự báo AI bằng lệnh TAY (Magic 0), SIGNAL (copy kèo),
    # lệnh chờ, mức Entry/SL/TP/dời BE, ghi rõ nguồn lệnh. Lệnh ĐÃ ĐÓNG không vẽ (người dùng chỉ xem ở tab Lịch sử).
    # Chỉ đọc MT5, không sửa lệnh.
    CHART_SRC_COLORS = {"TAY": "#40c4ff", "SIGNAL": "#e040fb"}
    CHART_ORDER_TYPES = {2: "BUY LIMIT", 3: "SELL LIMIT", 4: "BUY STOP", 5: "SELL STOP", 6: "BUY STOP LIMIT", 7: "SELL STOP LIMIT"}

    def _chart_src_of_magic(self, magic) -> str:
        """Nguồn lệnh theo Magic: 0 = TAY, SIGCOPY_MAGIC = SIGNAL; Magic khác -> '' (không vẽ)."""
        try:
            m = int(magic)
        except (TypeError, ValueError):
            return ""
        if m == 0:
            return "TAY"
        if m == self.SIGCOPY_MAGIC:
            return "SIGNAL"
        return ""

    def _chart_extra_orders(self, symbol: str) -> dict:
        """Lệnh đang mở TAY/SIGNAL, lệnh chờ TAY/SIGNAL của symbol.
        Lỗi đọc -> phần đó rỗng."""
        out = {"pos": [], "ord": []}
        if not MT5_AVAILABLE or not symbol:
            return out
        try:
            raw = self._positions_get_checked(symbol=symbol) or []
            out["pos"] = [p for p in raw if self._chart_src_of_magic(getattr(p, "magic", -1)) in ("TAY", "SIGNAL")]
        except Exception:
            pass
        try:
            with self._mt5_lock:
                ords = mt5.orders_get(symbol=symbol)
            out["ord"] = [o for o in (ords or ()) if self._chart_src_of_magic(getattr(o, "magic", -1))
                          and int(getattr(o, "type", -1)) in self.CHART_ORDER_TYPES]
        except Exception:
            pass
        return out

    @staticmethod
    def _chart_extra_sig(ex: dict) -> tuple:
        """Chữ ký phần lệnh vẽ thêm: đổi lệnh/SL/TP/lệnh chờ -> vẽ lại cả biểu đồ."""
        try:
            return (
                tuple((p.ticket, round(float(p.sl), 2), round(float(p.tp), 2)) for p in ex.get("pos", [])),
                tuple((o.ticket, round(float(o.price_open), 2), round(float(o.sl), 2), round(float(o.tp), 2)) for o in ex.get("ord", [])),
            )
        except Exception:
            return ()

    def _chart_extra_entry_text(self, src: str, p, be_tag: str) -> str:
        side = "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL"
        return f" {src} #{p.ticket} {side} {float(p.volume):g} vào {p.price_open:.2f} ({p.profit:+.1f}$){be_tag} "

    def _draw_chart_extra_orders(self, symbol: str, hist, tf: str, base_label_x: float, col_step_x: float, col0: int):
        """Vẽ lệnh TAY/SIGNAL đang mở, lệnh chờ, mức SL/TP/dời BE (gộp mức trùng)."""
        ex = self._chart_extra_orders(symbol)
        self._chart_extra_sig_drawn = self._chart_extra_sig(ex)
        self._chart_extra_entry_lbls = {}
        ax = self.ax
        colors = self.CHART_SRC_COLORS
        try:
            eps_eq = float(self._get_symbol_tolerances(symbol)["eps_equal"])
        except Exception:
            eps_eq = 0.05
        try:
            with self._mt5_lock:
                si = mt5.symbol_info(symbol)
            csz = float(si.trade_contract_size) if (si and si.trade_contract_size > 0) else (1.0 if "BTC" in symbol.upper() else 100.0)
        except Exception:
            csz = 100.0
        snap = self.__dict__.get("_sigcopy_snap") or {}
        tp1_map = self.__dict__.get("_sigcopy_tp1", {})
        man_on, man_trig = False, 1.0
        try:
            if self.active_profile_key in self.MANUAL_MGR_DEFAULTS:
                man_on, man_trig = self._manual_mgr_cfg(self.active_profile_key)[:2]
        except Exception:
            pass
        man_r = (self.__dict__.get("_manual_be_state", {}).get(symbol) or {}).get("r", {})
        sig_r = (self.__dict__.get("_sigcopy_be_state") or {}).get("r", {})
        levels = {}  # (src, loại, giá) -> mức gộp

        def _usd(is_buy, vol, open_p, target):
            return (target - open_p) * (1.0 if is_buy else -1.0) * float(vol) * csz

        def _level(src, kind, price, col, usd, ticket, color):
            key = (src, kind, round(float(price), 2))
            lv = levels.setdefault(key, {"src": src, "kind": kind, "price": float(price), "col": col, "usd": 0.0,
                                         "tickets": [], "color": color})
            lv["usd"] += usd
            lv["tickets"].append(ticket)

        col = col0
        for p in ex["pos"]:
            src = self._chart_src_of_magic(p.magic)
            c_src = colors[src]
            is_buy = (p.type == mt5.POSITION_TYPE_BUY)
            sl, tp = float(p.sl or 0.0), float(p.tp or 0.0)
            at_be = False
            try:
                at_be = self._is_pos_at_be(p, eps_eq)
            except Exception:
                pass
            be_tag = " [đã dời BE]" if at_be else ""
            ax.axhline(y=p.price_open, color=c_src, linestyle="-", linewidth=0.9, alpha=0.85, zorder=15)
            t_ent = ax.text(base_label_x + (col % 5) * col_step_x, p.price_open, self._chart_extra_entry_text(src, p, be_tag),
                            color="#000000", backgroundcolor=c_src, fontsize=7.0, fontweight="bold", va="center",
                            clip_on=True, zorder=18)
            self._pos_text_artists.append((t_ent, col % 5))
            self._chart_extra_entry_lbls[p.ticket] = (t_ent, src, be_tag)
            if sl > 0 and abs(sl - p.price_open) > eps_eq:
                _level(src, "SL (đã dời BE)" if at_be else "SL", sl, col, _usd(is_buy, p.volume, p.price_open, sl), p.ticket,
                       GOLD_ACCENT if at_be else "#ff5252")
            if tp > 0:
                _level(src, "TP", tp, col, _usd(is_buy, p.volume, p.price_open, tp), p.ticket, "#69f0ae")
            # Mức giá bot sẽ dời SL về Entry (chưa dời)
            trig = 0.0
            if not at_be:
                try:
                    if src == "SIGNAL" and snap.get("be_mode", "tp1") == "tp1":
                        m = re.match(r"KRCP\s+([\d.]+)", str(getattr(p, "comment", "") or ""))
                        trig = float(m.group(1)) if m else float(tp1_map.get(p.ticket, 0.0) or 0.0)
                    elif src == "SIGNAL" and snap.get("be_mode") == "price":
                        d_p = float(snap.get("be_price", 5.0))
                        trig = (p.price_open + d_p) if is_buy else (p.price_open - d_p)
                    elif src == "SIGNAL" and snap.get("be_mode") == "1r":
                        one_r = sig_r.get(p.ticket) or (abs(p.price_open - sl) if sl > 0 else 0.0)
                        trig = (p.price_open + one_r) if (one_r and is_buy) else ((p.price_open - one_r) if one_r else 0.0)
                    elif src == "TAY" and man_on:
                        one_r = man_r.get(p.ticket) or (abs(p.price_open - sl) if sl > 0 else 0.0)
                        d = float(man_trig) if self._mm_trig_price(self.active_profile_key) else one_r * float(man_trig)
                        trig = (p.price_open + d) if (d and is_buy) else ((p.price_open - d) if d else 0.0)
                except Exception:
                    trig = 0.0
            if trig > 0 and not (tp > 0 and abs(trig - tp) <= eps_eq):
                _level(src, "dời BE khi tới", trig, col, _usd(is_buy, p.volume, p.price_open, trig), p.ticket, "#ffab40")
            col += 1

        for o in ex["ord"]:
            src = self._chart_src_of_magic(o.magic)
            c_src = colors[src]
            o_type = int(o.type)
            is_buy = o_type in (2, 4, 6)
            vol = float(getattr(o, "volume_current", 0.0) or getattr(o, "volume_initial", 0.0) or 0.0)
            price = float(o.price_open)
            ax.axhline(y=price, color=c_src, linestyle="--", linewidth=0.85, alpha=0.75, zorder=14)
            t_o = ax.text(base_label_x + (col % 5) * col_step_x, price,
                          f" {src} lệnh chờ #{o.ticket} {self.CHART_ORDER_TYPES[o_type]} {vol:g} @ {price:.2f} ",
                          color=c_src, bbox=dict(boxstyle="square,pad=0.18", facecolor="#131722", edgecolor=c_src, lw=0.8, alpha=0.9),
                          fontsize=7.0, fontweight="bold", va="center", clip_on=True, zorder=18)
            self._pos_text_artists.append((t_o, col % 5))
            if float(o.sl or 0.0) > 0:
                _level(src, "SL lệnh chờ", float(o.sl), col, _usd(is_buy, vol, price, float(o.sl)), o.ticket, "#ff5252")
            if float(o.tp or 0.0) > 0:
                _level(src, "TP lệnh chờ", float(o.tp), col, _usd(is_buy, vol, price, float(o.tp)), o.ticket, "#69f0ae")
            col += 1

        for lv in levels.values():
            n = len(lv["tickets"])
            who = f"#{lv['tickets'][0]}" if n == 1 else f"{n} lệnh"
            ax.axhline(y=lv["price"], color=lv["color"], linestyle=":", linewidth=0.85, alpha=0.8, zorder=14)
            t_lv = ax.text(base_label_x + (lv["col"] % 5) * col_step_x, lv["price"],
                           f" {lv['src']} {who} {lv['kind']} {lv['price']:.2f} ({lv['usd']:+.1f}$) ",
                           color=lv["color"], bbox=dict(boxstyle="square,pad=0.18", facecolor="#131722", edgecolor=lv["color"],
                                                        lw=0.7, alpha=0.88),
                           fontsize=6.8, va="center", clip_on=True, zorder=17)
            self._pos_text_artists.append((t_lv, lv["col"] % 5))

    def _draw_candlestick_chart(self, df_hist, symbol, tf, has_forming_candle=True):
        self.ax.clear()
        self._style_axes()
        self._highlight_active_tf_btn(tf)
        self._pos_text_artists = []

        # Nạp tối đa 450 nến lịch sử phía sau để khi thu nhỏ (Zoom Out) hoặc kéo lùi không bị khoảng trống đen
        max_hist_bars = 450
        hist = df_hist.iloc[-max_hist_bars:].reset_index(drop=True)
        n_hist = len(hist)
        pred_gap = 0
        total_x = n_hist
        self._chart_hist_df = hist
        self._chart_mean_df = None
        self._chart_n_hist = n_hist
        self._chart_pred_gap = pred_gap
        self._chart_total_x = total_x

        default_vis = int(getattr(self, "_chart_default_vis", 110) or 110)  # ô Mục 1 (09/12/2026), trước cố định 170
        if self.user_zoomed and self.saved_xlim is not None:
            view_xlim = self.saved_xlim
        else:
            view_xlim = (max(-1.5, n_hist - default_vis - 0.5), total_x + 4.0)

        # 1. Vẽ toàn bộ nến lịch sử bằng Vectorized Collection (gộp 399 nến đã đóng thành 2 Artist duy nhất giúp tăng tốc 30x)
        opens = hist["open"].to_numpy(dtype=float)
        highs = hist["high"].to_numpy(dtype=float)
        lows = hist["low"].to_numpy(dtype=float)
        closes = hist["close"].to_numpy(dtype=float)

        n_closed = (n_hist - 1) if (has_forming_candle and n_hist >= 1) else n_hist
        if n_closed > 0:
            xs_c = np.arange(n_closed, dtype=float)
            o_c = opens[:n_closed]
            h_c = highs[:n_closed]
            l_c = lows[:n_closed]
            c_c = closes[:n_closed]
            colors_c = [GREEN_UP if c_c[k] >= o_c[k] else RED_DOWN for k in range(n_closed)]

            wick_segs = [((xs_c[k], l_c[k]), (xs_c[k], h_c[k])) for k in range(n_closed)]
            wick_coll = LineCollection(wick_segs, colors=colors_c, linewidths=1.2, zorder=2)
            self.ax.add_collection(wick_coll)

            bottoms_c = np.minimum(o_c, c_c)
            heights_c = np.maximum(np.abs(c_c - o_c), 0.05)
            tops_c = bottoms_c + heights_c
            # Thân nến rộng 0.66 (±0.33) giúp khoảng cách giữa các cây nến gần lại 50% (từ 0.68 xuống 0.34)
            body_verts = [
                [
                    (xs_c[k] - 0.33, bottoms_c[k]),
                    (xs_c[k] + 0.33, bottoms_c[k]),
                    (xs_c[k] + 0.33, tops_c[k]),
                    (xs_c[k] - 0.33, tops_c[k]),
                ]
                for k in range(n_closed)
            ]
            body_coll = PolyCollection(body_verts, facecolors=colors_c, edgecolors=colors_c, linewidths=0.5, zorder=3)
            self.ax.add_collection(body_coll)

        # Vẽ riêng cây nến đang nhảy (Forming Candle) để có thể cập nhật tại chỗ mỗi 2 giây mà không cần vẽ lại biểu đồ
        self._forming_wick_line = None
        self._forming_body_rect = None
        if has_forming_candle and n_hist >= 1:
            i_f = n_hist - 1
            o_f, h_f, l_f, c_f = opens[i_f], highs[i_f], lows[i_f], closes[i_f]
            col_f = CYAN_LIVE if c_f >= o_f else "#ff4081"
            (self._forming_wick_line,) = self.ax.plot([i_f, i_f], [l_f, h_f], color=col_f, linewidth=1.4, zorder=4)
            bot_f = min(o_f, c_f)
            hgt_f = max(abs(c_f - o_f), 0.05)
            self._forming_body_rect = Rectangle((i_f - 0.33, bot_f), 0.66, hgt_f, facecolor=col_f, edgecolor=col_f, zorder=4)
            self.ax.add_patch(self._forming_body_rect)

        live_price = float(closes[-1])
        self._live_price_hline = self.ax.axhline(
            y=live_price, color=CYAN_LIVE, linestyle="-.", linewidth=0.9, alpha=0.85
        )

        last_candle_ts = hist["timestamps"].iloc[-1]
        cd_str = self._get_candle_countdown_str(last_candle_ts, tf, symbol=symbol)

        # Hiển thị Nhãn Mức Giá Hiện Tại trực tiếp trên Thanh Giá bên phải (như TradingView)
        self._live_price_annot = self.ax.annotate(
            f" {live_price:.2f} ",
            xy=(1.0, live_price),
            xycoords=("axes fraction", "data"),
            xytext=(2, 0),
            textcoords="offset points",
            color="#000000",
            fontsize=8.5,
            fontweight="bold",
            va="center",
            ha="left",
            bbox=dict(boxstyle="square,pad=0.22", facecolor=CYAN_LIVE, edgecolor="#00b8d4", lw=1),
            annotation_clip=False,
            zorder=20
        )

        # Đồng hồ đếm ngược thời gian đóng cây nến hiện tại trực tiếp dưới nhãn giá (chuẩn TradingView)
        self._candle_countdown_annot = self.ax.annotate(
            f" {cd_str} ",
            xy=(1.0, live_price),
            xycoords=("axes fraction", "data"),
            xytext=(2, -13),
            textcoords="offset points",
            color="#00e5ff",
            fontsize=8.0,
            fontweight="bold",
            va="center",
            ha="left",
            bbox=dict(boxstyle="square,pad=0.20", facecolor="#131722", edgecolor="#2a2e39", lw=1),
            annotation_clip=False,
            zorder=19
        )

        span_x = max(view_xlim[1] - view_xlim[0], 10.0)
        base_label_x = view_xlim[0] + span_x * 0.018
        col_step_x = span_x * 0.18

        # Lệnh đã đóng đang soi (nháy đúp ở tab Lịch sử)
        sel_tickets = self._get_selected_tickets_for_profile(self.active_profile_key)

        # 2a. Lệnh TAY / SIGNAL (copy kèo), lệnh chờ, mức dời BE (01/12/2026)
        self._chart_extra_sig_drawn = None
        self._chart_extra_entry_lbls = {}
        try:
            self._draw_chart_extra_orders(symbol, hist, tf, base_label_x, col_step_x, 0)
        except Exception as _ex_err:
            if time.monotonic() - float(self.__dict__.get("_chart_extra_err_t", -1e9)) > 60.0:
                self.__dict__["_chart_extra_err_t"] = time.monotonic()
                self._write_file_log(f"[BIỂU ĐỒ] Lỗi vẽ lệnh tay/signal: {_ex_err}", is_error=True)

        # 2b. Hiển thị Lệnh Đã Đóng & Tô Màu Vàng Cây Nến Khớp Lệnh khi người dùng nhấp chọn trong bảng Lịch Sử
        sel_closed_deal = None
        if sel_tickets:
            for t_sel in sel_tickets:
                cd_cand = self._get_closed_deal_info(t_sel, symbol=symbol)
                if cd_cand is not None:
                    sel_closed_deal = cd_cand
                    break

        self._active_viewing_closed_deal = sel_closed_deal

        if sel_closed_deal is not None:
            cd = sel_closed_deal
            open_ts = int(cd.get("open_ts") or 0)
            open_p = float(cd.get("open_price") or 0.0)
            sl_p = float(cd.get("sl") or 0.0)
            tp_p = float(cd.get("tp") or 0.0)
            close_p = float(cd.get("close_price") or 0.0)
            net_pnl = float(cd.get("net_pnl") or 0.0)
            cmd_type = str(cd.get("type", "BUY")).upper()
            is_buy = (cmd_type == "BUY")
            status_str = str(cd.get("status", "")).strip()

            # 1. Tìm cây nến khớp lệnh chính xác trên biểu đồ
            tf_sec_map = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600}
            tf_sec = tf_sec_map.get(tf, 300)
            k_match = -1
            ts_vals = [int(pd.to_datetime(t).timestamp()) for t in hist["timestamps"]] if n_hist > 0 else []
            if open_ts > 0 and n_hist > 0:
                for idx_k, c_ts in enumerate(ts_vals):
                    if c_ts <= open_ts < (c_ts + tf_sec):
                        k_match = idx_k
                        break
                if k_match < 0:
                    diffs = [abs(c_ts - open_ts) for c_ts in ts_vals]
                    min_diff_idx = int(np.argmin(diffs))
                    if diffs[min_diff_idx] <= tf_sec * 2:
                        k_match = min_diff_idx

            # Tự động trượt tầm nhìn về cây nến khớp lệnh (Auto-focus) nếu vừa nhấp chọn
            if getattr(self, "_selected_deal_ticket_focus", None) == cd["ticket"] and k_match >= 0:
                # Giữ nguyên độ rộng khung nhìn hiện tại (không phóng to), chỉ dời khung sao cho nến vào lệnh nằm giữa
                _span = max(float(view_xlim[1] - view_xlim[0]), 70.0)
                _left = k_match - _span * 0.5
                _right = _left + _span
                if _right > total_x + 5.0:
                    _right = total_x + 5.0
                    _left = _right - _span
                if _left < -1.5:
                    _left = -1.5
                    _right = _left + _span
                new_xlim = (_left, _right)
                self.saved_xlim = new_xlim
                self.user_zoomed = True
                self.ax.set_xlim(new_xlim)
                view_xlim = new_xlim
                span_x = max(view_xlim[1] - view_xlim[0], 10.0)
                base_label_x = view_xlim[0] + span_x * 0.018
                col_step_x = span_x * 0.18
                self._selected_deal_ticket_focus = None

                # Tự động tính toán lại trục Y ôm trọn các nến quanh lệnh đã đóng và các mức Entry/SL/TP/Exit
                auto_y = self._compute_visible_ylim(new_xlim[0], new_xlim[1])
                if auto_y is not None:
                    self.saved_ylim = auto_y
                    self.ax.set_ylim(auto_y)

            # 2. Tô màu VÀNG cây nến khớp lệnh & Đánh dấu X cây nến đóng lệnh (Không vẽ khung chú thích che nến)
            if 0 <= k_match < n_hist:
                o_m = float(opens[k_match])
                h_m = float(highs[k_match])
                l_m = float(lows[k_match])
                c_m = float(closes[k_match])

                # Râu nến vàng thanh mảnh
                self.ax.plot([k_match, k_match], [l_m, h_m], color="#ffd700", linewidth=1.8, zorder=25)
                # Thân nến vàng gọn gàng với viền mảnh
                bot_m = min(o_m, c_m)
                hgt_m = max(abs(c_m - o_m), 0.06)
                gold_rect = Rectangle(
                    (k_match - 0.36, bot_m), 0.72, hgt_m,
                    facecolor="#ffd700", edgecolor="#ffffff", linewidth=0.8, alpha=0.92, zorder=26
                )
                self.ax.add_patch(gold_rect)

                # Đánh dấu cây nến đóng lệnh bằng dấu x (chỉ vẽ dấu x, không vẽ khung chú thích)
                close_ts = int(cd.get("close_ts") or 0)
                k_close = -1
                if close_ts > 0 and n_hist > 0:
                    for idx_k, c_ts in enumerate(ts_vals):
                        if c_ts <= close_ts < (c_ts + tf_sec):
                            k_close = idx_k
                            break
                if 0 <= k_close < n_hist and close_p > 0:
                    exit_col = "#ff1744" if net_pnl < 0 else "#00e676"
                    self.ax.plot(k_close, close_p, marker="x", markersize=8, color=exit_col, markeredgewidth=1.6, zorder=40)

            # 3. Vẽ 3 đường mức giá Entry, SL, TP của lệnh đã đóng (Nét mảnh thanh thoát, nhãn tối viền mảnh không che chữ)
            # Đường Entry
            self.ax.axhline(y=open_p, color="#ffd700", linestyle="--", linewidth=0.9, alpha=0.80, zorder=28)
            t_closed_ent = self.ax.text(
                base_label_x, open_p,
                f" [#{cd['ticket']}] Entry: {open_p:.2f} | PnL: {net_pnl:+.2f}$ ",
                color="#ffd700",
                bbox=dict(boxstyle="square,pad=0.18", facecolor="#131722", edgecolor="#ffd700", lw=0.8, alpha=0.88),
                fontsize=7.2, fontweight="bold", va="center", clip_on=True, zorder=35
            )
            self._pos_text_artists.append((t_closed_ent, 0))

            # Đường SL
            if sl_p > 0:
                sl_dist = abs(open_p - sl_p)
                self.ax.axhline(y=sl_p, color="#ff5252", linestyle=":", linewidth=0.85, alpha=0.75, zorder=28)
                t_closed_sl = self.ax.text(
                    base_label_x, sl_p,
                    f" [#{cd['ticket']}] SL: {sl_p:.2f} (-{sl_dist:.2f}) ",
                    color="#ff8a80",
                    bbox=dict(boxstyle="square,pad=0.18", facecolor="#131722", edgecolor="#ff5252", lw=0.8, alpha=0.88),
                    fontsize=7.0, va="center", clip_on=True, zorder=35
                )
                self._pos_text_artists.append((t_closed_sl, 0))

            # Đường TP
            if tp_p > 0:
                tp_dist = abs(tp_p - open_p)
                self.ax.axhline(y=tp_p, color="#69f0ae", linestyle=":", linewidth=0.85, alpha=0.75, zorder=28)
                t_closed_tp = self.ax.text(
                    base_label_x, tp_p,
                    f" [#{cd['ticket']}] TP: {tp_p:.2f} (+{tp_dist:.2f}) ",
                    color="#69f0ae",
                    bbox=dict(boxstyle="square,pad=0.18", facecolor="#131722", edgecolor="#69f0ae", lw=0.8, alpha=0.88),
                    fontsize=7.0, va="center", clip_on=True, zorder=35
                )
                self._pos_text_artists.append((t_closed_tp, 0))

            # Đường Exit nếu khác SL và TP
            if close_p > 0 and (sl_p == 0 or abs(close_p - sl_p) > 0.05) and (tp_p == 0 or abs(close_p - tp_p) > 0.05):
                self.ax.axhline(y=close_p, color="#ffb74d", linestyle=":", linewidth=0.8, alpha=0.70, zorder=27)
                t_closed_exit = self.ax.text(
                    base_label_x + col_step_x, close_p,
                    f" [#{cd['ticket']}] Đóng: {close_p:.2f} ",
                    color="#ffb74d",
                    bbox=dict(boxstyle="square,pad=0.18", facecolor="#131722", edgecolor="#ffb74d", lw=0.8, alpha=0.88),
                    fontsize=7.0, va="center", clip_on=True, zorder=34
                )
                self._pos_text_artists.append((t_closed_exit, 1))

        all_times = list(hist["timestamps"].dt.strftime("%H:%M"))
        self._chart_all_times = all_times

        # 4. Khởi tạo bộ Crosshair nét đứt + Nhãn giá tối bên phải kiểu TradingView (Ảnh 1)
        self.cross_vline = self.ax.axvline(x=n_hist - 1, color="#8b98a9", linestyle="--", linewidth=0.85, alpha=0.85, visible=False, zorder=20)
        self.cross_hline = self.ax.axhline(y=live_price, color="#8b98a9", linestyle="--", linewidth=0.85, alpha=0.85, visible=False, zorder=20)
        self.cross_price_annot = self.ax.annotate(
            "",
            xy=(1.0, live_price),
            xycoords=("axes fraction", "data"),
            xytext=(2, 0),
            textcoords="offset points",
            color="#ffffff",
            fontsize=8.5,
            fontweight="bold",
            va="center",
            ha="left",
            bbox=dict(boxstyle="square,pad=0.24", facecolor="#131722", edgecolor="#4c525e", lw=1),
            annotation_clip=False,
            visible=False,
            zorder=25
        )
        self.cross_time_annot = self.ax.annotate(
            "",
            xy=(n_hist - 1, 0.0),
            xycoords=("data", "axes fraction"),
            xytext=(0, -14),
            textcoords="offset points",
            color="#ffffff",
            fontsize=8,
            fontweight="bold",
            va="center",
            ha="center",
            bbox=dict(boxstyle="square,pad=0.22", facecolor="#131722", edgecolor="#4c525e", lw=1),
            annotation_clip=False,
            visible=False,
            zorder=25
        )

        mode_label = "BIỂU ĐỒ LỆNH REAL-TIME"
        zoom_hint = " [Nháy đúp để Reset]" if self.user_zoomed else ""
        if sel_closed_deal is not None:
            cd = sel_closed_deal
            open_p_str = f"{float(cd.get('open_price') or 0.0):.2f}"
            close_p_str = f"{float(cd.get('close_price') or 0.0):.2f}"
            pnl_str = f"{float(cd.get('net_pnl') or 0.0):+.2f}$"
            self.ax.set_title(
                f"🔍 [SOI NẾN LỆNH #{cd['ticket']}] {cd.get('type')} @ {open_p_str} ➔ Đóng @ {close_p_str} | PnL: {pnl_str} ({status_str}) — {symbol} ({tf}){zoom_hint}",
                color=GOLD_ACCENT, fontsize=8.8, fontweight="bold"
            )
        else:
            self.ax.set_title(
                f"[{mode_label}] {symbol} ({tf}) — Giá Live: {live_price:.2f} ({cd_str}){zoom_hint}",
                color=GOLD_ACCENT, fontsize=9, fontweight="bold"
            )
        handles, labels = self.ax.get_legend_handles_labels()
        if handles and any(bool(lbl and not lbl.startswith("_")) for lbl in labels):
            self.ax.legend(loc="upper left", facecolor=PANEL_BG, edgecolor="#2b3548", labelcolor=TEXT_MAIN, fontsize=8, framealpha=0.85)

        if self.user_zoomed and self.saved_xlim is not None:
            if self.saved_ylim is None:
                self.saved_ylim = self._compute_visible_ylim(self.saved_xlim[0], self.saved_xlim[1])

            # Nếu người dùng đang zoom nhưng giá hoặc râu nến mới đâm xuyên ra ngoài thì tự động kéo trục Y theo (CHỈ khi đang ở vùng đuôi Live)
            is_viewing_live_tail = (self.saved_xlim[1] >= (n_hist - 5))
            if is_viewing_live_tail and self.saved_ylim is not None:
                cur_y0, cur_y1 = self.saved_ylim
                span_y = max(cur_y1 - cur_y0, 1.0)
                margin_y = span_y * 0.04
                last_l = float(hist["low"].iloc[-1])
                last_h = float(hist["high"].iloc[-1])
                if last_l < cur_y0 + margin_y:
                    shift = (cur_y0 + margin_y) - last_l + (span_y * 0.06)
                    self.saved_ylim = (cur_y0 - shift, cur_y1 - shift)
                elif last_h > cur_y1 - margin_y:
                    shift = last_h - (cur_y1 - margin_y) + (span_y * 0.06)
                    self.saved_ylim = (cur_y0 + shift, cur_y1 + shift)

            self.ax.set_xlim(self.saved_xlim)
            if self.saved_ylim is not None:
                self.ax.set_ylim(self.saved_ylim)
            self._sync_xlim_dependents(self.saved_xlim)
        else:
            self.ax.set_xlim(view_xlim)
            auto_ylim = self._compute_visible_ylim(view_xlim[0], view_xlim[1])
            if auto_ylim is not None:
                auto_ylim = self._stable_ylim(auto_ylim)
                self.saved_ylim = auto_ylim
                self.ax.set_ylim(auto_ylim)
            self._sync_xlim_dependents(view_xlim)

        if self._last_hover_xy is not None:
            self._apply_crosshair_xy(self._last_hover_xy[0], self._last_hover_xy[1])

        sel_sig = tuple(sorted(self._get_selected_tickets_for_profile(self.active_profile_key)))
        self._last_drawn_chart_key = (symbol, tf, hist["timestamps"].iloc[-1])
        self._last_drawn_pos_sig = (sel_sig, getattr(self, "_chart_extra_sig_drawn", None))

        # Lề theo điểm ảnh (02/12/2026, người dùng thấy biểu đồ hẹp): tiêu đề ~26px, nhãn giờ ~24px, khung nến được phần còn lại
        try:
            _fh = max(float(self.fig.get_size_inches()[1] * self.fig.dpi), 200.0)
            self.fig.subplots_adjust(left=0.045, right=0.945, top=min(0.97, 1.0 - 26.0 / _fh), bottom=max(0.03, 24.0 / _fh))
        except Exception:
            self.fig.subplots_adjust(left=0.045, right=0.945, top=0.93, bottom=0.07)
        self._request_canvas_redraw()


def run_first_time_setup():
    """Thiết lập thông số mặc định và tự động tạo Shortcut chạy phần mềm trong thư mục & ngoài Desktop."""
    import subprocess
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    default_settings = dict(DEFAULT_PROFILE_SETTINGS["XAUUSD"])
    default_settings["profiles"] = {
        "XAUUSD": dict(DEFAULT_PROFILE_SETTINGS["XAUUSD"]),
        "BTCUSD": dict(DEFAULT_PROFILE_SETTINGS["BTCUSD"]),
    }
    if not os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(default_settings, f, ensure_ascii=False, indent=2)

    # Nếu chưa có Icon trong AppData, tự động tạo Icon tròn vàng/đen sắc nét
    if not os.path.exists(ICON_ICO_FILE) or not os.path.exists(ICON_PNG_FILE):
        try:
            import base64, io
            from PIL import Image
            img = Image.open(io.BytesIO(base64.b64decode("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"))).resize((256, 256), Image.Resampling.LANCZOS)
            img.save(ICON_PNG_FILE, format="PNG")
            img.save(ICON_ICO_FILE, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
        except Exception:
            pass

    work_dir = os.path.dirname(os.path.abspath(__file__))
    bot_py = os.path.abspath(__file__)
    py_dir = os.path.dirname(sys.executable)
    pyw_exe = os.path.join(py_dir, "pythonw.exe")
    if not os.path.exists(pyw_exe):
        pyw_exe = sys.executable

    ps_cmd = (
        "$WshShell = New-Object -ComObject WScript.Shell; "
        f"$workDir = '{work_dir}'; "
        f"$botPy = '{bot_py}'; "
        f"$pywExe = '{pyw_exe}'; "
        f"$icoPath = '{ICON_ICO_FILE}'; "
        "$deskDir = [Environment]::GetFolderPath('Desktop'); "
        "foreach ($lnk in @((Join-Path $workDir 'AI Scalping M5.lnk'), (Join-Path $deskDir 'AI Scalping M5.lnk'))) { "
        "$s = $WshShell.CreateShortcut($lnk); "
        "$s.TargetPath = $pywExe; "
        "$s.Arguments = '-B \"' + $botPy + '\"'; "
        "$s.WorkingDirectory = $workDir; "
        "if (Test-Path $icoPath) { $s.IconLocation = $icoPath + ',0' }; "
        "$s.Description = 'AI (KhaTran) - Phần Mềm Scalping Vàng & Quản Lý Lệnh Real-Time'; "
        "$s.Save() }"
    )
    try:
        startupinfo = None
        creationflags = 0
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0  # SW_HIDE
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            stdin=subprocess.DEVNULL,
            startupinfo=startupinfo,
            check=False,
            creationflags=creationflags
        )
    except Exception:
        pass


def _running_mt5_terminal_paths() -> list:
    """Đường dẫn đầy đủ các terminal64.exe (MT5) đang chạy, chỉ dùng Win32 API (không bật console). Lỗi -> []."""
    paths = []
    try:
        import ctypes.wintypes as wt

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]

        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == wt.HANDLE(-1).value:
            return []
        try:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = k32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                if pe.szExeFile.lower() == "terminal64.exe":
                    h = k32.OpenProcess(0x1000, False, pe.th32ProcessID)  # PROCESS_QUERY_LIMITED_INFORMATION
                    if h:
                        try:
                            buf = ctypes.create_unicode_buffer(1024)
                            size = wt.DWORD(1024)
                            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) and buf.value not in paths:
                                paths.append(buf.value)
                        finally:
                            k32.CloseHandle(h)
                ok = k32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            k32.CloseHandle(snap)
    except Exception:
        return paths
    return paths


def _find_other_running_bot_pids() -> list:
    """Tìm toàn bộ các tiến trình python/pythonw khác đang chạy mt5_scalping_bot.py ngầm trên máy hoàn toàn trong bộ nhớ (không bật console)."""
    import subprocess
    my_pid = os.getpid()
    found_pids = set()

    # 1. Kiểm tra PID lưu trong INSTANCE_LOCK_FILE trước (nhanh nhất, < 1ms qua Win32 API thuần)
    try:
        if os.path.exists(INSTANCE_LOCK_FILE):
            with open(INSTANCE_LOCK_FILE, "r", encoding="utf-8") as f:
                lock_data = json.load(f)
            locked_pid = int(lock_data.get("pid", 0))
            if locked_pid > 0 and locked_pid != my_pid:
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                h_proc = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, locked_pid)
                if h_proc:
                    exit_code = ctypes.c_ulong(0)
                    if ctypes.windll.kernel32.GetExitCodeProcess(h_proc, ctypes.byref(exit_code)) and exit_code.value == 259:
                        found_pids.add(locked_pid)
                    ctypes.windll.kernel32.CloseHandle(h_proc)
    except Exception:
        pass

    # Nếu đã tìm thấy PID từ lock file, trả về ngay lập tức (không cần gọi bất kỳ tiến trình con nào)
    if found_pids:
        return sorted(found_pids)

    # 2. Quét dự phòng bằng tasklist có cờ CREATE_NO_WINDOW và SW_HIDE (ẩn 100%, không spawn powershell làm chớp màn hình)
    try:
        startupinfo = None
        creationflags = 0
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0  # SW_HIDE
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        res = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq pythonw.exe", "/FO", "CSV", "/NH"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3,
            startupinfo=startupinfo,
            creationflags=creationflags
        )
        for line in (res.stdout or "").splitlines():
            parts = [p.strip('"') for p in line.split(",")]
            if len(parts) >= 2 and parts[1].isdigit():
                pid_val = int(parts[1])
                if pid_val > 0 and pid_val != my_pid:
                    found_pids.add(pid_val)
    except Exception:
        pass

    return sorted(found_pids)


def _terminate_pids(pids: list):
    """Đóng dứt khoát danh sách các tiến trình App cũ đang chạy ngầm."""
    import subprocess
    PROCESS_TERMINATE = 0x0001
    for pid in pids:
        killed = False
        try:
            h_proc = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
            if h_proc:
                ctypes.windll.kernel32.TerminateProcess(h_proc, 0)
                ctypes.windll.kernel32.CloseHandle(h_proc)
                killed = True
        except Exception:
            pass
        if not killed:
            try:
                startupinfo = None
                creationflags = 0
                if sys.platform == "win32":
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    startupinfo.wShowWindow = 0  # SW_HIDE
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=3,
                    startupinfo=startupinfo,
                    creationflags=creationflags
                )
            except Exception:
                pass


def ensure_single_app_instance():
    """
    Kiểm tra khi khởi động xem có phiên bản App nào đang mở sẵn hoặc bị treo chạy ngầm không:
    - Nếu khởi động tự động sau khi cập nhật OTA (--after-update): Tự động đóng phiên cũ đang thoát và mở thẳng phiên mới (không hiện bảng hỏi).
    - Nếu khởi động lần đầu bình thường: Trả về ngay lập tức (< 0.05ms), tuyệt đối không mở Terminal hay quét tiến trình.
    - Nếu phát hiện tiến trình cũ: Hiển thị hộp thoại cho phép người dùng ĐÓNG tiến trình ngầm cũ để mở phiên mới sạch sẽ,
      hoặc chuyển sang cửa sổ đang mở sẵn (tuyệt đối không để 2 App chạy song song gây xung đột MT5 / vào đúp lệnh).
    """
    global _SINGLETON_MUTEX_HANDLE
    is_after_update = ("--after-update" in sys.argv)
    if is_after_update:
        old_pids = _find_other_running_bot_pids()
        if old_pids:
            _terminate_pids(old_pids)
            time.sleep(0.35)

    mutex_name = "Local\\KhaTran_Kronos_MT5_Scalping_Bot_Singleton_v2"
    already_exists = False
    try:
        _SINGLETON_MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            already_exists = True
    except Exception:
        pass

    # Nếu không bị trùng Mutex (hoặc vừa khởi chạy tự động sau cập nhật OTA): Ghi nhận lock file và vào app tức thì
    if not already_exists or is_after_update:
        try:
            os.makedirs(os.path.dirname(INSTANCE_LOCK_FILE), exist_ok=True)
            with open(INSTANCE_LOCK_FILE, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "time": time.time()}, f)
        except Exception:
            pass
        return

    other_pids = _find_other_running_bot_pids()
    if not already_exists and not other_pids:
        return

    pids_label = ", ".join(str(p) for p in other_pids) if other_pids else "Đang hoạt động"
    tmp_root = tk.Tk()
    tmp_root.withdraw()
    try:
        tmp_root.attributes("-topmost", True)
    except Exception:
        pass

    choice_kill_old = messagebox.askyesno(
        "⚠️ Phát Hiện App Đang Chạy Ngầm / Mở Trùng",
        f"Phát hiện phần mềm AI Scalping Bot (PID: {pids_label}) đang chạy sẵn hoặc đang chạy ngầm trên máy!\n"
        f"Nếu để 2 App chạy cùng lúc sẽ gây xung đột kết nối MT5 và vào đúp lệnh.\n\n"
        f"• Bấm [YES / Có]: Tự động ĐÓNG toàn bộ tiến trình cũ đang chạy ngầm và khởi động phiên mới này.\n"
        f"• Bấm [NO / Không]: Giữ nguyên App đang chạy (không mở thêm cửa sổ mới).",
        parent=tmp_root
    )
    tmp_root.destroy()

    if choice_kill_old:
        if other_pids:
            _terminate_pids(other_pids)
            time.sleep(0.45)
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            ts_ms = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            daily_path = os.path.join(LOG_DIR, f"bot_activity_{datetime.now().strftime('%Y-%m-%d')}.log")
            with open(daily_path, "a", encoding="utf-8") as f:
                f.write(f"[{ts_ms}] 🛡️ [CHỐNG XUNG ĐỘT NGẦM] Đã tự động đóng tiến trình App cũ (PID: {pids_label}) để khởi động phiên mới sạch sẽ.\n")
        except Exception:
            pass
    else:
        # Đưa cửa sổ App đang chạy sẵn lên tiền cảnh nếu có lưu HWND
        try:
            if os.path.exists(INSTANCE_LOCK_FILE):
                with open(INSTANCE_LOCK_FILE, "r", encoding="utf-8") as f:
                    lock_data = json.load(f)
                hwnd = int(lock_data.get("hwnd", 0))
                if hwnd > 0:
                    ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        sys.exit(0)


if __name__ == "__main__":
    if "--setup" in sys.argv:
        run_first_time_setup()
        sys.exit(0)
    ensure_single_app_instance()

    from kronos_license import LicenseManager, show_activation_dialog
    lic_mgr = LicenseManager()
    lic_status = lic_mgr.check_status()

    root = tk.Tk()
    if not lic_status.get("is_valid", False):
        root.withdraw()
        # Chặn mở phần mềm khi chưa kích hoạt hoặc hết hạn! Hiển thị ngay cửa sổ nhập key
        activated = show_activation_dialog(root, lic_mgr, is_startup_block=True)
        if not activated:
            sys.exit(0)
        lic_status = lic_mgr.check_status(force_refresh=True)
        if not lic_status.get("is_valid", False):
            sys.exit(0)
        root.deiconify()

    app = KronosDesktopApp(root, lic_mgr=lic_mgr)
    root.mainloop()
