"""Cách vào lệnh 'Buy Sell 2 đầu' (08/12/2026): lệnh chờ ảo trong PaperBroker, bot tự đặt cặp mỗi nến đóng
(A1: hủy cặp cũ chưa khớp rồi đặt lại; B1: đang có lệnh 2 đầu thì chờ), không chạy AI. Toàn bộ mock, không MT5 thật."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import mt5_scalping_bot as b  # noqa: E402
from trading_modules.paper_broker import PaperBroker, is_paper_ticket  # noqa: E402
from test_manual_be import _app, _pos  # noqa: E402
from test_paper_broker import real_mt5  # noqa: E402

VM = 920261208  # magic ảo của SS_MAGIC 20261208


def pend_req(typ=4, price=3601.0, sl=3596.0, magic=VM):
    return {"action": 5, "symbol": "XAUUSDm", "volume": 0.01, "type": typ, "price": price, "sl": sl, "tp": 0.0,
            "magic": magic, "comment": "KR_SS"}


def ticks(*rows):
    return np.array(list(rows), dtype=[("time_msc", "i8"), ("bid", "f8"), ("ask", "f8")])


class TestPaperPending(unittest.TestCase):
    def setUp(self):
        self.real = real_mt5()
        self.real.TRADE_ACTION_PENDING, self.real.TRADE_ACTION_REMOVE = 5, 8
        self.real.orders_get = mock.Mock(return_value=())
        self.pb = PaperBroker(self.real, os.path.join(tempfile.mkdtemp(), "paper.json"))
        self.pb.paper_magics.add(VM)

    def test_dat_lenh_cho_ao_va_orders_get(self):
        res = self.pb.order_send(pend_req())
        self.real.order_send.assert_not_called()
        self.assertTrue(is_paper_ticket(res.order))
        self.assertEqual([o.ticket for o in self.pb.orders_get(symbol="XAUUSDm")], [res.order])
        self.assertEqual(self.pb.positions_get(symbol="XAUUSDm"), ())
        # BUY STOP dưới giá hiện tại: sai giá
        self.assertEqual(self.pb.order_send(pend_req(price=3599.0, sl=3590.0)).retcode, 10015)
        # lệnh chờ magic thật: gửi MT5 thật
        self.pb.order_send(pend_req(magic=20261208))
        self.real.order_send.assert_called_once()

    def test_khop_khi_gia_cham_thanh_lenh_dang_chay(self):
        t = self.pb.order_send(pend_req()).order
        self.real.copy_ticks_from = mock.Mock(return_value=ticks((1_700_000_001_000, 3600.5, 3600.7),
                                                                 (1_700_000_002_000, 3600.9, 3601.1)))
        out = self.pb.process()
        self.assertEqual(out, [(t, "fill", 3601.1, 0.0)])
        self.assertEqual(self.pb.orders_get(symbol="XAUUSDm"), ())
        pos = self.pb.positions_get(symbol="XAUUSDm")
        self.assertEqual((pos[0].ticket, pos[0].magic, pos[0].sl, pos[0].price_open), (t, VM, 3596.0, 3601.1))
        self.assertEqual(self.pb.history_orders_get(ticket=t)[0].state, 4)

    def test_huy_lenh_cho_ao(self):
        t = self.pb.order_send(pend_req(typ=5, price=3599.0, sl=3604.0)).order
        res = self.pb.order_send({"action": 8, "order": t})
        self.assertEqual(res.retcode, 10009)
        self.real.order_send.assert_not_called()
        self.assertEqual(self.pb.orders_get(symbol="XAUUSDm"), ())
        self.assertEqual(self.pb.history_orders_get(ticket=t)[0].state, 2)


CFG = {"on": True, "sl_usd": 5.0, "dist": 0.0, "lot": 0.01, "symbol": "XAUUSDm", "mode": "Nến M5"}


class TestSsAutoStep(unittest.TestCase):
    def _app(self, positions=(), rates_time=1000):
        app = _app(list(positions))
        app.profile_ctx = {"XAUUSD": {}}
        self.pcfg = {"symbol": "XAUUSDm", "ssb_mode": "Nến M5", "ssb_dist": "0", "ssb_lot": "0.01", "ssb_sl_usd": "5"}
        app._get_profile_cfg = mock.Mock(side_effect=lambda pk=None: self.pcfg)
        app._ss_place = mock.Mock(return_value="đã đặt")
        app._ss_cancel = mock.Mock(return_value="đã hủy")
        app._paper_on = mock.Mock(return_value=True)
        self.fake = types.SimpleNamespace(TIMEFRAME_M5=5, copy_rates_from_pos=mock.Mock(
            return_value=[{"time": rates_time, "high": 1.0, "low": 0.5}]))
        return app

    def _step(self, app):
        with mock.patch.object(b, "mt5", self.fake):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")

    def test_nen_moi_dat_cap_magic_ao_va_khong_dat_lai_cung_nen(self):
        app = self._app()
        self._step(app)
        app._ss_place.assert_called_once()
        self.assertEqual(app._ss_place.call_args.kwargs, {"magic": VM, "auto": True})
        self._step(app)
        app._ss_place.assert_called_once()

    def test_b1_dang_co_lenh_2_dau_thi_cho(self):
        app = self._app([_pos(5, magic=VM)])
        self._step(app)
        app._ss_place.assert_not_called()

    def test_a1_huy_cap_cu_roi_dat_lai(self):
        app = self._app()
        app._ss_list = [{"sym": "XAUUSDm", "buy": 11, "sell": 12, "filled": False, "auto": True, "pk": "XAUUSD"}]

        def _cancel(pk, cfg, auto_only=False):
            app._ss_list[0]["buy"] = app._ss_list[0]["sell"] = 0
            return "đã hủy"
        app._ss_cancel = mock.Mock(side_effect=_cancel)
        self._step(app)
        self.assertTrue(app._ss_cancel.call_args.kwargs["auto_only"])
        app._ss_place.assert_called_once()

    def test_huy_khong_duoc_thi_khong_dat_them(self):
        app = self._app()
        app._ss_list = [{"sym": "XAUUSDm", "buy": 11, "sell": 12, "filled": False, "auto": True, "pk": "XAUUSD"}]
        self._step(app)
        app._ss_place.assert_not_called()

    def test_sl_bang_0_thi_bao_khong_dat(self):
        app = self._app()
        self.pcfg["ssb_sl_usd"] = "0"
        self._step(app)
        app._ss_place.assert_not_called()
        self.assertIn("Mục 8", app.log.call_args.args[0])

    def test_dung_thong_so_muc_8(self):
        app = self._app()
        self.pcfg.update(ssb_mode="Nến M1", ssb_dist="0.3", ssb_lot="0.02")
        self.fake.TIMEFRAME_M1 = 1
        self._step(app)
        cfg = app._ss_place.call_args.args[1]
        self.assertEqual((cfg["mode"], cfg["dist"], cfg["lot"], cfg["sl_usd"], cfg["symbol"]), ("Nến M1", 0.3, 0.02, 5.0, "XAUUSDm"))
        self.assertEqual(self.fake.copy_rates_from_pos.call_args.args[1], 1)

    def test_khong_dat_duoc_thi_ghi_nhat_ky(self):
        app = self._app()
        app._ss_place = mock.Mock(return_value="Lệnh chờ 2 đầu Vàng [BOT]: ô 'Khoảng cách' phải lớn hơn 0")
        self._step(app)
        self.assertIn("Khoảng cách", app.log.call_args.args[0])

    def test_doi_thong_so_muc_8_ap_dung_ngay(self):
        app = self._app()
        self._step(app)
        app._ss_place.assert_called_once()
        app._ss_list = [{"sym": "XAUUSDm", "buy": 11, "sell": 12, "filled": False, "auto": True, "pk": "XAUUSD"}]

        def _cancel(pk, cfg, auto_only=False):
            app._ss_list[0]["buy"] = app._ss_list[0]["sell"] = 0
            return "đã hủy"
        app._ss_cancel = mock.Mock(side_effect=_cancel)
        self._step(app)  # cùng nến, thông số chưa đổi -> không làm gì
        app._ss_cancel.assert_not_called()
        self.pcfg["ssb_dist"] = "2"
        self._step(app)  # vừa đổi: chờ thông số đứng yên 3 giây (đang gõ dở) -> chưa làm gì
        app._ss_cancel.assert_not_called()
        app.profile_ctx["XAUUSD"]["_ss_sig_since"] -= 3.5
        self._step(app)  # đứng yên đủ 3 giây -> hủy cặp cũ, đặt lại theo thông số mới
        app._ss_cancel.assert_called_once()
        self.assertEqual(app._ss_place.call_count, 2)
        self.assertEqual(app._ss_place.call_args.args[1]["dist"], 2.0)


class TestSsModeConfig(unittest.TestCase):
    def test_mac_dinh_va_muc_1(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["trade_method"], "Phân tích AI")
        self.assertIn("trade_method", b.KronosDesktopApp.SETTINGS_SECTION_MAP[1][1])
        self.assertIn("trade_method", b.PARAM_HELP_GUIDE)

    def test_khong_chay_ai_khi_che_do_2_dau(self):
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        app._get_profile_cfg = mock.Mock(return_value={"trade_method": "Buy Sell 2 đầu"})
        self.assertFalse(app.enqueue_ai_scan(profile_key="XAUUSD", reason="AUTO_CANDLE"))

    def test_mo_app_che_do_2_dau_khong_dung_o_95(self):
        """Lỗi v1.3.93: màn hình chờ chỉ đóng khi AI phân tích xong lần đầu -> chế độ 2 đầu (không AI) đứng 95%."""
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        app._get_profile_cfg = mock.Mock(return_value={"trade_method": "Buy Sell 2 đầu"})
        app._is_initial_loading = True
        app._ui_after = mock.Mock()
        self.assertFalse(app.enqueue_ai_scan(profile_key="XAUUSD", reason="AUTO_CANDLE"))
        self.assertEqual(app._ui_after.call_args.args, (0, app._finish_startup_loading))

    def test_man_hinh_cho_tu_dong_sau_3_phut(self):
        app = _app([])
        app._is_initial_loading = True
        app.loading_overlay = mock.Mock()
        app._finish_startup_loading = mock.Mock()
        app._loading_t0 = b.time.monotonic() - 181.0
        app._animate_startup_loader()
        app._finish_startup_loading.assert_called_once()

    def test_lenh_2_dau_duoc_quan_ly_nhu_lenh_tay(self):
        fake = types.SimpleNamespace(POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1, symbol_info=lambda s: types.SimpleNamespace(
            digits=2, trade_tick_size=0.001, trade_tick_value=0.1))
        app = _app([_pos(7, magic=VM, price_current=3804.0), _pos(8, magic=20260501, price_current=3804.0),
                    _pos(9, magic=0, price_current=3804.0)])
        with mock.patch.object(b, "mt5", fake):
            rows = app._manual_be_step("XAUUSDm", 3.0, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                       st_key="XAUUSDm|ss", kind="ss")
            self.assertEqual([r["ticket"] for r in rows], [7])
            # lệnh tay (Magic 0) dùng trạng thái riêng, không lẫn lệnh bot 2 đầu
            rows_m = app._manual_be_step("XAUUSDm", 3.0, 0.2, act=True, trig_price=True)
        self.assertEqual([r["ticket"] for r in rows_m], [9])

    def test_lenh_dang_chay_giu_thong_so_cu(self):
        app = _app([])
        live = {"be_price": 3.0, "be_plus": 0.2, "sl_usd": 5.0, "tp_usd": 0.0, "trail_usd": 0.0}
        app._ss_bot_cfg = mock.Mock(side_effect=lambda pk: dict(live))
        c1 = app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss")
        app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss", rows=[{"ticket": 7}], used=c1)  # có lệnh -> chụp
        live["be_price"] = 9.0  # người dùng sửa Mục 8 khi lệnh đang chạy
        self.assertEqual(app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss")["be_price"], 3.0)
        app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss", rows=None, used=c1)  # đọc lỗi -> giữ bản chụp
        self.assertEqual(app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss")["be_price"], 3.0)
        app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss", rows=[], used=c1)  # hết lệnh -> dùng thông số mới
        self.assertEqual(app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss")["be_price"], 9.0)

    def test_dang_co_lenh_2_dau_thi_nut_khong_mo_them(self):
        app = _app([_pos(7, magic=VM)])
        app._ss_bot_cfg = mock.Mock(return_value={"symbol": "XAUUSDm", "lot": 0.01, "sl_usd": 5.0, "dist": 1.0, "mode": "Giá hiện tại"})
        app._ss_place = mock.Mock(return_value="đã đặt")
        self.assertIn("đang có lệnh 2 đầu chạy", app._ss_now("XAUUSD"))
        app._ss_place.assert_not_called()

    def test_muc_8_mac_dinh_va_luat_o_so(self):
        from trading_modules import param_rules
        for pk, be in (("XAUUSD", "3"), ("BTCUSD", "100")):
            d = b.DEFAULT_PROFILE_SETTINGS[pk]
            self.assertEqual((d["ssb_mode"], d["ssb_sl_usd"], d["ssb_be_price"]), ("Nến M5", "5", be))
        keys = b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1]
        for k in keys:
            self.assertIn(k, b.PARAM_HELP_GUIDE)
            if k != "ssb_mode":
                self.assertIn(k, param_rules.NUMERIC_RULES)


if __name__ == "__main__":
    unittest.main()
