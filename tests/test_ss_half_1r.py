"""Siêu Scalp (17/12/2026, người dùng duyệt): ô 'Chốt 50% tại 1R, nửa còn lại giữ SL cũ tới mốc TP' (ssb_half_1r):
lãi đủ 1R -> đóng nửa khối lượng 1 lần; nửa còn lại không dời SL về Entry (near_be / hold_be bỏ qua), chỉ trượt SL khi giá
chạm mốc TP. Toàn bộ mock, không MT5 thật."""
import json
import os
import sys
import tempfile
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
TT = 1_700_000_042


def _p(ticket, vol=0.04, **kw):
    p = _pos(ticket, magic=VM, **kw)
    p.volume = vol
    p.time = TT - 30
    return p


class TestChot50(unittest.TestCase):
    def _step(self, p, bid, ask, half=True, app=None, **kw):
        app = app or _app([p])
        app.SS_SL_MIN_GAP = 0.0
        args = dict(act=True, trig_price=True, magics=app._ss_magic_set(), st_key="XAUUSDm|ss", kind="ss",
                    sl_price=3.0, trail_price=0.15, half_1r=half)
        args.update(kw)
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask, tick_time=TT)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, **args)
        calls = app._dispatch_pos_action_async.call_args_list
        halves = [c.args[3] for c in calls if c.args[0][0] == "SS_HALF"]
        sls = [c.args[3] for c in calls if c.args[0][0] == "MANUAL_TRAIL" and c.args[3] != p.sl]
        return halves, sls, app

    def test_lai_du_1r_thi_chot_nua_khoi_luong(self):
        p = _p(951, price_open=4201.00, price_current=4204.10, sl=4198.00, tp=0.0)
        halves, sls, _ = self._step(p, 4204.10, 4204.30)
        self.assertEqual((halves, sls), ([0.02], []))
        p2 = _p(952, vol=0.05, typ=1, price_open=4199.00, price_current=4195.90, sl=4202.00, tp=0.0)
        self.assertEqual(self._step(p2, 4195.70, 4195.90)[0], [0.02])

    def test_chua_du_1r_hoac_tat_o_thi_khong_chot(self):
        p = _p(953, price_open=4201.00, price_current=4203.80, sl=4198.00, tp=0.0)
        self.assertEqual(self._step(p, 4203.80, 4204.00)[0], [])
        p2 = _p(954, price_open=4201.00, price_current=4204.10, sl=4198.00, tp=0.0)
        self.assertEqual(self._step(p2, 4204.10, 4204.30, half=False)[0], [])

    def test_lot_001_khong_chia_doi(self):
        p = _p(955, vol=0.01, price_open=4201.00, price_current=4204.10, sl=4198.00, tp=0.0)
        halves, _, app = self._step(p, 4204.10, 4204.30)
        self.assertEqual(halves, [])
        self.assertTrue(any("không chia đôi" in str(c.args[0]) for c in app.log.call_args_list))

    def test_chua_chot_nua_giu_sl_ban_dau_ke_ca_qua_moc_tp(self):
        # Người dùng báo 17/12: mốc TP 2 giá < 1R 3 giá làm bot trượt SL trước 1R -> giờ bỏ mốc TP, giữ SL tới khi chốt nửa
        p = _p(958, price_open=4201.00, price_current=4202.50, sl=4198.00, tp=0.0)
        p.comment = "KR_SS T2.0"
        self.assertEqual(self._step(p, 4202.50, 4202.70, half=False, trail_from_tp=2.0)[1], [])  # tắt ô: chưa tới mốc
        p.price_current = 4203.20
        self.assertEqual(self._step(p, 4203.20, 4203.40, half=False, trail_from_tp=2.0)[1], [4203.05])  # tắt ô: qua mốc trượt
        app = _app([p])
        self.assertEqual(self._step(p, 4202.90, 4203.10, app=app, trail_from_tp=2.0)[:2], ([], []))  # bật ô, chưa 1R: giữ SL

    def test_chot_nua_roi_khong_truot_sl_2r_ve_entry(self):
        p = _p(956, vol=0.02, price_open=4201.00, price_current=4205.00, sl=4198.00, tp=4251.0)
        app = _app([p])
        app._mm_managed_map()["956"] = {"sym": "XAUUSDm", "sl": 4198.0, "tp": 4251.0, "pend": [], "v0": 0.04}
        self.assertEqual(self._step(p, 4205.00, 4205.20, app=app, half_be_r=2.0)[:2], ([], []))  # chưa 2R: giữ SL
        p.price_current = 4207.10
        app._dispatch_pos_action_async.reset_mock()
        halves, sls, app = self._step(p, 4207.10, 4207.30, app=app, half_be_r=2.0)
        self.assertEqual((halves, sls), ([], [4201.20]))  # 2R -> Entry + BE+ 0.2
        self.assertTrue(any("lãi đủ 2R" in str(c.kwargs.get("log_msg")) for c in app._dispatch_pos_action_async.call_args_list))
        # 2R tắt (0): giữ SL ban đầu
        app2 = _app([p])
        app2._mm_managed_map()["956"] = {"sym": "XAUUSDm", "sl": 4198.0, "tp": 4251.0, "pend": [], "v0": 0.04}
        self.assertEqual(self._step(p, 4207.10, 4207.30, app=app2, half_be_r=0.0)[:2], ([], []))

    def test_gan_tp_cho_lenh_chua_co_tp(self):
        p = _p(961, price_open=4201.00, price_current=4202.00, sl=4198.00, tp=0.0)
        app = _app([p])
        self._step(p, 4202.00, 4202.20, app=app, half_tp_price=50.0)
        tps = [(c.args[3], c.args[4]) for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "MANUAL_TRAIL"]
        self.assertEqual(tps, [(4198.00, 4251.0)])
        # đã có TP (kể cả TP giảm lỗ) thì giữ; ô TP = 0 thì không gắn
        p2 = _p(962, price_open=4201.00, price_current=4200.00, sl=4198.00, tp=4200.80)
        app2 = _app([p2])
        self._step(p2, 4200.00, 4200.20, app=app2, half_tp_price=50.0)
        self.assertEqual(app2._dispatch_pos_action_async.call_count, 0)
        app3 = _app([p])
        self._step(p, 4202.00, 4202.20, app=app3)
        self.assertEqual(app3._dispatch_pos_action_async.call_count, 0)

    def test_nua_con_lai_bo_qua_near_be_va_hold_be(self):
        p = _p(957, vol=0.02, price_open=4201.00, price_current=4201.60, sl=4198.00, tp=0.0)
        p.time = TT - 3600
        app = _app([p])
        app._mm_managed_map()["957"] = {"sym": "XAUUSDm", "sl": 4198.0, "tp": 0.0, "pend": [], "half": True}
        app._ss_near_prev_entry = mock.Mock(return_value=True)
        halves, sls, _ = self._step(p, 4201.60, 4201.80, app=app, trail_price=0.0, near_be_price=1.5, hold_be_mins=5.0)
        self.assertEqual((halves, sls), ([], []))
        self.assertEqual(app._dispatch_pos_action_async.call_count, 0)  # cũng không kéo TP về Entry


class TestHamChot(unittest.TestCase):
    def _app(self, live_vol):
        live = _p(961, vol=live_vol, price_open=4201.0, price_current=4204.1, sl=4198.0)
        app = _app([live])
        app._close_single_pos = mock.Mock(return_value=(True, "ok"))
        app._mm_managed_map()["961"] = {"sym": "XAUUSDm", "sl": 4198.0, "tp": 0.0, "pend": []}
        return app

    def test_dong_nua_va_ghi_da_chot(self):
        app = self._app(0.04)
        with mock.patch.object(b, "mt5", _fake(None)):
            ok, _ = app._ss_half_close(_p(961, vol=0.04, price_open=4201.0), 0.02, "XAUUSDm", 2, "Bot 2 đầu")
        self.assertTrue(ok)
        part, reason = app._close_single_pos.call_args.args[0], app._close_single_pos.call_args.kwargs["reason"]
        self.assertEqual((part.ticket, part.volume, reason), (961, 0.02, "SSH"))
        self.assertTrue(app._mm_managed_map()["961"]["half"])

    def test_khoi_luong_da_giam_thi_khong_dong_nua(self):
        app = self._app(0.02)
        with mock.patch.object(b, "mt5", _fake(None)):
            ok, _ = app._ss_half_close(_p(961, vol=0.04, price_open=4201.0), 0.02, "XAUUSDm", 2, "Bot 2 đầu")
        self.assertFalse(ok)
        app._close_single_pos.assert_not_called()
        self.assertTrue(app._mm_managed_map()["961"]["half"])

    def test_luu_va_nap_lai_v0_half(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "mm.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"5": {"sym": "XAUUSDm", "sl": 1.0, "tp": 0.0, "pend": [], "v0": 0.04, "half": True}}, f)
            app = _app([])
            app._mm_managed_path = path
            rec = app._mm_managed_map()["5"]
            self.assertEqual((rec["v0"], rec["half"]), (0.04, True))


class TestVaoTiepSauChot50(unittest.TestCase):
    def _run(self, positions, half=True, recs=None):
        app = _app(positions)
        app.profile_ctx = {"XAUUSD": {}}
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_cooldown_sec="0", ssb_half_1r=half)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_place = mock.Mock(return_value="đã đặt")
        app._paper_on = mock.Mock(return_value=True)
        for k, r in (recs or {}).items():
            app._mm_managed_map()[k] = r
        with mock.patch.object(b, "mt5", _fake(None, tick_time=TT)):
            app._ss_auto_step("XAUUSD", "XAUUSDm", "M5")
        return app

    def test_da_chot_nua_thi_dat_cap_moi(self):
        p = _p(971, vol=0.02, price_open=4201.0, sl=4198.0, tp=0.0)
        rec = {"971": {"sym": "XAUUSDm", "sl": 4198.0, "tp": 0.0, "pend": [], "v0": 0.04}}
        self.assertEqual(self._run([p], recs=rec)._ss_place.call_count, 1)

    def test_chua_chot_nua_hoac_tat_o_thi_cho(self):
        p = _p(972, vol=0.04, price_open=4201.0, sl=4198.0, tp=0.0)
        rec = {"972": {"sym": "XAUUSDm", "sl": 4198.0, "tp": 0.0, "pend": [], "v0": 0.04}}
        self.assertEqual(self._run([p], recs=rec)._ss_place.call_count, 0)
        p2 = _p(973, vol=0.02, price_open=4201.0, sl=4198.0, tp=0.0)
        rec2 = {"973": {"sym": "XAUUSDm", "sl": 4198.0, "tp": 0.0, "pend": [], "half": True}}
        self.assertEqual(self._run([p2], half=False, recs=rec2)._ss_place.call_count, 0)
        # 1 lệnh đã chốt nửa + 1 lệnh chưa: chờ
        both = dict(rec2, **rec)
        self.assertEqual(self._run([p2, p], recs=both)._ss_place.call_count, 0)


class TestDangKy(unittest.TestCase):
    def test_du_6_buoc_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertIs(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_half_1r"], False)
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_half_be_r"], "2")
        self.assertIn("ssb_half_be_r", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertIn("ssb_half_be_r", b.PARAM_HELP_GUIDE)
        self.assertEqual(param_rules.PARENT_OF["ssb_half_be_r"], "ssb_half_1r")
        self.assertIn("ssb_half_1r", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertIn("ssb_half_1r", b.PARAM_HELP_GUIDE)
        self.assertNotIn("\n", b.PARAM_HELP_GUIDE["ssb_half_1r"]["what_is_it"])
        with open(b.__file__, encoding="utf-8") as f:
            self.assertIn('"ssb_half_1r": self.ssb_half_1r_var', f.read())
        self.assertEqual(param_rules.validate_param_values({"ssb_half_1r": True}), [])

    def test_cfg_va_ss_mgr_run(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_half_1r=True)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertTrue(c["half_1r"])
        app._manual_be_step = mock.Mock(return_value=[])
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(c, mode=b.KronosDesktopApp.SS_MODE_SCALP))
        self.assertTrue(app._manual_be_step.call_args.kwargs["half_1r"])
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(c, mode="khác"))
        self.assertFalse(app._manual_be_step.call_args.kwargs["half_1r"])

    def test_ap_dung_ngay_ca_lenh_dang_mo(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_near_be=True, ssb_hold_be_mins="5")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        frozen = app._ss_bot_cfg("XAUUSD")
        app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss", rows=[{"x": 1}], used=frozen)  # đang có lệnh: chụp thông số
        pcfg.update(ssb_half_1r=True, ssb_dist="9")
        c = app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss")
        self.assertEqual((c["half_1r"], c["near_be"], c["hold_be_mins"], c["trail_price"], c["half_be_r"]),
                         (True, False, 0.0, 0.0, 2.0))
        self.assertEqual(c["dist"], frozen["dist"])  # ô khác vẫn giữ bản chụp
        pcfg["ssb_half_1r"] = False
        self.assertIs(app._ss_mgr_cfg("XAUUSD", "XAUUSDm|ss"), app._ss_frozen_cfg["XAUUSDm|ss"])

    def test_bat_o_thi_bo_near_be_va_hold_be(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_near_be=True, ssb_hold_be_mins="5")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["near_be"], c["hold_be_mins"]), (True, 5.0))
        pcfg.update(ssb_half_1r=True, ssb_trail_from_tp=True)
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["near_be"], c["hold_be_mins"], c["half_1r"], c["tp_price"], c["trail_from_tp"],
                          c["trail_price"], c["half_be_r"]), (False, 0.0, True, 15.0, False, 0.0, 2.0))
        pcfg["ssb_reverse"] = True  # đánh đảo chiều: ô không dùng
        c = app._ss_bot_cfg("XAUUSD")
        self.assertEqual((c["half_1r"], c["near_be"]), (False, True))


class TestLamMo(unittest.TestCase):
    class _Var:
        def __init__(self, v):
            self.v, self.cbs = v, []

        def get(self):
            return self.v

        def set(self, v):
            self.v = v
            for cb in self.cbs:
                cb()

        def trace_add(self, _m, cb):
            self.cbs.append(cb)

        def __str__(self):
            return "v%d" % id(self)

    def _state(self, w):
        return w.config.call_args.kwargs["state"]

    def test_o_chot_50_bat_thi_2_o_keo_entry_mo(self):
        app = object.__new__(b.KronosDesktopApp)
        half, near, near_px, hold = self._Var(False), self._Var(True), self._Var("1.5"), self._Var("5")
        ws = {str(v): (mock.Mock(), mock.Mock()) for v in (near, near_px, hold)}
        app._param_rows = ws
        app._bind_param_children(near, [near_px], block_var=half)
        app._bind_param_children(half, [near, hold], invert=True)
        w_near, w_px, w_hold = ws[str(near)][1], ws[str(near_px)][1], ws[str(hold)][1]
        self.assertEqual([self._state(w) for w in (w_near, w_px, w_hold)], ["normal"] * 3)
        half.set(True)
        self.assertEqual([self._state(w) for w in (w_near, w_px, w_hold)], ["disabled"] * 3)
        ws[str(near)][0].pack_configure.assert_not_called()  # ô bị thay thế không thụt lề
        half.set(False)
        near.set(False)
        self.assertEqual([self._state(w) for w in (w_near, w_px, w_hold)], ["normal", "disabled", "normal"])


if __name__ == "__main__":
    unittest.main()
