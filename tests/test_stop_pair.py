"""Test lệnh chờ 2 đầu BUY STOP + SELL STOP (08/12/2026): đặt cặp lệnh theo ô Mục 6, một bên khớp thì hủy bên kia,
lệnh khớp được bộ quản lý lệnh tay quản lý (không bị coi là lệnh bạn tự đặt SL). Toàn bộ mock, không MT5 thật."""
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import mt5_scalping_bot as b  # noqa: E402
from test_manual_be import _app, _pos  # noqa: E402


def _fake_mt5(orders=None, hist=None):
    return SimpleNamespace(
        POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1, TRADE_ACTION_PENDING=5, TRADE_ACTION_REMOVE=8,
        ORDER_TYPE_BUY_STOP=4, ORDER_TYPE_SELL_STOP=5, ORDER_TIME_GTC=0, ORDER_STATE_FILLED=4, ORDER_STATE_PARTIAL=3,
        symbol_select=lambda s, on: True,
        symbol_info=lambda s: SimpleNamespace(digits=2, trade_tick_size=0.001, trade_tick_value=0.1, volume_step=0.01,
                                              volume_min=0.01, trade_stops_level=0, point=0.001),
        symbol_info_tick=lambda s: SimpleNamespace(ask=4000.2, bid=4000.0),
        orders_get=lambda symbol: list((orders or {}).get(symbol, [])),
        TIMEFRAME_M5=5,
        copy_rates_from_pos=lambda s, tf, pos, n: [{"high": 4003.0, "low": 3998.5}] if (tf, pos, n) == (5, 1, 1) else None,
        history_orders_get=lambda ticket: (hist or {}).get(ticket),
        last_error=lambda: (1, "Success"))


CFG = {"on": True, "sl_usd": 5.0, "dist": 1.0, "lot": 0.01, "symbol": "XAUUSDm"}


class TestStopPairPlace(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(b, "mt5", _fake_mt5())
        p.start()
        self.addCleanup(p.stop)
        self.app = _app([])
        self.app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=111), ""),
                                                                (True, SimpleNamespace(order=222), "")])
        self.app._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, ""))

    def test_dat_dung_gia_sl_magic0(self):
        msg = self.app._ss_place("XAUUSD", CFG)
        reqs = [c.args[0] for c in self.app._sigcopy_send_pending.call_args_list]
        self.assertEqual([(r["type"], r["price"], r["sl"], r["tp"], r["magic"], r["volume"]) for r in reqs],
                         [(4, 4001.2, 3996.2, 0.0, 0, 0.01), (5, 3999.0, 4004.0, 0.0, 0, 0.01)])
        self.assertEqual(reqs[0]["comment"], "KR_SS")
        self.assertIn("đã đặt", msg)
        self.assertEqual(self.app._ss_pairs(), [{"sym": "XAUUSDm", "buy": 111, "sell": 222, "filled": False,
                                                "auto": False, "pk": "XAUUSD"}])
        mg = self.app._mm_managed_map()
        self.assertEqual(mg["111"]["sl"], 3996.2)
        self.assertEqual(mg["222"]["sl"], 4004.0)

    def test_tu_choi_khi_tat_hoac_khong_sl(self):
        self.assertIn("TẮT", self.app._ss_place("XAUUSD", dict(CFG, on=False)))
        self.assertIn("SL tự đặt", self.app._ss_place("XAUUSD", dict(CFG, sl_usd=0.0)))
        self.assertIn("lớn hơn 0", self.app._ss_place("XAUUSD", dict(CFG, dist=0.0)))
        self.app._sigcopy_send_pending.assert_not_called()

    def test_ben_thu_hai_loi_thi_huy_ben_dau(self):
        self.app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=111), ""),
                                                                (False, None, "10016 Invalid stops")])
        msg = self.app._ss_place("XAUUSD", CFG)
        self.assertIn("LỖI đặt SELL STOP", msg)
        self.assertIn("đã hủy BUY STOP #111", msg)
        self.assertEqual(self.app._send_mt5_order_with_retry.call_args.args[0], {"action": 8, "order": 111})
        self.assertEqual(self.app._ss_pairs(), [])
        self.assertNotIn("111", self.app._mm_managed_map())

    def test_theo_nen_truoc(self):
        msg = self.app._ss_place("XAUUSD", dict(CFG, mode="Nến M5", dist=0.0))
        reqs = [c.args[0] for c in self.app._sigcopy_send_pending.call_args_list]
        self.assertEqual([(r["price"], r["sl"]) for r in reqs], [(4003.0, 3998.0), (3998.5, 4003.5)])
        self.assertIn("theo nến M5 trước", msg)

    def test_theo_nen_co_dem(self):
        self.app._ss_place("XAUUSD", dict(CFG, mode="Nến M5", dist=0.5))
        reqs = [c.args[0] for c in self.app._sigcopy_send_pending.call_args_list]
        self.assertEqual([r["price"] for r in reqs], [4003.5, 3998.0])

    def test_gia_da_vuot_dinh_thi_buy_theo_gia_mo_nen_hien_tai(self):
        # Người dùng chọn 09/12: bên bị vượt đặt theo giá mở cửa nến hiện tại +/- khoảng cách, bên kia giữ đáy nến trước
        def _rates(s, tf, pos, n):
            return [{"high": 4003.0, "low": 3998.5, "open": 4003.3}] if pos == 0 else [{"high": 4003.0, "low": 3998.5}]
        with mock.patch.object(b.mt5, "symbol_info_tick", lambda s: SimpleNamespace(ask=4003.6, bid=4003.4)), \
                mock.patch.object(b.mt5, "copy_rates_from_pos", _rates):
            msg = self.app._ss_place("XAUUSD", dict(CFG, mode="Nến M5", dist=0.5))
        self.assertIn("giá mở nến hiện tại", msg)
        reqs = [c.args[0] for c in self.app._sigcopy_send_pending.call_args_list]
        self.assertEqual([r["price"] for r in reqs], [4003.8, 3998.0])

    def test_gia_vuot_ca_muc_gia_mo_thi_cach_gia_hien_tai(self):
        with mock.patch.object(b.mt5, "symbol_info_tick", lambda s: SimpleNamespace(ask=4003.4, bid=4003.2)):
            self.app._ss_place("XAUUSD", dict(CFG, mode="Nến M5", dist=0.0))  # không đọc được nến hiện tại
        reqs = [c.args[0] for c in self.app._sigcopy_send_pending.call_args_list]
        self.assertEqual([r["price"] for r in reqs], [4003.6, 3998.5])  # ask + spread 0.2; đáy nến trước

    def test_telegram_cu_phap(self):
        # Từ 08/12 tối: 'ss' dùng thông số Mục 8 (lệnh bot 2 đầu), Dầu không có Mục 8
        self.app._ss_now = mock.Mock(return_value="ok")
        self.assertEqual(self.app._ss_command("ss huy btc"), "ok")
        self.assertEqual(self.app._ss_now.call_args.args, ("BTCUSD", True))
        self.assertIn("Cú pháp", self.app._ss_command("ss abc"))
        self.app._ss_command("ss")
        self.assertEqual(self.app._ss_now.call_args.args, ("XAUUSD", False))
        self.assertIn("không có Mục 8", self.app._ss_command("ss dau"))
        self.assertEqual(self.app._ss_now.call_count, 2)

    def test_nut_muc_8_dung_thong_so_muc_8_va_huy_cap_cu(self):
        app = self.app
        app._ss_bot_cfg = mock.Mock(return_value=dict(CFG, mode="Giá hiện tại"))
        app._ss_magic = mock.Mock(return_value=b.KronosDesktopApp.SS_MAGIC)
        app._ss_list = [{"sym": "XAUUSDm", "buy": 11, "sell": 12, "filled": False, "auto": True, "pk": "XAUUSD"}]

        def _cancel(pk, cfg, auto_only=False):
            app._ss_list[0]["buy"] = app._ss_list[0]["sell"] = 0
            return "đã hủy"
        app._ss_cancel = mock.Mock(side_effect=_cancel)
        app._ss_place = mock.Mock(return_value="đã đặt")
        self.assertEqual(app._ss_now("XAUUSD"), "đã đặt")
        app._ss_cancel.assert_called_once()
        self.assertEqual(app._ss_place.call_args.kwargs, {"magic": b.KronosDesktopApp.SS_MAGIC, "auto": True})
        self.assertEqual(app._ss_place.call_args.args[1]["dist"], 1.0)


class TestStopPairTick(unittest.TestCase):
    def _run(self, orders, hist, positions):
        app = _app(positions)
        app._ss_list = [{"sym": "XAUUSDm", "buy": 111, "sell": 222, "filled": False}]
        app._cm_protected = mock.Mock(return_value=set())
        with mock.patch.object(b, "mt5", _fake_mt5({"XAUUSDm": orders}, hist)):
            app._ss_tick()
        return app

    def test_mot_ben_khop_thi_huy_ben_kia(self):
        app = self._run([SimpleNamespace(ticket=222)], {}, [_pos(111, sl=3996.2, tp=0.0)])
        c = app._dispatch_pos_action_async.call_args
        self.assertEqual(c.args[0], ("SS_RM", 222))
        self.assertEqual(c.args[2], {"action": 8, "order": 222})
        self.assertEqual(app._ss_list, [{"sym": "XAUUSDm", "buy": 0, "sell": 222, "filled": True}])
        # giây sau: lệnh chờ đã hủy xong -> bỏ cặp, không báo "bị hủy trên MT5"
        app.log.reset_mock()
        with mock.patch.object(b, "mt5", _fake_mt5({"XAUUSDm": []}, {222: [SimpleNamespace(state=2)]})):
            app._ss_tick()
        self.assertEqual(app._ss_list, [])
        app.log.assert_not_called()

    def test_ban_tu_huy_1_ben_thi_giu_ben_kia(self):
        app = self._run([SimpleNamespace(ticket=222)], {111: [SimpleNamespace(state=2)]}, [])
        app._dispatch_pos_action_async.assert_not_called()
        self.assertEqual(app._ss_list, [{"sym": "XAUUSDm", "buy": 0, "sell": 222, "filled": False}])

    def test_chua_ro_trang_thai_thi_cho(self):
        app = self._run([SimpleNamespace(ticket=222)], {}, [])
        app._dispatch_pos_action_async.assert_not_called()
        self.assertEqual(app._ss_list[0]["buy"], 111)


class TestStopPairManaged(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(b, "mt5", SimpleNamespace(
            POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1,
            symbol_info=lambda s: SimpleNamespace(digits=2, trade_tick_size=0.001, trade_tick_value=0.1)))
        p.start()
        self.addCleanup(p.stop)

    def test_lenh_khop_duoc_quan_ly_va_ban_ghi_cho_khong_bi_xoa(self):
        app = _app([_pos(111, price_open=4001.2, price_current=4005.0, sl=3996.2, tp=0.0)])
        app._ss_list = [{"sym": "XAUUSDm", "buy": 0, "sell": 222, "filled": True}]
        mg = app._mm_managed_map()
        mg["111"] = {"sym": "XAUUSDm", "sl": 3996.2, "tp": 0.0, "pend": []}
        mg["222"] = {"sym": "XAUUSDm", "sl": 4004.0, "tp": 0.0, "pend": []}
        rows = app._manual_be_step("XAUUSDm", 3.0, 0.2, act=True, sl_usd=5.0, trig_price=True, own_only=True)
        self.assertNotIn("bot không đụng", rows[0]["status"])
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[0], ("MANUAL_BE", 111))
        self.assertIn("222", app._mm_managed_map())  # lệnh chờ chưa khớp: giữ bản ghi


if __name__ == "__main__":
    unittest.main()
