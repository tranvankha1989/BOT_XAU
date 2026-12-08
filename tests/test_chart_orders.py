"""Biểu đồ lệnh (01/12/2026): bỏ dự báo AI, vẽ lệnh TAY/SIGNAL/lệnh chờ; lệnh đã đóng không vẽ. Toàn bộ mock, không MT5 thật."""
import os
import sys
import types
import unittest
from unittest import mock

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b

BOT_MAGIC = 123456
SYM = "XAUUSDm"


def fake_mt5(positions=(), orders=(), deals=()):
    return types.SimpleNamespace(
        POSITION_TYPE_BUY=0, DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_ENTRY_OUT_BY=3, DEAL_TYPE_BUY=0,
        orders_get=mock.Mock(return_value=list(orders)), history_deals_get=mock.Mock(return_value=list(deals)),
        last_error=mock.Mock(return_value=(1, "ok")),
        symbol_info=mock.Mock(return_value=types.SimpleNamespace(trade_contract_size=100.0, digits=2)),
    )


def make_app(positions=()):
    app = object.__new__(b.KronosDesktopApp)
    fig = Figure()
    app.__dict__.update(
        _mt5_lock=mock.MagicMock(), _write_file_log=mock.Mock(), active_profile_key="XAUUSD",
        _get_profile_magic_number=mock.Mock(return_value=BOT_MAGIC),
        _positions_get_checked=mock.Mock(return_value=list(positions)),
        _get_symbol_tolerances=mock.Mock(return_value={"eps_equal": 0.05, "min_stop_dist": 0.1}),
        _manual_mgr_cfg=mock.Mock(return_value=(True, 1.0, 0.2, 0.0, 0.0, "")),
        _sigcopy_snap={"be_mode": "tp1"}, _pos_text_artists=[], ax=fig.add_subplot(111),
    )
    return app


def pos(ticket, magic, typ=0, open_p=3620.0, sl=3610.0, tp=3640.0, profit=1.5, comment=""):
    return types.SimpleNamespace(ticket=ticket, magic=magic, type=typ, volume=0.01, price_open=open_p, sl=sl, tp=tp,
                                 profit=profit, comment=comment, price_current=open_p + 0.5)


def deal(pid, entry, magic, t, price, profit=0.0, typ=0):
    return types.SimpleNamespace(position_id=pid, entry=entry, magic=magic, time=t, price=price, profit=profit,
                                 commission=0.0, swap=0.0, fee=0.0, symbol=SYM, type=typ)


class TestChartOrders(unittest.TestCase):
    def test_nguon_lenh_theo_magic(self):
        app = make_app()
        self.assertEqual([app._chart_src_of_magic(m) for m in (0, b.KronosDesktopApp.SIGCOPY_MAGIC, BOT_MAGIC, 999)],
                         ["TAY", "SIGNAL", "BOT", ""])

    def test_ve_lenh_tay_signal_lenh_cho(self):
        cm = b.KronosDesktopApp.SIGCOPY_MAGIC
        p_tay = pos(11, 0)
        p_sig = pos(12, cm, tp=3630.0, comment="KRCP 3630")
        p_bot = pos(13, BOT_MAGIC)
        order = types.SimpleNamespace(ticket=21, magic=cm, type=2, volume_current=0.01, price_open=3617.0, sl=3607.0, tp=3630.0)
        order2 = types.SimpleNamespace(ticket=22, magic=cm, type=2, volume_current=0.01, price_open=3615.0, sl=3607.0, tp=3635.0)
        deals = [deal(5, 0, 0, 1_700_000_060, 3620.0), deal(5, 1, 0, 1_700_000_180, 3622.0, profit=2.0)]
        app = make_app([p_tay, p_sig, p_bot])
        hist = pd.DataFrame({"timestamps": pd.to_datetime([1_700_000_000 + 60 * i for i in range(10)], unit="s"),
                             "open": 3620.0, "high": 3621.0, "low": 3619.0, "close": 3620.5})
        with mock.patch.object(b, "mt5", fake_mt5(orders=[order, order2], deals=deals)):
            app._draw_chart_extra_orders(SYM, hist, "M1", 0.0, 10.0, 1)
        texts = [t.get_text() for t in app.ax.texts]
        joined = "\n".join(texts)
        self.assertIn("TAY #11 BUY 0.01 vào 3620.00", joined)
        self.assertIn("SIGNAL #12 BUY", joined)
        self.assertNotIn("#13", joined)  # lệnh BOT đang mở đã vẽ ở phần cũ
        self.assertIn("SIGNAL lệnh chờ #21 BUY LIMIT", joined)
        self.assertIn("SIGNAL 2 lệnh SL lệnh chờ 3607.00", joined)  # SL trùng của 2 lệnh chờ gộp 1 nhãn
        self.assertIn("TAY #11 dời BE khi tới 3621.00", joined)    # Vàng kích hoạt theo GIÁ (04/12): lãi 1 giá
        self.assertNotIn("SIGNAL #12 dời BE", joined)              # dời BE tại TP1 = đúng TP của lệnh -> không vẽ trùng
        self.assertNotIn("đóng", joined)                           # lệnh đã đóng KHÔNG vẽ (xem tab Lịch sử)
        self.assertEqual(app.ax.lines and [l for l in app.ax.lines if l.get_marker() in ("^", "v", "x")], [])
        self.assertIsNotNone(app._chart_extra_sig_drawn)
        self.assertIn(11, app._chart_extra_entry_lbls)

    def test_ve_lenh_bot_2_dau_dang_chay(self):
        ss = b.KronosDesktopApp.SS_MAGIC
        app = make_app([pos(31, ss, tp=0.0)])
        app._ss_mgr_cfg = mock.Mock(return_value={"be_price": 3.0})
        hist = pd.DataFrame({"timestamps": pd.to_datetime([1_700_000_000 + 60 * i for i in range(10)], unit="s"),
                             "open": 3620.0, "high": 3621.0, "low": 3619.0, "close": 3620.5})
        with mock.patch.object(b, "mt5", fake_mt5()):
            app._draw_chart_extra_orders(SYM, hist, "M1", 0.0, 10.0, 1)
        joined = "\n".join(t.get_text() for t in app.ax.texts)
        self.assertIn("BOT #31 BUY 0.01 vào 3620.00", joined)
        self.assertIn("dời BE khi tới 3623.00", joined)

    def test_mac_dinh_tat_du_bao_ai(self):
        with open(b.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("self.show_ai_chart_overlay = False", src)


if __name__ == "__main__":
    unittest.main()
