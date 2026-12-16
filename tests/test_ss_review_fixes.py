"""Rà lại Siêu Scalp 16/12/2026: (1) luồng nhanh hủy chân chờ bên kia khi 1 bên đã khớp, (2) đặt lệnh chờ gặp sự cố mạng
không gửi lại (chống lệnh chờ đúp), (3) khóa đặt cặp nguyên tử. Toàn bộ mock, không MT5 thật."""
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
from test_manual_be import _app  # noqa: E402
from test_phase1 import Base, make_app  # noqa: E402


def _pend_req():
    return {"action": 5, "symbol": "XAUUSDm", "volume": 0.01, "type": 4, "price": 2001.5, "sl": 0.0, "tp": 0.0,
            "magic": 20261208, "comment": "KR_SS", "type_filling": 2}


class TestFastLoopOco(unittest.TestCase):
    def test_da_co_lenh_mo_van_huy_chan_cho_ben_kia_o_nhip_nhanh(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", trade_method=b.TRADE_METHODS[1])
        app._get_profile_cfg = mock.Mock(side_effect=lambda pk=None: pcfg if pk == "XAUUSD" else {"symbol": ""})
        app._ss_mgr_run = mock.Mock(return_value=[{"ticket": 501, "status": "x"}])  # BUY STOP #501 vừa khớp
        app._ss_list = [{"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}]
        app._ss_tick = mock.Mock()
        self.assertEqual(app._ss_fast_pass(), (True, True))
        app._ss_tick.assert_called_once_with(trail_sync=True)

    def test_khong_con_chan_cho_thi_khong_doc_lenh_cho(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", trade_method=b.TRADE_METHODS[1])
        app._get_profile_cfg = mock.Mock(side_effect=lambda pk=None: pcfg if pk == "XAUUSD" else {"symbol": ""})
        app._ss_mgr_run = mock.Mock(return_value=[{"ticket": 501, "status": "x"}])
        app._ss_list = []
        app._ss_tick = mock.Mock()
        app._ss_fast_pass()
        app._ss_tick.assert_not_called()


class TestPendingNoResendOnTimeout(Base):
    def setUp(self):
        super().setUp()
        self.m.TRADE_ACTION_PENDING = 5
        self.m.order_send.return_value = SimpleNamespace(retcode=10012, comment="timeout", order=0)

    def test_timeout_lenh_cho_da_len_san_thi_coi_la_thanh_cong(self):
        new_o = SimpleNamespace(ticket=900, magic=20261208, type=4, volume_initial=0.01, price_open=2001.5)
        self.m.orders_get = mock.Mock(side_effect=[(), (new_o,)])
        ok, res, _err = make_app()._send_mt5_order_with_retry(_pend_req(), "XAUUSDm", max_retries=2)
        self.assertTrue(ok)
        self.assertEqual(res.order, 900)
        self.assertEqual(self.m.order_send.call_count, 1)

    def test_timeout_khong_thay_lenh_cho_thi_khong_gui_lai(self):
        old_o = SimpleNamespace(ticket=800, magic=20261208, type=4, volume_initial=0.01, price_open=2001.5)
        self.m.orders_get = mock.Mock(return_value=(old_o,))
        ok, _res, _err = make_app()._send_mt5_order_with_retry(_pend_req(), "XAUUSDm", max_retries=2)
        self.assertFalse(ok)
        self.assertEqual(self.m.order_send.call_count, 1)  # trước đây gửi lại lần 2 -> có thể đúp lệnh chờ

    def test_sua_lenh_cho_van_thu_lai_khi_timeout(self):
        self.m.orders_get = mock.Mock(return_value=())
        req = {"action": 7, "order": 900, "symbol": "XAUUSDm", "price": 2001.4, "sl": 0.0, "tp": 0.0}
        make_app()._send_mt5_order_with_retry(req, "XAUUSDm", max_retries=2)
        self.assertEqual(self.m.order_send.call_count, 2)


class TestPlaceLock(unittest.TestCase):
    def test_dang_dat_cap_thi_luong_khac_khong_dat_them(self):
        app = _app([])
        app._ss_place_lk = threading.Lock()
        app._ss_place_lk.acquire()
        cfg = {"symbol": "XAUUSDm", "on": True, "mode": b.KronosDesktopApp.SS_MODE_SCALP, "lot": 0.01, "dist": 1.5,
               "sl_price": 0.55}
        with mock.patch.object(b, "mt5", mock.Mock()) as m:
            msg = app._ss_place("XAUUSD", cfg, magic=20261208, auto=True)
            m.order_send.assert_not_called()
        self.assertIn("đang đặt cặp lệnh trước", msg)


class TestStatusBarSsMode(unittest.TestCase):
    def _status(self, method):
        from datetime import datetime, timedelta
        app = object.__new__(b.KronosDesktopApp)
        app.bot_status_frame = mock.Mock()
        app.bot_status_text_lbl = mock.Mock()
        app.active_profile_key = "XAUUSD"
        app.auto_loop_running = True
        app.cooldown_until = None
        app.fast_sl_cooldown_until = datetime.now() + timedelta(minutes=3)
        app.profile_ctx = {"XAUUSD": {}}
        app._is_daily_limit_locked = mock.Mock(return_value=False)
        app._get_profile_cfg = mock.Mock(return_value={"trade_method": method, "analysis_tf": "M1"})
        app._update_bot_status_bar("XAUUSD")
        return app.bot_status_text_lbl.config.call_args.kwargs["text"]

    def test_che_do_2_dau_khong_hien_tam_ngung_sl_nhanh_cua_ai(self):
        self.assertIn("SL nhanh", self._status(b.TRADE_METHODS[0]))
        self.assertEqual(self._status(b.TRADE_METHODS[1]), "")


from test_ss_bot_mode import TestSieuScalp2Dau, VM, _pos  # noqa: E402

_fake = TestSieuScalp2Dau._fake_scalp_mt5


class TestSlGanSanVaNhipSua(unittest.TestCase):
    def test_sl_usd_khi_o_sl_gia_bang_0(self):
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=501), ""),
                                                           (True, SimpleNamespace(order=502), "")])
        cfg = {"on": True, "symbol": "XAUUSDm", "mode": b.KronosDesktopApp.SS_MODE_SCALP, "dist": 1.5, "lot": 0.01,
               "sl_price": 0.0, "sl_usd": 1.0, "tp_price": 0.0}
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.14, ask=4194.38)):
            app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        # 1 USD với 0.01 lot (1 giá = 1 USD/lot -> 100 USD/lot... tick 0.01 = 1 USD) -> cách 1.0 / (0.01 * 100) = 1.0 giá
        reqs = [c.args[0] for c in app._sigcopy_send_pending.call_args_list]
        self.assertEqual([r["sl"] for r in reqs], [4194.88, 4193.64])

    def test_sl_nho_hon_spread_thi_khong_gan_san_tren_lenh_cho(self):
        # Máy 2 (16/12): SL 0.055 giá < spread 0.24 -> sàn hủy lệnh chờ khi chạm; bot đặt lệnh chờ không SL như v1.4.14
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=501), ""),
                                                           (True, SimpleNamespace(order=502), "")])
        cfg = {"on": True, "symbol": "XAUUSDm", "mode": b.KronosDesktopApp.SS_MODE_SCALP, "dist": 1.5, "lot": 0.01,
               "sl_price": 0.055, "tp_price": 15.0}
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.14, ask=4194.38)):
            msg = app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        self.assertIn("gắn sau khi khớp", msg)
        reqs = [c.args[0] for c in app._sigcopy_send_pending.call_args_list]
        self.assertEqual([r["sl"] for r in reqs], [0.0, 0.0])
        self.assertTrue(any("nhỏ hơn spread" in c.args[0] for c in app.log.call_args_list))

    def test_keo_lenh_cho_thi_sl_di_theo(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_modify_pending_order = mock.Mock(return_value=True)
        pr = {"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}
        o_buy = SimpleNamespace(ticket=501, price_open=4195.88, sl=4195.33, tp=4210.88)
        o_sell = SimpleNamespace(ticket=502, price_open=4192.64, sl=4193.19, tp=4177.64)
        with mock.patch.object(b, "mt5", _fake(None, bid=4193.60, ask=4193.80)):
            app._ss_trail_pending_pair(pr, {501: o_buy, 502: o_sell}, sync=True)
        # BUY STOP 4195.88 -> 4195.30 thì SL 4195.33 -> 4194.75 (vẫn cách 0.55)
        self.assertEqual(app._ss_modify_pending_order.call_args.args[1:4], (501, 4195.3, 4194.75))

    def test_sua_sl_toi_da_khoang_3_lan_moi_giay(self):
        p1 = _pos(801, magic=VM, price_open=4207.28, price_current=4207.85, sl=4207.13, tp=4222.28)
        app = _app([p1])

        def step(bid, t):
            p1.price_current = bid
            app._dispatch_pos_action_async.reset_mock()
            with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=round(bid + 0.2, 2))), \
                    mock.patch.object(b.time, "monotonic", return_value=t):
                app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                    st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
            c = app._dispatch_pos_action_async.call_args
            return None if c is None else c.args[3]

        self.assertEqual(step(4207.85, 100.0), 4207.50)
        p1.sl = 4207.50
        self.assertIsNone(step(4207.95, 100.1))  # 0.1 giây sau: chưa sửa
        self.assertIsNone(step(4208.00, 100.25))
        self.assertEqual(step(4208.05, 100.31), 4207.70)  # đủ 0.3 giây: sửa theo giá mới nhất


class TestSsModeGiamTai(unittest.TestCase):
    def _app(self, ai_running_btc=False, analyzing=False):
        app = object.__new__(b.KronosDesktopApp)
        app.local_cache = {"m": object()}
        app._ai_inference_lock = threading.RLock()
        app.profile_ctx = {"XAUUSD": {"auto_loop_running": True, "is_analyzing": analyzing},
                           "BTCUSD": {"auto_loop_running": ai_running_btc}}
        app._ss_mode_on = lambda pk: pk == "XAUUSD"
        app._cleanup_memory_and_trim_workingset = mock.Mock()
        app.log = mock.Mock()
        return app

    def test_nha_mo_hinh_ai_khi_chi_chay_2_dau(self):
        app = self._app()
        app._ss_release_ai_model()
        self.assertEqual(app.local_cache, {})
        app._cleanup_memory_and_trim_workingset.assert_called_once()

    def test_giu_mo_hinh_khi_ho_so_khac_dang_chay_ai_hoac_dang_phan_tich(self):
        for kw in ({"ai_running_btc": True}, {"analyzing": True}):
            app = self._app(**kw)
            app._ss_release_ai_model()
            self.assertEqual(len(app.local_cache), 1)

    def test_vong_auto_che_do_2_dau_khong_doc_nen_cho_ai(self):
        app = object.__new__(b.KronosDesktopApp)
        app._app_closing = False
        app._auto_worker_token = {"XAUUSD": 1}
        ctx = {"auto_loop_running": True}
        app.profile_ctx = {"XAUUSD": ctx}
        app._get_profile_cfg = mock.Mock(return_value={"symbol": "XAUUSDm", "tf": "M1", "analysis_tf": "M1",
                                                       "trade_method": b.TRADE_METHODS[1]})
        app._ss_release_ai_model = mock.Mock()
        app.fetch_mt5_candles = mock.Mock()
        app.enqueue_ai_scan = mock.Mock()

        def _step(*_a):
            ctx["auto_loop_running"] = False  # chạy 1 vòng rồi dừng
        app._ss_auto_step = mock.Mock(side_effect=_step)
        with mock.patch.object(b.time, "sleep"):
            app._auto_loop_worker("XAUUSD", worker_token=1)
        app._ss_auto_step.assert_called_once()
        app.fetch_mt5_candles.assert_not_called()
        app.enqueue_ai_scan.assert_not_called()
        app._ss_release_ai_model.assert_called_once()


class TestGioiHanNgay2Dau(unittest.TestCase):
    def test_cham_gioi_han_ngay_thi_huy_cap_cho_va_khong_dat_moi(self):
        from datetime import datetime
        app = _app([])
        app.profile_ctx = {"XAUUSD": {"daily_limit_reason": "Chạm Cắt lỗ ngày (-20.00$ <= -20.0$)"}}
        app.daily_limit_locked_date = datetime.now(tz=b.VN_TZ).strftime("%Y-%m-%d")
        app._ss_list = [{"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}]
        app._ss_auto_cleanup = mock.Mock()
        app._ss_place = mock.Mock()
        app._ss_auto_step("XAUUSD", "XAUUSDm", "M1")
        app._ss_auto_cleanup.assert_called_once_with("XAUUSD", "XAUUSDm")
        app._ss_place.assert_not_called()
        self.assertIn("ngừng đặt cặp", app.log.call_args.args[0])


class TestLaiLoNgayGomLenh2Dau(Base):
    def test_lai_lo_ngay_cong_lenh_2_dau_nhung_khong_tinh_chuoi_thua(self):
        import time as _t
        m = self.m
        m.DEAL_ENTRY_IN, m.DEAL_ENTRY_OUT, m.DEAL_ENTRY_INOUT, m.DEAL_TYPE_BUY, m.DEAL_TYPE_SELL = 0, 1, 2, 0, 1
        now = int(_t.time())

        def deal(pid, entry, magic, profit):
            return SimpleNamespace(position_id=pid, entry=entry, magic=magic, symbol="XAUUSDm", time=now,
                                   type=0, profit=profit, swap=0.0, commission=0.0, fee=0.0, ticket=pid * 10 + entry)
        m.history_deals_get = mock.Mock(return_value=(
            deal(1, 0, 777, 0.0), deal(1, 1, 777, -3.0),            # lệnh AI lỗ 3
            deal(2, 0, 20261208, 0.0), deal(2, 1, 20261208, -2.0),  # lệnh 2 đầu lỗ 2
            deal(3, 0, 20261208, 0.0), deal(3, 1, 20261208, -1.0),  # lệnh 2 đầu lỗ 1
        ))
        app = make_app(_cached_deals_by_sym={}, profile_ctx={"XAUUSD": {}})
        app._get_profile_magic_number = mock.Mock(return_value=777)
        realized, consec, _last = app._get_today_deals_stats(symbol="XAUUSDm", profile_key="XAUUSD")
        self.assertAlmostEqual(realized, -6.0)
        self.assertEqual(consec, 1)  # chỉ lệnh AI


if __name__ == "__main__":
    unittest.main()
