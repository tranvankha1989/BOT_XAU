"""Siêu Scalp (17/12/2026, người dùng yêu cầu): ô 'Lệnh giữ quá N phút thì về Entry + BE+' (ssb_hold_be_mins):
lệnh quá N phút -> SL về Entry + BE+ (chưa được thì TP về Entry + BE+); mọi lệnh đã khóa SL từ Entry thì được đặt cặp mới.
Toàn bộ mock, không MT5 thật."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import mt5_scalping_bot as b  # noqa: E402
from trading_modules import param_rules  # noqa: E402
from test_manual_be import _app, _pos  # noqa: E402
from test_ss_bot_mode import TestSieuScalp2Dau, VM  # noqa: E402

_fake = TestSieuScalp2Dau._fake_scalp_mt5
TT = 1_700_000_042  # giờ máy chủ của tick


class TestDoiVeEntry(unittest.TestCase):
    def _step(self, p, bid, ask, mins=5.0, age=360):
        p.time = TT - age
        app = _app([p])
        app.SS_SL_MIN_GAP = 0.0
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask, tick_time=TT)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=3.0, trail_price=0.15,
                                trail_from_tp=2.0, hold_be_mins=mins)
        calls = app._dispatch_pos_action_async.call_args_list
        sls = [c.args[3] for c in calls if c.args[0][0] == "MANUAL_TRAIL" and c.args[3] != p.sl]
        tps = [c.args[4] for c in calls if c.args[0][0] == "MANUAL_TRAIL" and c.args[3] == p.sl]
        return sls, tps, app

    def test_qua_5_phut_co_lai_thi_sl_ve_entry_cong_be(self):
        p = _pos(901, magic=VM, price_open=4201.00, price_current=4201.60, sl=4198.00, tp=0.0)
        sls, tps, app = self._step(p, 4201.60, 4201.80)
        self.assertEqual((sls, tps), ([4201.20], []))
        self.assertTrue(any("giữ quá 5 phút -> SL về Entry + BE+" in str(c.args[0]) for c in app.log.call_args_list))

    def test_qua_5_phut_dang_am_thi_tp_ve_entry_cong_be(self):
        p = _pos(902, magic=VM, price_open=4201.00, price_current=4200.40, sl=4198.00, tp=0.0)
        self.assertEqual(self._step(p, 4200.40, 4200.60)[:2], ([], [4201.20]))
        p2 = _pos(903, typ=1, magic=VM, price_open=4199.00, price_current=4199.60, sl=4202.00, tp=0.0)
        self.assertEqual(self._step(p2, 4199.40, 4199.60)[:2], ([], [4198.80]))

    def test_chua_du_phut_hoac_tat_o_thi_khong_doi(self):
        p = _pos(904, magic=VM, price_open=4201.00, price_current=4201.60, sl=4198.00, tp=0.0)
        self.assertEqual(self._step(p, 4201.60, 4201.80, age=200)[:2], ([], []))
        self.assertEqual(self._step(p, 4201.60, 4201.80, mins=0.0)[:2], ([], []))

    def test_sl_da_khoa_thi_truot_nhu_thuong(self):
        p = _pos(905, magic=VM, price_open=4201.00, price_current=4201.30, sl=4201.20, tp=0.0)
        self.assertEqual(self._step(p, 4201.30, 4201.50)[:2], ([], []))
        p2 = _pos(906, magic=VM, price_open=4201.00, price_current=4203.50, sl=4201.20, tp=0.0)
        self.assertEqual(self._step(p2, 4203.50, 4203.70)[:2], ([4203.35], []))

    def test_tp_da_sat_hon_thi_giu(self):
        p = _pos(907, magic=VM, price_open=4201.00, price_current=4200.40, sl=4198.00, tp=4200.90)
        self.assertEqual(self._step(p, 4200.40, 4200.60)[:2], ([], []))


class TestVaoThemKhiLenhDaAnToan(unittest.TestCase):
    def _run(self, positions, mins="5"):
        app = _app(positions)
        app.profile_ctx = {"XAUUSD": {}}
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_cooldown_sec="0", ssb_hold_be_mins=mins)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_place = mock.Mock(return_value="đã đặt")
        app._paper_on = mock.Mock(return_value=True)
        with mock.patch.object(b, "mt5", _fake(None, tick_time=TT)):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")
        return app

    def test_moi_lenh_da_khoa_sl_thi_dat_cap_moi(self):
        locked = [_pos(911, magic=VM, price_open=4201.0, sl=4201.2, tp=0.0),
                  _pos(912, typ=1, magic=VM, price_open=4199.0, sl=4198.8, tp=0.0)]
        self.assertEqual(self._run(locked)._ss_place.call_count, 1)

    def test_con_lenh_chua_an_toan_hoac_tat_o_thi_cho(self):
        locked = _pos(913, magic=VM, price_open=4201.0, sl=4201.2, tp=0.0)
        risky = _pos(914, magic=VM, price_open=4201.0, sl=4198.0, tp=0.0)
        self.assertEqual(self._run([locked, risky])._ss_place.call_count, 0)
        self.assertEqual(self._run([locked], mins="0")._ss_place.call_count, 0)

    def test_pos_locked(self):
        self.assertTrue(b.KronosDesktopApp._ss_pos_locked(_pos(1, price_open=10.0, sl=10.0)))
        self.assertFalse(b.KronosDesktopApp._ss_pos_locked(_pos(2, price_open=10.0, sl=9.9)))
        self.assertTrue(b.KronosDesktopApp._ss_pos_locked(_pos(3, typ=1, price_open=10.0, sl=9.8)))
        self.assertFalse(b.KronosDesktopApp._ss_pos_locked(_pos(4, typ=1, price_open=10.0, sl=0.0)))


class TestDangKy(unittest.TestCase):
    def test_du_6_buoc_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_hold_be_mins"], "0")
        self.assertIn("ssb_hold_be_mins", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertIn("ssb_hold_be_mins", b.PARAM_HELP_GUIDE)
        with open(b.__file__, encoding="utf-8") as f:
            self.assertIn('"ssb_hold_be_mins": self.ssb_hold_be_mins_var', f.read())
        self.assertEqual(param_rules.validate_param_values({"ssb_hold_be_mins": "0"}), [])

    def test_cfg_va_ss_mgr_run(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_hold_be_mins="5")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual(c["hold_be_mins"], 5.0)
        app._manual_be_step = mock.Mock(return_value=[])
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", c)
        self.assertEqual(app._manual_be_step.call_args.kwargs["hold_be_mins"], 5.0)


if __name__ == "__main__":
    unittest.main()
