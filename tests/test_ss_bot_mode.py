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
from test_manual_be import _app, _pos, _vars as test_manual_be_vars  # noqa: E402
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
        self.real.TRADE_ACTION_PENDING, self.real.TRADE_ACTION_MODIFY, self.real.TRADE_ACTION_REMOVE = 5, 7, 8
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

    def test_keo_gia_lenh_cho_ao_modify(self):
        t = self.pb.order_send(pend_req(typ=4, price=3602.0, sl=0.0)).order
        # Sửa giá BUY STOP thấp xuống bám sát Ask (3600.2) + cập nhật TP
        res = self.pb.order_send({"action": 7, "order": t, "symbol": "XAUUSDm", "price": 3601.5, "sl": 0.0, "tp": 3616.5})
        self.assertEqual(res.retcode, 10009)
        o = self.pb.orders_get(symbol="XAUUSDm")[0]
        self.assertEqual((o.price_open, o.sl, o.tp), (3601.5, 0.0, 3616.5))
        # Giá BUY STOP thấp hơn Ask (3600.2) -> từ chối 10015
        bad = self.pb.order_send({"action": 7, "order": t, "symbol": "XAUUSDm", "price": 3599.5, "sl": 0.0, "tp": 3614.5})
        self.assertEqual(bad.retcode, 10015)
        self.assertEqual(self.pb.orders_get(symbol="XAUUSDm")[0].price_open, 3601.5)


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
        for pk, dist, pstep, slp, trp, tpp, be in (
            ("XAUUSD", "1.5", "0.2", "0.55", "0.35", "15.0", "3"),
            ("BTCUSD", "150", "20", "55", "35", "1500", "100"),
        ):
            d = b.DEFAULT_PROFILE_SETTINGS[pk]
            self.assertEqual(
                (d["ssb_mode"], d["ssb_dist"], d["ssb_pend_step"], d["ssb_sl_price"],
                 d["ssb_trail_price"], d["ssb_tp_price"], d["ssb_cooldown_sec"], d["ssb_sl_usd"], d["ssb_be_price"]),
                ("Bám giá liên tục (Siêu Scalp)", dist, pstep, slp, trp, tpp, "3", "5", be),
            )
        keys = b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1]
        for k in keys:
            self.assertIn(k, b.PARAM_HELP_GUIDE)
            if k not in ("ssb_mode", "ssb_trail_be_spread", "ssb_pend_candle", "ssb_reverse", "ssb_bar_reset", "ssb_recover", "ssb_trail_from_tp", "ssb_wait_bar", "ssb_slip_guard", "ssb_near_be", "ssb_half_1r", "ssb_split2"):  # ô tích không có luật ô số
                self.assertIn(k, param_rules.NUMERIC_RULES)


class TestSieuScalp2Dau(unittest.TestCase):
    """Kiểm thử toàn bộ cơ chế 'Bám giá liên tục (Siêu Scalp)' nâng cấp theo video EA Siêu Scalp 2 đầu."""

    def _fake_scalp_mt5(self, bid=4194.14, ask=4194.38, tick_time=1_700_000_020, orders=()):
        return types.SimpleNamespace(
            POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1,
            TRADE_ACTION_PENDING=5, TRADE_ACTION_SLTP=6, TRADE_ACTION_MODIFY=7, TRADE_ACTION_REMOVE=8,
            ORDER_TYPE_BUY_STOP=4, ORDER_TYPE_SELL_STOP=5, ORDER_TIME_GTC=0,
            ORDER_STATE_FILLED=4, ORDER_STATE_PARTIAL=3,
            symbol_select=lambda s, on: True,
            symbol_info=lambda s: types.SimpleNamespace(
                digits=2, trade_tick_size=0.01, trade_tick_value=1.0,
                volume_step=0.01, volume_min=0.01, trade_stops_level=0, point=0.01
            ),
            symbol_info_tick=lambda s: types.SimpleNamespace(ask=ask, bid=bid, time=tick_time),
            orders_get=lambda symbol=None: list(orders),
            history_orders_get=lambda ticket=None: None,
            last_error=lambda: (1, "Success"),
        )

    def test_dat_cap_sieu_scalp_sl0_tp15_va_chan_spread_cao(self):
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[
            (True, types.SimpleNamespace(order=501), ""),
            (True, types.SimpleNamespace(order=502), ""),
        ])
        cfg = {
            "on": True, "symbol": "XAUUSDm", "mode": b.KronosDesktopApp.SS_MODE_SCALP,
            "dist": 1.5, "pend_step": 0.2, "lot": 0.01, "sl_price": 0.55,
            "trail_price": 0.35, "tp_price": 15.0, "cooldown_sec": 3.0, "max_spread": 0.35,
            "sl_usd": 5.0,
        }
        # Spread = 0.60 > max_spread 0.35 khi auto=True -> tạm hoãn chưa đặt
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=4194.00, ask=4194.60)):
            msg_sp = app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        self.assertIn("spread hiện tại", msg_sp)
        app._sigcopy_send_pending.assert_not_called()

        # Spread bình thường (0.24 <= 0.35) -> đặt BUY STOP = Ask + 1.5, SELL STOP = Bid - 1.5, TP = ±15.0
        # SL gắn sẵn trên lệnh chờ (16/12/2026) = giá chờ ∓ 0.55
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=4194.14, ask=4194.38)):
            msg = app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        self.assertIn("đã đặt", msg)
        reqs = [c.args[0] for c in app._sigcopy_send_pending.call_args_list]
        self.assertEqual(
            [(r["type"], r["price"], r["sl"], r["tp"], r["magic"]) for r in reqs],
            [(4, 4195.88, 4195.33, 4210.88, VM), (5, 4192.64, 4193.19, 4177.64, VM)],
        )
        self.assertTrue(app._ss_pairs()[0].get("scalp"))

    def test_keo_lenh_cho_1_chieu_bam_gia(self):
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, ""))
        app._ss_list = [{"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}]

        # Ban đầu BUY STOP = 4195.88, SELL STOP = 4192.64. Giá giảm xuống Ask=4193.80, Bid=4193.60:
        # Ask + 1.5 = 4195.30 (thấp hơn 4195.88 tới 0.58 >= 0.2) -> kéo BUY STOP xuống 4195.30 (TP 4210.30).
        # Bid - 1.5 = 4192.10 (thấp hơn 4192.64) -> SELL STOP KHÔNG ĐƯỢC kéo xuống!
        o_buy = types.SimpleNamespace(ticket=501, price_open=4195.88, sl=0.0, tp=4210.88)
        o_sell = types.SimpleNamespace(ticket=502, price_open=4192.64, sl=0.0, tp=4177.64)
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=4193.60, ask=4193.80, orders=[o_buy, o_sell])):
            app._ss_trail_pending_pair(app._ss_list[0], {501: o_buy, 502: o_sell}, sync=True)
        app._send_mt5_order_with_retry.assert_called_once()
        mod_req = app._send_mt5_order_with_retry.call_args.args[0]
        self.assertEqual((mod_req["action"], mod_req["order"], mod_req["price"], mod_req["tp"]), (7, 501, 4195.3, 4210.3))

        # Ngược lại giá tăng lên Ask=4195.00, Bid=4194.80:
        # Bid - 1.5 = 4193.30 (cao hơn 4192.64 tới 0.66 >= 0.2) -> kéo SELL STOP lên 4193.30 (TP 4178.30).
        # Ask + 1.5 = 4196.50 (cao hơn 4195.30) -> BUY STOP KHÔNG ĐƯỢC đẩy lên!
        app._send_mt5_order_with_retry.reset_mock()
        o_buy.price_open = 4195.30
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=4194.80, ask=4195.00, orders=[o_buy, o_sell])):
            app._ss_trail_pending_pair(app._ss_list[0], {501: o_buy, 502: o_sell}, sync=True)
        app._send_mt5_order_with_retry.assert_called_once()
        mod_req2 = app._send_mt5_order_with_retry.call_args.args[0]
        self.assertEqual((mod_req2["action"], mod_req2["order"], mod_req2["price"], mod_req2["tp"]), (7, 502, 4193.3, 4178.3))

    def test_gan_sl_sat_va_truot_sl_bam_gia_lien_tuc_tu_entry(self):
        # Từ 16/12/2026 SL Siêu Scalp tính theo tick mới nhất (BUY theo Bid): tick giả lấy Bid = price_current của lệnh
        p_ref = {}
        fake = self._fake_scalp_mt5()
        fake.symbol_info_tick = lambda s: types.SimpleNamespace(bid=p_ref["p"].price_current,
                                                                 ask=p_ref["p"].price_current + 0.2, time=1_700_000_020)
        # 1. Vừa khớp BUY ở 4207.28, Bid hiện tại 4207.10 (move = -0.18 <= 0), sl = 0 -> gắn ngay SL ban đầu = 4207.28 - 0.55 = 4206.73
        p1 = _pos(701, magic=VM, price_open=4207.28, price_current=4207.10, sl=0.0, tp=4222.28)
        p_ref["p"] = p1
        app = _app([p1])
        app.SS_SL_MIN_GAP = 0.0  # các bước dưới chạy liền nhau: bỏ giới hạn nhịp sửa SL (có test riêng)
        with mock.patch.object(b, "mt5", fake):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        c1 = app._dispatch_pos_action_async.call_args
        self.assertEqual((c1.args[0], c1.args[3]), (("MANUAL_SL", 701), 4206.73))

        # 2. Giá nhích nhẹ vượt Entry lên Bid = 4207.48 (+0.20 giá, CHƯA đủ 3 giá BE cũ) -> SL kéo ngay lên 4207.48 - 0.35 = 4207.13 (thu hẹp lỗ còn -0.15$)
        p1.sl = 4206.73
        p1.price_current = 4207.48
        app._dispatch_pos_action_async.reset_mock()
        with mock.patch.object(b, "mt5", fake):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        c2 = app._dispatch_pos_action_async.call_args
        self.assertEqual((c2.args[0], c2.args[3]), (("MANUAL_TRAIL", 701), 4207.13))

        # 3. Giá tăng tiếp lên Bid = 4207.85 -> SL kéo vượt Entry lên 4207.85 - 0.35 = 4207.50 (khóa lãi +0.22$)
        p1.sl = 4207.13
        p1.price_current = 4207.85
        app._dispatch_pos_action_async.reset_mock()
        with mock.patch.object(b, "mt5", fake):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        c3 = app._dispatch_pos_action_async.call_args
        self.assertEqual((c3.args[0], c3.args[3]), (("MANUAL_TRAIL", 701), 4207.50))

        # 4. Đã ở trên Entry rồi mà giá phóng tiếp lên 4209.06 -> vẫn tiếp tục kéo SL lên 4208.71 (+1.43$), KHÔNG dừng ở BE!
        p1.sl = 4207.50
        p1.price_current = 4209.06
        app._dispatch_pos_action_async.reset_mock()
        with mock.patch.object(b, "mt5", fake):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        c4 = app._dispatch_pos_action_async.call_args
        self.assertEqual((c4.args[0], c4.args[3]), (("MANUAL_TRAIL", 701), 4208.71))

    def test_truot_sl_theo_tick_moi_nhat_khong_theo_anh_chup_cu(self):
        # 16/12/2026: ảnh chụp lệnh còn giá cũ 4209.06 nhưng tick mới nhất Bid = 4207.48 -> SL = 4207.48 - 0.35 = 4207.13
        # (theo giá cũ sẽ ra 4208.71, cao hơn Bid -> sàn từ chối 'bad stops'); gửi bằng _modify_sltp_fast
        p1 = _pos(702, magic=VM, price_open=4207.28, price_current=4209.06, sl=4206.73, tp=4222.28)
        app = _app([p1])
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=4207.48, ask=4207.68)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        c = app._dispatch_pos_action_async.call_args
        self.assertEqual((c.args[0], c.args[3]), (("MANUAL_TRAIL", 702), 4207.13))
        self.assertEqual(c.args[1], app._modify_sltp_fast)

    def test_sua_sl_scalp_bi_tu_choi_chi_nghi_nua_giay(self):
        pos_a = _pos(703, magic=VM, price_open=4207.28, sl=0.0, tp=0.0)
        pos_b = _pos(704, magic=VM, price_open=4207.28, sl=0.0, tp=0.0)
        app = _app([])
        del app._modify_position_sltp  # dùng hàm thật
        app._modify_fail_until, app._modify_fail_log_ts = {}, {}
        app._positions_get_checked = mock.Mock(side_effect=lambda ticket=None, symbol=None: [pos_a if ticket == 703 else pos_b])
        app._send_mt5_order_with_retry = mock.Mock(return_value=(False, None, "bad stops"))
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5()), mock.patch.object(b.time, "monotonic", return_value=1000.0):
            self.assertFalse(app._modify_sltp_fast(pos_a, 4206.73, 0.0))
            self.assertFalse(app._modify_position_sltp(pos_b, 4206.73, 0.0))
        self.assertAlmostEqual(app._modify_fail_until[703], 1000.5)  # Siêu Scalp: thử lại sau 0.5 giây
        self.assertAlmostEqual(app._modify_fail_until[704], 1015.0)  # lệnh khác giữ 15 giây như cũ

    def test_luong_nhanh_quan_ly_lenh_sieu_scalp(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", trade_method=b.TRADE_METHODS[1])
        app._get_profile_cfg = mock.Mock(side_effect=lambda pk=None: pcfg if pk == "XAUUSD" else {"symbol": ""})
        app._ss_mgr_run = mock.Mock(return_value=[{"ticket": 9, "status": "x"}])
        self.assertEqual(app._ss_fast_pass(), (True, True))
        self.assertEqual(app._ss_mgr_run.call_args.args[:2], ("XAUUSDm", "XAUUSDm|ss"))
        self.assertEqual(app._ss_fast_rows["XAUUSD"][1], [{"ticket": 9, "status": "x"}])
        lk = app._mbs_lock()
        self.assertTrue(lk.acquire(blocking=False))  # đã nhả khóa
        lk.release()
        # Không ở chế độ Buy Sell 2 đầu và không còn lệnh: không quản lý, xóa bảng cũ
        pcfg["trade_method"] = b.TRADE_METHODS[0]
        app._ss_mgr_run.reset_mock()
        self.assertEqual(app._ss_fast_pass(), (False, False))
        app._ss_mgr_run.assert_not_called()
        self.assertNotIn("XAUUSD", app._ss_fast_rows)

    def test_vong_giao_dien_dung_bang_cua_luong_nhanh(self):
        import time as _t
        app = _app([])
        app.manual_mgr_vars = test_manual_be_vars(False, False)
        app._manual_tab_visible = mock.Mock(return_value=True)
        app._manual_tab_render = mock.Mock()
        app.profile_settings["XAUUSD"]["trade_method"] = b.TRADE_METHODS[1]
        app._ss_mgr_run = mock.Mock(return_value=[])
        app._ss_fast_rows = {"XAUUSD": (_t.monotonic(), [{"ticket": 9, "symbol": "XAUUSDm", "status": "x"}])}
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5()):
            app._manual_mgr_tick()
            app._manual_mgr_tick()
        app._ss_mgr_run.assert_not_called()  # luồng nhanh vừa quản lý -> giao diện không quản lý chồng
        rows = app._manual_tab_render.call_args.args[0]
        self.assertEqual([r["status"] for r in rows if r["ticket"] == 9], ["Bot 2 đầu: x"])

    def test_o_chi_truot_sl_khi_khoa_duoc_entry_cong_spread(self):
        # BUY vào 4207.28, SL 4206.73, trượt 0.35, spread 0.20
        def step(app, bid, flag):
            with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=bid, ask=round(bid + 0.2, 2))):
                app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                    st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35,
                                    trail_be_spread=flag)
            c = app._dispatch_pos_action_async.call_args
            return None if c is None else c.args[3]

        p1 = _pos(705, magic=VM, price_open=4207.28, price_current=4207.48, sl=4206.73, tp=4222.28)
        # TẮT: Bid 4207.48 -> SL kéo ngay lên 4207.13 (vẫn dưới Entry)
        self.assertEqual(step(_app([p1]), 4207.48, False), 4207.13)
        # BẬT: SL mới 4207.13 chưa qua Entry -> giữ SL ban đầu
        self.assertIsNone(step(_app([p1]), 4207.48, True))
        # BẬT: Bid 4207.80 -> SL mới 4207.45 = Entry + 0.17 < spread 0.20 -> vẫn chờ
        self.assertIsNone(step(_app([p1]), 4207.80, True))
        # BẬT: Bid 4208.00 -> SL mới 4207.65 = Entry + 0.37 >= spread 0.20 -> bắt đầu trượt
        self.assertEqual(step(_app([p1]), 4208.00, True), 4207.65)

    def test_o_keo_lenh_cho_theo_mau_nen_m1(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_pend_candle=True)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_modify_pending_order = mock.Mock(return_value=True)
        pr = {"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}
        o_buy = types.SimpleNamespace(ticket=501, price_open=4195.88, sl=0.0, tp=4210.88)
        o_sell = types.SimpleNamespace(ticket=502, price_open=4192.64, sl=0.0, tp=4177.64)
        pend = {501: o_buy, 502: o_sell}

        reads = []

        def call(bid, ask, m, o, c):
            # m = phút hiện tại (giờ server / 60); nến vừa đóng là phút m - 1
            fake = self._fake_scalp_mt5(bid=bid, ask=ask, tick_time=m * 60 + 5)
            fake.TIMEFRAME_M1 = 1

            def rates(s, tf, pos, n):
                reads.append(m)
                return [{"time": (m - 1) * 60, "open": o, "close": c}]
            fake.copy_rates_from_pos = rates
            app._ss_modify_pending_order.reset_mock()
            with mock.patch.object(b, "mt5", fake):
                app._ss_trail_pending_pair(pr, pend, sync=True)
            return [(c_.args[1], c_.args[2]) for c_ in app._ss_modify_pending_order.call_args_list]

        # Nến trước XANH, giá giảm -> kéo BUY STOP xuống Ask + 1.5 = 4195.30 ngay (không chờ nến đóng)
        self.assertEqual(call(4193.60, 4193.80, 1000, 4194.0, 4194.5), [(501, 4195.3)])
        # Cùng phút, giá tăng -> SELL STOP KHÔNG kéo (nến trước xanh chỉ kéo BUY); không đọc lại nến
        self.assertEqual(call(4194.80, 4195.00, 1000, 4195.0, 4194.0), [])
        self.assertEqual(reads, [1000])
        # Phút mới, nến trước ĐỎ, giá tăng -> kéo SELL STOP lên Bid - 1.5 = 4193.30
        self.assertEqual(call(4194.80, 4195.00, 1001, 4195.0, 4194.0), [(502, 4193.3)])
        # Nến trước đỏ, giá giảm mạnh -> BUY STOP đứng yên
        o_buy.price_open = 4195.88
        self.assertEqual(call(4193.60, 4193.80, 1001, 4195.0, 4194.0), [])
        # Nến trước không đổi giá -> cả 2 đứng yên
        o_sell.price_open = 4192.64
        self.assertEqual(call(4193.60, 4193.80, 1002, 4194.0, 4194.0), [])
        self.assertEqual(call(4194.80, 4195.00, 1002, 4194.0, 4194.0), [])

    def test_mau_nen_dau_phut_chua_co_nen_moi_thi_doc_lai(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_pend_candle=True)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_modify_pending_order = mock.Mock(return_value=True)
        pr = {"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}
        pend = {501: types.SimpleNamespace(ticket=501, price_open=4195.88, sl=0.0, tp=4210.88),
                502: types.SimpleNamespace(ticket=502, price_open=4192.64, sl=0.0, tp=4177.64)}
        bars = [{"time": 998 * 60, "open": 4194.0, "close": 4194.5}]  # sàn chưa dựng nến phút 999
        fake = self._fake_scalp_mt5(bid=4193.60, ask=4193.80, tick_time=1000 * 60 + 1)
        fake.TIMEFRAME_M1 = 1
        fake.copy_rates_from_pos = lambda s, tf, pos, n: list(bars)
        with mock.patch.object(b, "mt5", fake):
            app._ss_trail_pending_pair(pr, pend, sync=True)
            self.assertNotIn("cc_m", pr)
            bars[0] = {"time": 999 * 60, "open": 4195.0, "close": 4194.0}  # nến vừa đóng là nến đỏ
            app._ss_modify_pending_order.reset_mock()
            app._ss_trail_pending_pair(pr, pend, sync=True)
        self.assertEqual((pr["cc_m"], pr["cc_dir"]), (1000, -1))
        self.assertEqual(app._ss_modify_pending_order.call_args_list, [])  # đỏ: BUY STOP không kéo

    def test_2_o_moi_du_6_buoc_va_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            for k in ("ssb_trail_be_spread", "ssb_pend_candle"):
                self.assertIs(b.DEFAULT_PROFILE_SETTINGS[pk][k], False)
        keys8 = b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1]
        for k in ("ssb_trail_be_spread", "ssb_pend_candle"):
            self.assertIn(k, keys8)
            self.assertIn(k, b.PARAM_HELP_GUIDE)
        src = open(b.__file__, encoding="utf-8").read()
        self.assertIn('"ssb_trail_be_spread": self.ssb_trail_be_spread_var', src)
        self.assertIn('"ssb_pend_candle": self.ssb_pend_candle_var', src)

    def test_sl_nhich_theo_tung_diem_gia(self):
        # SL đang 4207.13, Bid lên 4207.50 -> SL mới 4207.15 (chỉ hơn 0.02): vẫn nhích (trước đây phải hơn >= 0.05)
        p1 = _pos(706, magic=VM, price_open=4207.28, price_current=4207.50, sl=4207.13, tp=4222.28)
        app = _app([p1])
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(bid=4207.50, ask=4207.70)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[3], 4207.15)

    def test_luong_nhanh_keo_lenh_cho_khi_chua_khop(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", trade_method=b.TRADE_METHODS[1])
        app._get_profile_cfg = mock.Mock(side_effect=lambda pk=None: pcfg if pk == "XAUUSD" else {"symbol": ""})
        app._ss_mgr_run = mock.Mock(return_value=[])
        app._ss_list = [{"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}]
        app._ss_tick = mock.Mock()
        self.assertEqual(app._ss_fast_pass(), (True, True))
        app._ss_tick.assert_called_once_with(trail_sync=True)

    def test_nghi_cooldown_va_tranh_giay_giao_nen_sau_khi_dong(self):
        app = _app([_pos(701, magic=VM)])
        app.profile_ctx = {"XAUUSD": {}}
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_cooldown_sec="3")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_place = mock.Mock(return_value="đã đặt")
        app._paper_on = mock.Mock(return_value=True)

        # Vòng 1: đang có lệnh #701 -> ghi nhận _ss_had_open, chưa đặt cặp mới
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(tick_time=1_700_000_020)):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")
        app._ss_place.assert_not_called()

        # Vòng 2: lệnh #701 vừa đóng -> bắt đầu đếm nghỉ 3 giây, chưa đặt ngay ở 0s
        app._positions_get_checked = mock.Mock(return_value=[])
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(tick_time=1_700_000_020)):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")
        app._ss_place.assert_not_called()

        # Đã qua 3.5 giây nhưng đúng giây giao nến (:00, 1_700_000_040 % 60 == 0) -> chờ qua giây mở nến
        app.profile_ctx["XAUUSD"]["_ss_last_close_ts"] -= 3.5
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(tick_time=1_700_000_040)):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")
        app._ss_place.assert_not_called()

        # Sang giây :02 (1_700_000_042 % 60 == 2) -> đặt lại cặp mới ngay lập tức (không chờ hết nến M5!)
        with mock.patch.object(b, "mt5", self._fake_scalp_mt5(tick_time=1_700_000_042)):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")
        app._ss_place.assert_called_once()

    def _bar_reset_app(self, on: bool):
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_cooldown_sec="0", ssb_bar_reset=on)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        st = {"w": True}
        app._ss_auto_waiting = mock.Mock(side_effect=lambda pk, sym: st["w"])
        app._ss_cancel = mock.Mock(side_effect=lambda *a, **k: st.update(w=False) or "đã hủy")
        app._ss_place = mock.Mock(return_value="đã đặt")
        app._ss_tick_sync = mock.Mock()
        return app

    def _step_bar(self, app, bar_t):
        fm = self._fake_scalp_mt5(tick_time=1_700_000_030)
        fm.TIMEFRAME_M1 = 1
        fm.copy_rates_from_pos = lambda sym, tf, pos, n: [{"time": bar_t, "open": 1.0, "close": 1.0}]
        with mock.patch.object(b, "mt5", fm):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")

    def test_dat_lai_cap_cho_moi_nen_m1(self):
        app = self._bar_reset_app(True)
        # Vòng 1-2: cùng nến M1 -> chỉ kéo lệnh chờ, không hủy
        self._step_bar(app, 1_700_000_000)
        self._step_bar(app, 1_700_000_000)
        app._ss_cancel.assert_not_called()
        self.assertEqual(app._ss_tick_sync.call_count, 2)
        # Vòng 3: nến M1 mới đóng, cặp chưa khớp -> hủy cặp (chỉ cặp auto) rồi đặt cặp mới ngay
        self._step_bar(app, 1_700_000_060)
        app._ss_cancel.assert_called_once()
        self.assertTrue(app._ss_cancel.call_args.kwargs["auto_only"])
        app._ss_place.assert_called_once()

    def test_khong_tich_thi_cap_cho_dung_qua_nen(self):
        app = self._bar_reset_app(False)
        self._step_bar(app, 1_700_000_000)
        self._step_bar(app, 1_700_000_060)
        self._step_bar(app, 1_700_000_120)
        app._ss_cancel.assert_not_called()
        app._ss_place.assert_not_called()

    def test_dat_lai_moi_nen_dang_ky_du_cho(self):
        self.assertFalse(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"]["ssb_bar_reset"])
        self.assertFalse(b.DEFAULT_PROFILE_SETTINGS["BTCUSD"]["ssb_bar_reset"])
        self.assertIn("ssb_bar_reset", b.PARAM_HELP_GUIDE)
        self.assertIn("ssb_bar_reset", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])


if __name__ == "__main__":
    unittest.main()
