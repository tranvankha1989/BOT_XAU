"""Chế độ LỆNH ẢO (01/12/2026): PaperBroker bọc MT5 thật. Toàn bộ mock, không MT5 thật."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b
from trading_modules.paper_broker import PaperBroker, is_paper_ticket, TICKET_BASE

PM = 920260501  # magic ảo của 20260501


def real_mt5(bid=3600.0, ask=3600.2, positions=(), deals=()):
    tick = types.SimpleNamespace(bid=bid, ask=ask, time=1_700_000_000, time_msc=1_700_000_000_000)
    return types.SimpleNamespace(
        TRADE_ACTION_DEAL=1, TRADE_ACTION_SLTP=6, ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1, POSITION_TYPE_BUY=0,
        POSITION_TYPE_SELL=1, DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_REASON_EXPERT=3, DEAL_REASON_SL=4, DEAL_REASON_TP=5,
        COPY_TICKS_ALL=-1, TRADE_RETCODE_DONE=10009,
        symbol_info_tick=mock.Mock(return_value=tick),
        symbol_info=mock.Mock(return_value=types.SimpleNamespace(trade_contract_size=100.0, digits=2)),
        order_send=mock.Mock(return_value=types.SimpleNamespace(retcode=10009, order=1)),
        order_check=mock.Mock(return_value=types.SimpleNamespace(retcode=0)),
        positions_get=mock.Mock(return_value=tuple(positions)),
        history_deals_get=mock.Mock(return_value=tuple(deals)),
        history_orders_get=mock.Mock(return_value=()),
        copy_ticks_from=mock.Mock(return_value=None),
        last_error=mock.Mock(return_value=(1, "ok")),
    )


def open_req(magic=PM, typ=0, sl=3590.0, tp=3620.0):
    return {"action": 1, "symbol": "XAUUSDm", "volume": 0.01, "type": typ, "price": 3600.2, "sl": sl, "tp": tp,
            "magic": magic, "comment": "KR test"}


class TestPaperBroker(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.real = real_mt5()
        self.pb = PaperBroker(self.real, os.path.join(self.dir, "paper.json"))
        self.pb.paper_magics.add(PM)

    def test_lenh_that_chuyen_thang_sang_mt5(self):
        res = self.pb.order_send(open_req(magic=20260501))
        self.real.order_send.assert_called_once()
        self.assertEqual(res.order, 1)
        self.pb.order_send({"action": 1, "position": 880450669, "volume": 0.01, "type": 1, "magic": PM})  # đóng lệnh THẬT
        self.assertEqual(self.real.order_send.call_count, 2)
        self.assertEqual(self.pb.TRADE_ACTION_DEAL, 1)  # hằng số đọc từ MT5 thật

    def test_mo_lenh_ao_khong_gui_mt5(self):
        res = self.pb.order_send(open_req())
        self.real.order_send.assert_not_called()
        self.assertEqual(res.retcode, 10009)
        self.assertTrue(is_paper_ticket(res.order))
        self.assertEqual(res.price, 3600.2)  # BUY khớp giá Ask thật
        pos = self.pb.positions_get(symbol="XAUUSDm")
        self.assertEqual([p.ticket for p in pos], [res.order])
        self.assertEqual(self.pb.positions_get(ticket=res.order)[0].magic, PM)
        self.real.positions_get.assert_called_once()  # tra theo ticket ảo không gọi MT5 thật

    def test_sua_sl_va_dong_lenh_ao(self):
        t = self.pb.order_send(open_req()).order
        r = self.pb.order_send({"action": 6, "position": t, "sl": 3600.5, "tp": 3620.0})
        self.assertEqual(r.retcode, 10016)  # SL BUY cao hơn Bid -> sai như MT5 thật
        r = self.pb.order_send({"action": 6, "position": t, "sl": 3599.0, "tp": 3620.0})
        self.assertEqual(r.retcode, 10009)
        self.assertEqual(self.pb.positions_get(ticket=t)[0].sl, 3599.0)
        self.real.symbol_info_tick.return_value = types.SimpleNamespace(bid=3605.0, ask=3605.2, time=1_700_000_100,
                                                                       time_msc=1_700_000_100_000)
        r = self.pb.order_send({"action": 1, "position": t, "volume": 0.01, "type": 1, "comment": "KR_BE"})
        self.assertEqual(r.retcode, 10009)
        self.assertEqual(self.pb.positions_get(symbol="XAUUSDm"), ())
        out = [d for d in self.pb.history_deals_get(position=t) if d.entry == 1]
        self.assertAlmostEqual(out[0].profit, 4.8)  # (3605.0 - 3600.2) x 0.01 x 100
        self.assertEqual(out[0].comment, "KR_BE")
        self.real.order_send.assert_not_called()

    def test_cham_sl_theo_tick_that(self):
        t = self.pb.order_send(open_req(sl=3590.0, tp=3620.0)).order
        ticks = np.array([(1_700_000_050_000, 3595.0, 3595.2), (1_700_000_060_000, 3589.9, 3590.1),
                          (1_700_000_070_000, 3625.0, 3625.2)], dtype=[("time_msc", "i8"), ("bid", "f8"), ("ask", "f8")])
        self.real.copy_ticks_from.return_value = ticks
        closed = self.pb.process()
        self.assertEqual(closed[0][:3], (t, "sl", 3589.9))
        d = [x for x in self.pb.deals if x.entry == 1][0]
        self.assertEqual((d.reason, d.comment), (4, "[sl 3589.90]"))

    def test_luu_va_nap_lai(self):
        t = self.pb.order_send(open_req()).order
        pb2 = PaperBroker(real_mt5(), os.path.join(self.dir, "paper.json"))
        self.assertEqual([p.ticket for p in pb2.positions], [t])
        self.assertGreater(pb2._new_id(), t)

    def test_lich_su_gop_that_va_ao(self):
        real_deal = types.SimpleNamespace(ticket=5, position_id=6, time=1_700_000_000, entry=0, magic=20260501)
        self.real.history_deals_get.return_value = (real_deal,)
        self.pb.order_send(open_req())
        from datetime import datetime
        res = self.pb.history_deals_get(datetime.fromtimestamp(1_699_990_000), datetime.fromtimestamp(1_700_010_000))
        self.assertEqual(len(res), 2)
        self.real.positions_get.return_value = None
        self.real.last_error.return_value = (-10004, "No IPC")
        self.assertIsNone(self.pb.positions_get(symbol="XAUUSDm"))  # lỗi MT5 thật vẫn trả None như cũ


class TestPaperInApp(unittest.TestCase):
    def app(self, paper=False):
        app = object.__new__(b.KronosDesktopApp)
        app.active_profile_key = "XAUUSD"
        app._get_profile_cfg = mock.Mock(return_value={"magic_number": "20260501", "paper_trade": paper})
        app._paper = PaperBroker(real_mt5(), None)
        return app

    def test_magic_ao_khi_bat(self):
        a = self.app(False)
        self.assertEqual(a._get_profile_magic_number("XAUUSD"), 20260501)
        self.assertEqual(a._paper.paper_magics, set())
        a = self.app(True)
        self.assertEqual(a._get_profile_magic_number("XAUUSD"), PM)
        self.assertEqual(a._paper.paper_magics, {PM})

    def test_bot_quan_ly_ca_lenh_that_va_ao(self):
        a = self.app(True)
        ps = [types.SimpleNamespace(ticket=1, magic=20260501), types.SimpleNamespace(ticket=TICKET_BASE + 1, magic=PM),
              types.SimpleNamespace(ticket=2, magic=0)]
        a._positions_get_checked = mock.Mock(return_value=ps)
        with mock.patch.object(b, "MT5_AVAILABLE", True):
            got = a._get_bot_positions("XAUUSDm", "XAUUSD")
        self.assertEqual([p.ticket for p in got], [1, TICKET_BASE + 1])

    def test_mac_dinh_tat_va_rieng_may(self):
        self.assertFalse(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"]["paper_trade"])
        self.assertFalse(b.DEFAULT_PROFILE_SETTINGS["BTCUSD"]["paper_trade"])
        self.assertIn("paper_trade", b.KronosDesktopApp.MACHINE_LOCAL_KEYS)
        self.assertIn("paper_trade", b.KronosDesktopApp.SETTINGS_SECTION_MAP[1][1])
        self.assertIn("paper_trade", b.PARAM_HELP_GUIDE)


if __name__ == "__main__":
    unittest.main()
