"""Siêu Scalp cách thường (17/12/2026, người dùng duyệt): ô 'Chỉ trượt SL sau khi giá chạm mốc TP' (ssb_trail_from_tp)
và ô 'Dời TP khi lệnh âm' (ssb_loss_tp_price). Toàn bộ mock, không MT5 thật."""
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


def _cfg(**kw):
    c = {"on": True, "symbol": "XAUUSDm", "mode": SCALP, "dist": 1.5, "pend_step": 0.2, "lot": 0.01,
         "sl_price": 0.55, "tp_price": 1.5, "trail_price": 0.35, "sl_usd": 5.0, "reverse": False, "trail_from_tp": True}
    c.update(kw)
    return c


class TestDatCapMocTp(unittest.TestCase):
    def _place(self, cfg):
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=501), ""),
                                                           (True, SimpleNamespace(order=502), "")])
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.14, ask=4194.38)):
            app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        return [c.args[0] for c in app._sigcopy_send_pending.call_args_list]

    def test_bat_thi_khong_dat_tp_va_ghi_moc_vao_comment(self):
        buy, sell = self._place(_cfg())
        self.assertEqual((buy["tp"], sell["tp"]), (0.0, 0.0))
        self.assertEqual((buy["comment"], sell["comment"]), ("KR_SS T1.5", "KR_SS T1.5"))
        self.assertGreater(buy["sl"], 0)

    def test_tat_hoac_dao_chieu_thi_nhu_cu(self):
        buy, sell = self._place(_cfg(trail_from_tp=False))
        self.assertEqual((buy["tp"], sell["tp"]), (4197.38, 4191.14))
        self.assertEqual(buy["comment"], "KR_SS")
        self.assertEqual(self._place(_cfg(trail_price=0.0))[0]["comment"], "KR_SS")  # không trượt SL thì giữ TP

    def test_keo_lenh_cho_khong_tu_them_tp(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_trail_from_tp=True,
                    ssb_tp_price="1.5", ssb_trail_price="0.35", ssb_dist="1.5", ssb_pend_step="0.2")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_modify_pending_order = mock.Mock(return_value=True)
        pr = {"sym": "XAUUSDm", "buy": 601, "sell": 602, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}
        pend = {601: SimpleNamespace(ticket=601, price_open=4196.00, sl=4195.45, tp=0.0),
                602: SimpleNamespace(ticket=602, price_open=4190.00, sl=4190.55, tp=0.0)}
        with mock.patch.object(b, "mt5", _fake(None, bid=4193.80, ask=4194.00)):
            app._ss_trail_pending_pair(pr, pend, sync=True)
        calls = [c.args[1:] for c in app._ss_modify_pending_order.call_args_list]
        self.assertEqual([c[3] for c in calls], [0.0, 0.0])


class TestTruotSauMocTp(unittest.TestCase):
    def _step(self, p, bid, ask, mark=1.5, loss_tp=0.0):
        app = _app([p])
        app.SS_SL_MIN_GAP = 0.0
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=0.55, trail_price=0.35,
                                trail_from_tp=mark, loss_tp_price=loss_tp)
        return [c.args for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "MANUAL_TRAIL"]

    def test_lai_chua_toi_moc_thi_giu_sl(self):
        p = _pos(901, magic=VM, price_open=4200.00, price_current=4201.00, sl=4199.45, tp=0.0)
        self.assertEqual(self._step(p, 4201.00, 4201.20), [])

    def test_cham_moc_thi_sl_cach_gia_khoang_truot(self):
        p = _pos(902, magic=VM, price_open=4200.00, price_current=4201.50, sl=4199.45, tp=0.0)
        calls = self._step(p, 4201.50, 4201.70)
        self.assertEqual([(c[3], c[4]) for c in calls], [(4201.15, 0.0)])

    def test_moc_doc_tu_comment_cua_lenh(self):
        # Mốc trong comment (TP đã hạ khi Gỡ vốn 0.75) thắng mốc cài đặt 1.5
        p = _pos(903, magic=VM, price_open=4200.00, price_current=4200.80, sl=4199.45, tp=0.0)
        p.comment = "KR_SS T0.75"
        self.assertEqual([c[3] for c in self._step(p, 4200.80, 4201.00)], [4200.45])

    def test_tat_thi_truot_ngay_khi_lai(self):
        p = _pos(904, magic=VM, price_open=4200.00, price_current=4200.50, sl=4199.45, tp=4215.0)
        self.assertEqual([c[3] for c in self._step(p, 4200.50, 4200.70, mark=0.0)], [4200.15])

    def test_sell_cham_moc(self):
        p = _pos(905, typ=1, magic=VM, price_open=4200.00, price_current=4198.50, sl=4200.55, tp=0.0)
        calls = self._step(p, 4198.30, 4198.50)
        self.assertEqual([(c[3], c[4]) for c in calls], [(4198.85, 0.0)])


class TestDoiTpKhiAm(unittest.TestCase):
    _step = TestTruotSauMocTp._step

    def test_buy_am_du_thi_tp_ve_entry(self):
        # Mức âm đo theo Ask: Ask 4199.50 = âm 0.5 -> TP = Ask + 0.5 = Entry; SL giữ nguyên
        p = _pos(911, magic=VM, price_open=4200.00, price_current=4199.30, sl=4199.0, tp=0.0)
        calls = self._step(p, 4199.30, 4199.50, mark=0.0, loss_tp=0.5)
        self.assertEqual([(c[3], c[4]) for c in calls], [(4199.0, 4200.0)])

    def test_am_chua_du_hoac_tat_thi_khong_doi(self):
        p = _pos(912, magic=VM, price_open=4200.00, price_current=4199.70, sl=4199.0, tp=0.0)
        self.assertEqual(self._step(p, 4199.70, 4199.90, mark=0.0, loss_tp=0.5), [])
        p2 = _pos(913, magic=VM, price_open=4200.00, price_current=4199.30, sl=4199.0, tp=0.0)
        self.assertEqual(self._step(p2, 4199.30, 4199.50, mark=0.0, loss_tp=0.0), [])

    def test_sell_am_du_thi_tp_ve_entry(self):
        p = _pos(914, typ=1, magic=VM, price_open=4200.00, price_current=4200.70, sl=4201.0, tp=4185.0)
        calls = self._step(p, 4200.50, 4200.70, mark=0.0, loss_tp=0.5)
        self.assertEqual([(c[3], c[4]) for c in calls], [(4201.0, 4200.0)])

    def test_ss_mgr_run_chi_truyen_o_cach_thuong(self):
        app = _app([])
        app._manual_be_step = mock.Mock(return_value=[])
        c = {"mode": SCALP, "be_price": 0.0, "be_plus": 0.2, "sl_usd": 5.0, "tp_usd": 0.0, "trail_usd": 0.0,
             "sl_price": 0.55, "trail_price": 0.35, "tp_price": 1.5, "reverse": False, "trail_from_tp": True,
             "loss_tp_price": 0.5}
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", c)
        kw = app._manual_be_step.call_args.kwargs
        self.assertEqual((kw["trail_from_tp"], kw["loss_tp_price"]), (1.5, 0.5))
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(c, reverse=True))
        kw = app._manual_be_step.call_args.kwargs
        self.assertEqual((kw["trail_from_tp"], kw["loss_tp_price"]), (0.0, 0.0))


class TestDangKy(unittest.TestCase):
    def test_du_6_buoc_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertIs(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_trail_from_tp"], False)
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_loss_tp_price"], "0")
        src = open(b.__file__, encoding="utf-8").read()
        for k in ("ssb_trail_from_tp", "ssb_loss_tp_price"):
            self.assertIn(k, b.PARAM_HELP_GUIDE)
            self.assertIn(k, b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
            self.assertIn(f'"{k}": self.{k}_var', src)
        self.assertIn("ssb_loss_tp_price", param_rules.NUMERIC_RULES)

    def test_doc_cau_hinh(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_trail_from_tp=True, ssb_loss_tp_price="0.5")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["trail_from_tp"], c["loss_tp_price"]), (True, 0.5))


if __name__ == "__main__":
    unittest.main()
