"""Siêu Scalp (17/12/2026, người dùng yêu cầu): ô 'Đóng lệnh xong chờ hết nến M1' (ssb_wait_bar) và ô 'Lệnh khớp trượt giá'
(ssb_slip_guard + ssb_slip_price). Toàn bộ mock, không MT5 thật."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import mt5_scalping_bot as b  # noqa: E402
from trading_modules import param_rules  # noqa: E402
from test_manual_be import _app, _pos  # noqa: E402
from test_ss_bot_mode import TestSieuScalp2Dau, VM  # noqa: E402

_fake = TestSieuScalp2Dau._fake_scalp_mt5
SCALP = b.KronosDesktopApp.SS_MODE_SCALP


class TestKhopTruotGia(unittest.TestCase):
    def _step(self, p, pend_px, bid, ask, slip=0.5, mark=0.0):
        app = _app([p])
        app.SS_SL_MIN_GAP = 0.0
        app.__dict__["_mm_managed"] = {str(p.ticket): {"sym": "XAUUSDm", "sl": p.sl, "tp": p.tp, "pend": [], "px": pend_px}}
        app._mm_managed_save = mock.Mock()
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35,
                                trail_from_tp=mark, slip_price=slip)
        calls = app._dispatch_pos_action_async.call_args_list
        return ([c.args[3] for c in calls if c.args[0][0] == "MANUAL_TRAIL"],
                [c.args[0][0] for c in calls if c.args[0][0] == "SCALP_SL_CLOSE"])

    def test_buy_truot_qua_nguong_thi_sl_tinh_tu_gia_khop(self):
        # Chờ 4200.00, khớp 4201.00 (trượt 1.0 > 0.5), SL gắn sẵn 4199.45 -> SL = 4201.00 - 0.55
        p = _pos(701, magic=VM, price_open=4201.00, price_current=4200.90, sl=4199.45, tp=0.0)
        self.assertEqual(self._step(p, 4200.00, 4200.90, 4201.10), ([4200.45], []))

    def test_truot_it_hoac_tat_o_thi_khong_doi(self):
        p = _pos(702, magic=VM, price_open=4201.00, price_current=4200.90, sl=4200.15, tp=0.0)
        self.assertEqual(self._step(p, 4200.70, 4200.90, 4201.10), ([], []))  # trượt 0.3 < 0.5
        p2 = _pos(703, magic=VM, price_open=4201.00, price_current=4200.90, sl=4199.45, tp=0.0)
        self.assertEqual(self._step(p2, 4200.00, 4200.90, 4201.10, slip=0.0), ([], []))

    def test_khop_gia_tot_hon_khong_tinh_la_truot(self):
        p = _pos(704, magic=VM, price_open=4199.00, price_current=4198.90, sl=4199.45 - 1.0, tp=0.0)
        self.assertEqual(self._step(p, 4200.00, 4198.90, 4199.10), ([], []))

    def test_gia_da_qua_sl_tu_gia_khop_thi_cat_ngay(self):
        p = _pos(705, magic=VM, price_open=4201.00, price_current=4200.40, sl=4199.45, tp=0.0)
        self.assertEqual(self._step(p, 4200.00, 4200.40, 4200.60), ([], ["SCALP_SL_CLOSE"]))

    def test_co_lai_thi_sl_ve_gia_khop(self):
        p = _pos(706, magic=VM, price_open=4201.00, price_current=4201.20, sl=4200.45, tp=0.0)
        self.assertEqual(self._step(p, 4200.00, 4201.20, 4201.40), ([4201.00], []))
        # Bật mốc TP (trượt SL thường còn chờ mốc) vẫn dời SL về giá khớp
        p2 = _pos(707, magic=VM, price_open=4201.00, price_current=4201.20, sl=4200.45, tp=0.0)
        self.assertEqual(self._step(p2, 4200.00, 4201.20, 4201.40, mark=1.5), ([4201.00], []))

    def test_lai_xa_hon_thi_truot_sl_nhu_thuong(self):
        p = _pos(708, magic=VM, price_open=4201.00, price_current=4202.00, sl=4201.00, tp=0.0)
        self.assertEqual(self._step(p, 4200.00, 4202.00, 4202.20), ([4201.65], []))

    def test_sell_truot(self):
        p = _pos(709, typ=1, magic=VM, price_open=4199.00, price_current=4199.30, sl=4200.55, tp=0.0)
        self.assertEqual(self._step(p, 4200.00, 4199.10, 4199.30), ([4199.55], []))
        p2 = _pos(710, typ=1, magic=VM, price_open=4199.00, price_current=4198.80, sl=4199.55, tp=0.0)
        self.assertEqual(self._step(p2, 4200.00, 4198.60, 4198.80), ([4199.00], []))

    def test_dat_cap_va_keo_lenh_cho_nho_gia_cho(self):
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=501), ""),
                                                           (True, SimpleNamespace(order=502), "")])
        cfg = {"on": True, "symbol": "XAUUSDm", "mode": SCALP, "dist": 1.5, "pend_step": 0.2, "lot": 0.01,
               "sl_price": 0.55, "tp_price": 1.5, "trail_price": 0.35, "sl_usd": 5.0, "reverse": False}
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.14, ask=4194.38)):
            app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        mg = app._mm_managed_map()
        self.assertEqual((mg["501"]["px"], mg["502"]["px"]), (4195.88, 4192.64))
        app._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, ""))
        with mock.patch.object(b, "mt5", _fake(None)):
            app._ss_modify_pending_order("XAUUSDm", 501, 4195.50, 4194.95, 0.0)
        self.assertEqual(mg["501"]["px"], 4195.50)

    def test_ss_mgr_run_chi_truyen_khi_bat(self):
        app = _app([])
        app._manual_be_step = mock.Mock(return_value=[])
        c = {"mode": SCALP, "be_price": 0.0, "be_plus": 0.2, "sl_usd": 5.0, "tp_usd": 0.0, "trail_usd": 0.0,
             "sl_price": 0.55, "trail_price": 0.35, "tp_price": 1.5, "reverse": False, "slip_guard": True, "slip_price": 0.5}
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", c)
        self.assertEqual(app._manual_be_step.call_args.kwargs["slip_price"], 0.5)
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(c, slip_guard=False))
        self.assertEqual(app._manual_be_step.call_args.kwargs["slip_price"], 0.0)


class TestChoHetNenM1(unittest.TestCase):
    T0 = 1_700_000_040  # giây thứ 0 của 1 phút (chia hết cho 60)

    def _mt5(self, tick_time, close_time, magic=VM):
        deals = [SimpleNamespace(entry=0, position_id=77, magic=magic, symbol="XAUUSDm", time=close_time - 20, ticket=1),
                 SimpleNamespace(entry=1, position_id=77, magic=magic, symbol="XAUUSDm", time=close_time, ticket=2)]
        return SimpleNamespace(symbol_info_tick=lambda s: SimpleNamespace(time=tick_time, bid=1.0, ask=1.1),
                               history_deals_get=lambda a, b_: deals,
                               DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_ENTRY_INOUT=2, DEAL_ENTRY_OUT_BY=3)

    def _app(self):
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        app.log_error = mock.Mock()
        return app

    def test_dong_trong_nen_dang_chay_thi_cho_sang_phut_moi(self):
        app = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T0 + 30, self.T0 + 10)):
            self.assertTrue(app._ss_wait_bar_block("XAUUSD", "XAUUSDm"))
        with mock.patch.object(b, "mt5", self._mt5(self.T0 + 59, self.T0 + 10)):
            self.assertTrue(app._ss_wait_bar_block("XAUUSD", "XAUUSDm"))
        with mock.patch.object(b, "mt5", self._mt5(self.T0 + 61, self.T0 + 10)):
            self.assertFalse(app._ss_wait_bar_block("XAUUSD", "XAUUSDm"))

    def test_dong_tu_nen_truoc_hoac_lenh_khac_magic_thi_khong_cho(self):
        app = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T0 + 5, self.T0 - 3)):
            self.assertFalse(app._ss_wait_bar_block("XAUUSD", "XAUUSDm"))
        app2 = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T0 + 30, self.T0 + 10, magic=0)):
            self.assertFalse(app2._ss_wait_bar_block("XAUUSD", "XAUUSDm"))


class TestDangKy(unittest.TestCase):
    def test_du_6_buoc_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            d = b.DEFAULT_PROFILE_SETTINGS[pk]
            self.assertFalse(d["ssb_wait_bar"])
            self.assertFalse(d["ssb_slip_guard"])
            self.assertEqual(d["ssb_slip_price"], "0.5")
        keys = b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1]
        for k in ("ssb_wait_bar", "ssb_slip_guard", "ssb_slip_price"):
            self.assertIn(k, keys)
            self.assertIn(k, b.PARAM_HELP_GUIDE)
        self.assertEqual(param_rules.PARENT_OF["ssb_slip_price"], "ssb_slip_guard")
        self.assertTrue(param_rules.validate_param_values({"ssb_slip_guard": True, "ssb_slip_price": "0"}))
        self.assertFalse(param_rules.validate_param_values({"ssb_slip_guard": False, "ssb_slip_price": "0"}))

    def test_ss_bot_cfg_doc_o(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_wait_bar=True, ssb_slip_guard=True,
                    ssb_slip_price="0.8")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["wait_bar"], c["slip_guard"], c["slip_price"]), (True, True, 0.8))


if __name__ == "__main__":
    unittest.main()
