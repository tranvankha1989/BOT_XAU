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


if __name__ == "__main__":
    unittest.main()
