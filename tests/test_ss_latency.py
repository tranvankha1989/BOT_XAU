"""Siêu Scalp trễ thấp (17/12/2026, người dùng yêu cầu scalp M1): sửa SL bị sàn từ chối vì giá vừa chạy qua thì gửi lại ngay
theo giá mới (không nghỉ 0.5 giây), lệnh sửa SL/TP không chờ khoảng đệm 55ms, khoảng tối thiểu tính cả freeze level.
Toàn bộ mock, không MT5 thật."""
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
from test_ss_bot_mode import TestSieuScalp2Dau, VM  # noqa: E402

K = b.KronosDesktopApp


class TestGuiLaiNgay(unittest.TestCase):
    def _s(self, rc):
        s = SimpleNamespace(_mt5_lock=threading.RLock(), _modify_fail_until={}, _modify_fail_log_ts={}, log=mock.Mock(),
                            _send_mt5_order_with_retry=mock.Mock(return_value=(rc == 10009, SimpleNamespace(retcode=rc), "")),
                            _positions_get_checked=lambda **k: [SimpleNamespace(ticket=7, symbol="XAUUSDc", sl=1.0, tp=0.0, type=0)],
                            SS_QUICK_RETRY_CODES=K.SS_QUICK_RETRY_CODES, SS_QUICK_RETRY_MAX=K.SS_QUICK_RETRY_MAX)
        s._modify_position_sltp = lambda *a, **k: K._modify_position_sltp(s, *a, **k)
        return s

    def _run(self, s, now, fast=True):
        pos = SimpleNamespace(ticket=7, symbol="XAUUSDc", sl=1.0, tp=0.0, type=0)
        with mock.patch.object(b, "mt5") as m, mock.patch.object(b.time, "monotonic", return_value=now):
            m.symbol_info.return_value = SimpleNamespace(digits=2)
            m.POSITION_TYPE_BUY = 0
            if fast:
                return K._modify_sltp_fast(s, pos, 1.5, 0.0)
            return K._modify_position_sltp(s, pos, 1.5, 0.0)

    def test_bad_stops_khong_nghi_toi_da_5_lan(self):
        s = self._s(10011)
        for i in range(K.SS_QUICK_RETRY_MAX):
            self.assertFalse(self._run(s, 100.0 + i * 0.1))
            self.assertLessEqual(s._modify_fail_until[7], 100.0 + i * 0.1)  # không nghỉ
        self.assertFalse(self._run(s, 101.0))
        self.assertAlmostEqual(s._modify_fail_until[7], 101.5)  # lần thứ 6 liền -> nghỉ 0.5 giây như cũ
        s.log.assert_called_once()

    def test_loi_khac_van_nghi(self):
        s = self._s(10026)  # sàn tắt auto trading
        self.assertFalse(self._run(s, 100.0))
        self.assertAlmostEqual(s._modify_fail_until[7], 100.5)

    def test_lenh_thuong_khong_doi(self):
        s = self._s(10011)
        self.assertFalse(self._run(s, 100.0, fast=False))
        self.assertAlmostEqual(s._modify_fail_until[7], 115.0)

    def test_thanh_cong_xoa_dem(self):
        s = self._s(10011)
        self._run(s, 100.0)
        s._send_mt5_order_with_retry.return_value = (True, SimpleNamespace(retcode=10009), "")
        self.assertTrue(self._run(s, 100.1))
        self.assertNotIn(7, s._ss_quick_fail)


class TestNhipTruotSl(unittest.TestCase):
    def test_bi_tu_choi_thi_nhip_sau_gui_lai_ngay(self):
        p = _pos(801, magic=VM, price_open=4200.00, price_current=4201.00, sl=4199.45, tp=0.0)
        app = _app([p])
        app._modify_sltp_fast = mock.Mock(return_value=False)
        t = [1000.0]
        with mock.patch.object(b, "mt5", TestSieuScalp2Dau._fake_scalp_mt5(None, bid=4201.00, ask=4201.20)), \
                mock.patch.object(b.threading, "current_thread", return_value=object()), \
                mock.patch.object(b.time, "monotonic", side_effect=lambda: t[0]):
            for dt in (0.0, 0.05, 0.11):
                t[0] = 1000.0 + dt
                app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                    st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        # lần đầu gửi; 0.05 giây sau chưa gửi; sau 0.1 giây gửi lại (trước đây phải chờ 0.3 giây)
        self.assertEqual(app._modify_sltp_fast.call_count, 2)

    def test_freeze_level_lam_xa_khoang_toi_thieu(self):
        p = _pos(802, magic=VM, price_open=4200.00, price_current=4200.50, sl=4199.45, tp=0.0)
        app = _app([p])
        app.SS_SL_MIN_GAP = 0.0
        fake = TestSieuScalp2Dau._fake_scalp_mt5(None, bid=4200.50, ask=4200.70)
        info = fake.symbol_info("x")
        info.trade_freeze_level = 40  # 0.40 giá: SL 4200.15 cách Bid 0.35 < 0.40 -> chưa gửi
        fake.symbol_info = lambda s: info
        with mock.patch.object(b, "mt5", fake):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35)
        self.assertEqual([c for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "MANUAL_TRAIL"], [])


class TestKhongChoDem(unittest.TestCase):
    def test_sua_sltp_khong_sleep_55ms(self):
        app = _app([])
        app._last_mt5_order_mono = 1000.0
        fake = SimpleNamespace(TRADE_ACTION_SLTP=6, TRADE_ACTION_DEAL=1, TRADE_ACTION_PENDING=5,
                               symbol_info=lambda s: SimpleNamespace(digits=2),
                               order_send=lambda r: SimpleNamespace(retcode=10009, order=0, comment="done"))
        with mock.patch.object(b, "mt5", fake), mock.patch.object(b, "MT5_AVAILABLE", True), \
                mock.patch.object(b.time, "monotonic", return_value=1000.01), \
                mock.patch.object(b.time, "sleep") as sl:
            ok, _r, _e = app._send_mt5_order_with_retry({"action": 6, "position": 7, "symbol": "XAUUSDc", "sl": 1.0, "tp": 0.0},
                                                        "XAUUSDc", max_retries=1)
            self.assertTrue(ok)
            sl.assert_not_called()
            app._send_mt5_order_with_retry({"action": 8, "order": 7}, "XAUUSDc", max_retries=1)
            sl.assert_called_once()  # lệnh khác vẫn giữ khoảng đệm


if __name__ == "__main__":
    unittest.main()
