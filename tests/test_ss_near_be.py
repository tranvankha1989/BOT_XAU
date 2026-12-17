"""Siêu Scalp (17/12/2026, người dùng yêu cầu): ô 'Vào lại gần Entry lệnh trước' (ssb_near_be + ssb_near_be_price):
lệnh mới cùng chiều lệnh 2 đầu vừa đóng, Entry cách nhau <= ngưỡng -> có lãi là SL về Entry + BE+ ngay. Toàn bộ mock."""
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


class TestDoiSlVeEntry(unittest.TestCase):
    def _step(self, p, bid, ask, prev, near=1.5):
        app = _app([p])
        app.SS_SL_MIN_GAP = 0.0
        app._ss_prev_entry = mock.Mock(return_value=prev)
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=3.0, trail_price=0.15,
                                trail_from_tp=2.0, near_be_price=near)
        calls = app._dispatch_pos_action_async.call_args_list
        return [c.args[3] for c in calls if c.args[0][0] == "MANUAL_TRAIL"], app

    def test_buy_gan_entry_lenh_truoc_co_lai_thi_sl_ve_entry_cong_be(self):
        p = _pos(801, magic=VM, price_open=4201.00, price_current=4201.50, sl=4198.00, tp=0.0)
        sl, app = self._step(p, 4201.50, 4201.70, (4200.20, True))
        self.assertEqual(sl, [4201.20])
        self.assertTrue(any("vào lại gần Entry lệnh trước" in str(c.args[0]) for c in app.log.call_args_list))

    def test_khac_chieu_hoac_xa_entry_hoac_tat_o_thi_cho_moc_tp(self):
        p = _pos(802, magic=VM, price_open=4201.00, price_current=4201.50, sl=4198.00, tp=0.0)
        self.assertEqual(self._step(p, 4201.50, 4201.70, (4200.20, False))[0], [])  # lệnh trước SELL
        self.assertEqual(self._step(p, 4201.50, 4201.70, (4199.40, True))[0], [])   # cách 1.6 > 1.5
        self.assertEqual(self._step(p, 4201.50, 4201.70, 0)[0], [])                 # chưa có lệnh trước
        self.assertEqual(self._step(p, 4201.50, 4201.70, (4200.20, True), near=0.0)[0], [])  # ô tắt

    def test_lai_chua_qua_entry_cong_be_thi_chua_doi(self):
        p = _pos(803, magic=VM, price_open=4201.00, price_current=4201.10, sl=4198.00, tp=0.0)
        self.assertEqual(self._step(p, 4201.10, 4201.30, (4200.80, True))[0], [])

    def test_sell(self):
        p = _pos(804, typ=1, magic=VM, price_open=4199.00, price_current=4198.50, sl=4202.00, tp=0.0)
        self.assertEqual(self._step(p, 4198.30, 4198.50, (4200.40, False))[0], [4198.80])

    def test_qua_moc_tp_thi_truot_sl_thuong_tot_hon(self):
        p = _pos(805, magic=VM, price_open=4201.00, price_current=4203.50, sl=4201.20, tp=0.0)
        self.assertEqual(self._step(p, 4203.50, 4203.70, (4200.90, True))[0], [4203.35])

    def test_chi_doc_lich_su_1_lan_moi_lenh(self):
        p = _pos(806, magic=VM, price_open=4201.00, price_current=4200.90, sl=4198.00, tp=0.0)
        app = _app([p])
        app._ss_prev_entry = mock.Mock(return_value=(4200.50, True))
        for _ in range(3):
            with mock.patch.object(b, "mt5", _fake(None, bid=4200.90, ask=4201.10)):
                app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                    st_key="XAUUSDm|ss", kind="ss", sl_price=3.0, trail_price=0.15, near_be_price=1.5)
        self.assertEqual(app._ss_prev_entry.call_count, 0)  # lệnh đang âm: chưa cần đọc
        p.price_current = 4201.40
        for bid in (4201.40, 4201.45):
            with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=bid + 0.2)):
                app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                    st_key="XAUUSDm|ss", kind="ss", sl_price=3.0, trail_price=0.15, near_be_price=1.5)
        self.assertEqual(app._ss_prev_entry.call_count, 1)


class TestLenhTruoc(unittest.TestCase):
    T = 1_700_000_000

    def _mt5(self, deals):
        return SimpleNamespace(history_deals_get=lambda a, b_: deals,
                               DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_ENTRY_INOUT=2, DEAL_ENTRY_OUT_BY=3, DEAL_TYPE_BUY=0)

    def _d(self, pid, entry, t, price=0.0, typ=0, magic=VM):
        return SimpleNamespace(position_id=pid, entry=entry, time=t, price=price, type=typ, magic=magic,
                               symbol="XAUUSDm", ticket=pid * 10 + entry)

    def test_lay_lenh_ss_dong_gan_nhat_truoc_luc_mo(self):
        T = self.T
        deals = [self._d(70, 0, T - 300, 4199.0, 1), self._d(70, 1, T - 250),          # SELL cũ hơn
                 self._d(77, 0, T - 100, 4200.2, 0), self._d(77, 1, T - 50),           # BUY đóng gần nhất
                 self._d(78, 0, T - 40, 4300.0, 0, magic=0), self._d(78, 1, T - 10, magic=0),  # lệnh tay: bỏ qua
                 self._d(90, 0, T, 4201.0, 0),                                          # chính lệnh đang xét
                 self._d(91, 0, T + 5, 4210.0, 1), self._d(91, 1, T + 20)]              # đóng SAU lúc mở: bỏ qua
        app = _app([])
        p = SimpleNamespace(ticket=90, identifier=90, time=T, price_open=4201.0)
        with mock.patch.object(b, "mt5", self._mt5(deals)):
            self.assertEqual(app._ss_prev_entry("XAUUSDm", p), (4200.2, True))
        with mock.patch.object(b, "mt5", self._mt5([])):
            self.assertEqual(app._ss_prev_entry("XAUUSDm", p), 0)
        with mock.patch.object(b, "mt5", self._mt5(None)):
            self.assertIsNone(app._ss_prev_entry("XAUUSDm", p))

    def test_lenh_truoc_dong_qua_15_phut_khong_tinh(self):
        T = self.T
        app = _app([])
        p = SimpleNamespace(ticket=90, identifier=90, time=T, price_open=4201.0)
        for dong, ky_vong in ((T - 15 * 60, (4200.2, True)), (T - 15 * 60 - 1, 0), (T - 3600, 0)):
            deals = [self._d(77, 0, dong - 60, 4200.2, 0), self._d(77, 1, dong)]
            with mock.patch.object(b, "mt5", self._mt5(deals)):
                self.assertEqual(app._ss_prev_entry("XAUUSDm", p), ky_vong)


class TestDangKy(unittest.TestCase):
    def test_du_6_buoc_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            d = b.DEFAULT_PROFILE_SETTINGS[pk]
            self.assertFalse(d["ssb_near_be"])
            self.assertEqual(d["ssb_near_be_price"], "1.5")
        keys = b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1]
        for k in ("ssb_near_be", "ssb_near_be_price"):
            self.assertIn(k, keys)
            self.assertIn(k, b.PARAM_HELP_GUIDE)
        self.assertEqual(param_rules.PARENT_OF["ssb_near_be_price"], "ssb_near_be")
        src = open(b.__file__, encoding="utf-8").read()
        self.assertIn('"ssb_near_be": self.ssb_near_be_var', src)
        self.assertIn("self._bind_param_children(self.ssb_near_be_var, [self.ssb_near_be_price_var], block_fn=_half_eff, block_vars=_hv)", src)

    def test_cfg_va_ss_mgr_run(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_near_be=True, ssb_near_be_price="1.2")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["near_be"], c["near_be_price"]), (True, 1.2))
        app._manual_be_step = mock.Mock(return_value=[])
        cc = {"mode": SCALP, "be_price": 0.0, "be_plus": 0.2, "sl_usd": 5.0, "tp_usd": 0.0, "trail_usd": 0.0,
              "sl_price": 3.0, "trail_price": 0.15, "tp_price": 2.0, "reverse": False, "near_be": True, "near_be_price": 1.5}
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", cc)
        self.assertEqual(app._manual_be_step.call_args.kwargs["near_be_price"], 1.5)
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(cc, near_be=False))
        self.assertEqual(app._manual_be_step.call_args.kwargs["near_be_price"], 0.0)


if __name__ == "__main__":
    unittest.main()
