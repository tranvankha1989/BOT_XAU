"""Siêu Scalp (17/12/2026, người dùng yêu cầu): ô 'Tách 2 lệnh' (ssb_split2): mỗi bên 2 lệnh chờ nửa lot, lệnh A không TP,
giữ SL tới 1R rồi trượt SL bám giá; lệnh B không trượt SL, lãi N R thì SL về Entry + BE+, chờ TP. Toàn bộ mock, không MT5 thật."""
import os
import sys
import time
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
from test_stop_pair import _fake_mt5  # noqa: E402

_fake = TestSieuScalp2Dau._fake_scalp_mt5
SCALP = b.KronosDesktopApp.SS_MODE_SCALP
TT = 1_700_000_042


def _cfg(**kw):
    c = {"on": True, "symbol": "XAUUSDm", "mode": SCALP, "dist": 1.5, "pend_step": 0.2, "lot": 0.05,
         "sl_price": 3.0, "tp_price": 50.0, "trail_price": 0.35, "sl_usd": 5.0, "reverse": False,
         "trail_from_tp": False, "split2": True}
    c.update(kw)
    return c


class TestDatLenh(unittest.TestCase):
    def _place(self, cfg, n=4):
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=501 + i), "") for i in range(n)])
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.14, ask=4194.38)):
            msg = app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        return [c.args[0] for c in app._sigcopy_send_pending.call_args_list], app, msg

    def test_moi_ben_2_lenh_nua_lot(self):
        reqs, app, msg = self._place(_cfg())
        self.assertEqual([r["volume"] for r in reqs], [0.02, 0.03, 0.02, 0.03])
        self.assertEqual([r["comment"] for r in reqs], ["KR_SS A", "KR_SS B"] * 2)
        self.assertEqual([r["price"] for r in reqs], [4195.88, 4195.88, 4192.64, 4192.64])
        self.assertEqual([r["tp"] for r in reqs], [0.0, 4245.88, 0.0, 4142.64])  # lệnh A không TP
        self.assertEqual(reqs[0]["sl"], reqs[1]["sl"])
        pr = app._ss_list[0]
        self.assertEqual((pr["buy"], pr["buy2"], pr["sell"], pr["sell2"], pr["split"]), (501, 502, 503, 504, True))
        mg = app._mm_managed_map()
        self.assertEqual([mg[str(t)]["leg"] for t in (501, 502, 503, 504)], ["A", "B", "A", "B"])
        self.assertIn("tách 2 lệnh", msg)
        self.assertEqual(app._ss_wait_set(), {501, 502, 503, 504})

    def test_lot_nho_hoac_khong_truot_thi_nhu_thuong(self):
        for cfg in (_cfg(lot=0.01), _cfg(trail_price=0.0), _cfg(split2=False), _cfg(reverse=True)):
            reqs, app, _ = self._place(cfg, n=2)
            self.assertEqual(len(reqs), 2)
            self.assertNotIn("split", app._ss_list[0])
            self.assertNotIn("buy2", app._ss_list[0])


class TestOco(unittest.TestCase):
    def test_khop_1_ben_huy_2_lenh_ben_kia_cho_lenh_cung_ben(self):
        app = _app([_pos(111, sl=3996.2, tp=0.0)])
        app._ss_list = [{"sym": "XAUUSDm", "buy": 111, "buy2": 112, "sell": 221, "sell2": 222, "filled": False, "split": True}]
        app._cm_protected = mock.Mock(return_value=set())
        pend = [SimpleNamespace(ticket=t) for t in (112, 221, 222)]
        with mock.patch.object(b, "mt5", _fake_mt5({"XAUUSDm": pend}, {})):
            app._ss_tick()
        rm = sorted(c.args[0][1] for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "SS_RM")
        self.assertEqual(rm, [221, 222])  # lệnh B cùng bên (112) được chờ khớp nốt
        self.assertEqual(app._ss_list[0]["fside"], "buy")
        # quá SS_LEG_WAIT_SEC giây mà 112 vẫn chưa khớp -> hủy
        app._ss_list[0]["fill_t"] = time.monotonic() - 10
        app._dispatch_pos_action_async.reset_mock()
        with mock.patch.object(b, "mt5", _fake_mt5({"XAUUSDm": pend}, {})):
            app._ss_tick()
        rm = sorted(c.args[0][1] for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "SS_RM")
        self.assertIn(112, rm)

    def test_huy_cap_huy_ca_4_lenh(self):
        app = _app([])
        app._ss_list = [{"sym": "XAUUSDm", "buy": 111, "buy2": 112, "sell": 221, "sell2": 222, "filled": False,
                         "split": True, "auto": True, "pk": "XAUUSD"}]
        app._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, ""))
        with mock.patch.object(b, "mt5", _fake_mt5()):
            app._ss_cancel("XAUUSD", {"symbol": "XAUUSDm"}, auto_only=True)
        self.assertEqual(sorted(c.args[0]["order"] for c in app._send_mt5_order_with_retry.call_args_list), [111, 112, 221, 222])
        self.assertEqual(app._ss_list, [])


class TestQuanLy(unittest.TestCase):
    def _step(self, p, bid, ask, leg, app=None, **kw):
        app = app or _app([p])
        app.SS_SL_MIN_GAP = 0.0
        app._mm_managed_map()[str(p.ticket)] = {"sym": "XAUUSDm", "sl": p.sl, "tp": p.tp, "pend": [], "leg": leg}
        args = dict(act=True, trig_price=True, magics=app._ss_magic_set(), st_key="XAUUSDm|ss", kind="ss",
                    sl_price=3.0, trail_price=0.15, split2=True, split_be_r=2.0, split_tp=50.0)
        args.update(kw)
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask, tick_time=TT)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, **args)
        calls = app._dispatch_pos_action_async.call_args_list
        halves = [c for c in calls if c.args[0][0] == "SS_HALF"]
        sls = [c.args[3] for c in calls if c.args[0][0] == "MANUAL_TRAIL" and c.args[3] != p.sl]
        return halves, sls, app

    def _p(self, ticket, cur, vol=0.02):
        p = _pos(ticket, magic=VM, price_open=4201.00, price_current=cur, sl=4198.00, tp=0.0)
        p.volume = vol
        p.time = TT - 30
        p.comment = "KR_SS"
        return p

    def test_lenh_a_giu_sl_toi_1r_roi_truot(self):
        p = self._p(961, 4203.00)
        self.assertEqual(self._step(p, 4203.00, 4203.20, "A")[:2], ([], []))  # lãi 2 giá < 1R 3 giá: giữ SL
        p.price_current = 4204.10
        self.assertEqual(self._step(p, 4204.10, 4204.30, "A")[:2], ([], [4203.95]))  # qua 1R: trượt SL bám giá

    def test_lenh_b_khong_truot_khong_chot_nua_2r_ve_entry(self):
        p = self._p(962, 4204.10, vol=0.03)
        p.tp = 4251.0
        self.assertEqual(self._step(p, 4204.10, 4204.30, "B")[:2], ([], []))
        p.price_current = 4207.10
        self.assertEqual(self._step(p, 4207.10, 4207.30, "B")[:2], ([], [4201.2]))

    def test_lenh_b_chua_co_tp_thi_gan_tp(self):
        p = self._p(963, 4202.00, vol=0.03)
        _h, _s, app = self._step(p, 4202.00, 4202.20, "B")
        tps = [c.args[4] for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "MANUAL_TRAIL"]
        self.assertEqual(tps, [4251.0])

    def test_lenh_khong_vai_nhu_thuong(self):
        p = self._p(964, 4202.00)
        self.assertEqual(self._step(p, 4202.00, 4202.20, None)[1], [4201.85])  # trượt SL ngay như cũ

    def test_vai_doc_tu_comment(self):
        app = _app([])
        self.assertEqual(app._ss_leg(SimpleNamespace(ticket=1, comment="KR_SS B")), "B")
        self.assertIsNone(app._ss_leg(SimpleNamespace(ticket=2, comment="KR_SS T1.5")))


class TestCauHinh(unittest.TestCase):
    def test_dang_ky_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertIs(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_split2"], False)
        self.assertIn("ssb_split2", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertIn("ssb_split2", b.PARAM_HELP_GUIDE)
        with open(b.__file__, encoding="utf-8") as f:
            self.assertIn('"ssb_split2": self.ssb_split2_var', f.read())
        self.assertEqual(param_rules.validate_param_values({"ssb_split2": True}), [])

    def test_cfg_thay_o_chot_50(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_split2=True, ssb_half_1r=True,
                    ssb_near_be=True, ssb_hold_be_mins="5", ssb_trail_from_tp=True)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["split2"], c["half_1r"], c["near_be"], c["hold_be_mins"], c["trail_from_tp"]),
                         (True, False, False, 0.0, False))
        self.assertGreater(c["trail_price"], 0)
        self.assertEqual(c["split_be_r"], 2.0)
        app._manual_be_step = mock.Mock(return_value=[])
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(c, mode=SCALP))
        kw = app._manual_be_step.call_args.kwargs
        self.assertEqual((kw["split2"], kw["split_be_r"], kw["half_1r"]), (True, 2.0, False))
        pcfg["ssb_reverse"] = True
        self.assertFalse(app._ss_bot_cfg("XAUUSD")["split2"])


if __name__ == "__main__":
    unittest.main()
