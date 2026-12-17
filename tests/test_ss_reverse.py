"""Siêu Scalp ĐẢO CHIỀU (ô ssb_reverse, 16/12/2026): SELL LIMIT trên + BUY LIMIT dưới, SL lệnh = ô TP an toàn,
TP lệnh = ô SL ban đầu; tắt ô = cách cũ BUY STOP + SELL STOP. Toàn bộ mock, không MT5 thật."""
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
from test_manual_be import _app  # noqa: E402
from test_ss_bot_mode import TestSieuScalp2Dau, VM  # noqa: E402

_fake = TestSieuScalp2Dau._fake_scalp_mt5
SCALP = b.KronosDesktopApp.SS_MODE_SCALP


def _cfg(rev, **kw):
    c = {"on": True, "symbol": "XAUUSDm", "mode": SCALP, "dist": 1.5, "pend_step": 0.2, "lot": 0.01,
         "sl_price": 15.0, "tp_price": 0.55, "trail_price": 0.35, "sl_usd": 5.0, "reverse": rev}
    c.update(kw)
    return c


class TestDocCauHinh(unittest.TestCase):
    def _read(self, rev):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_reverse=rev,
                    ssb_sl_price="0.55", ssb_tp_price="15.0")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        return app._ss_bot_cfg("XAUUSD")

    def test_bat_dao_chieu_thi_2_o_doi_vai(self):
        c = self._read(True)
        self.assertTrue(c["reverse"])
        self.assertEqual((c["sl_price"], c["tp_price"]), (15.0, 0.55))

    def test_tat_thi_giu_cach_cu(self):
        c = self._read(False)
        self.assertFalse(c["reverse"])
        self.assertEqual((c["sl_price"], c["tp_price"]), (0.55, 15.0))


class TestDatCap(unittest.TestCase):
    def _place(self, cfg):
        app = _app([])
        app._sigcopy_send_pending = mock.Mock(side_effect=[(True, SimpleNamespace(order=501), ""),
                                                           (True, SimpleNamespace(order=502), "")])
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.14, ask=4194.38)):
            msg = app._ss_place("XAUUSD", cfg, magic=VM, auto=True)
        reqs = [c.args[0] for c in app._sigcopy_send_pending.call_args_list]
        return app, msg, reqs

    def test_dao_chieu_dat_buy_limit_duoi_sell_limit_tren(self):
        app, msg, reqs = self._place(_cfg(True))
        buy, sell = reqs
        self.assertEqual((buy["type"], sell["type"]), (2, 3))
        self.assertEqual((buy["price"], sell["price"]), (4192.88, 4195.64))  # Ask - 1.5, Bid + 1.5
        self.assertEqual((buy["sl"], buy["tp"]), (4177.88, 4193.43))     # SL 15 dưới, TP 0.55 trên
        self.assertEqual((sell["sl"], sell["tp"]), (4210.64, 4195.09))   # SL 15 trên, TP 0.55 dưới
        pr = app._ss_pairs()[-1]
        self.assertTrue(pr.get("rev"))
        self.assertEqual((pr["buy"], pr["sell"]), (501, 502))
        self.assertIn("SELL LIMIT", msg)

    def test_dao_chieu_tp_nho_hon_spread_thi_chua_dat(self):
        app, msg, reqs = self._place(_cfg(True, tp_price=0.2))  # spread 0.24
        self.assertEqual(reqs, [])
        self.assertIn("nhỏ hơn spread", msg)

    def test_tat_dao_chieu_van_la_buy_stop_tren_sell_stop_duoi(self):
        app, _msg, reqs = self._place(_cfg(False, sl_price=0.55, tp_price=15.0))
        buy, sell = reqs
        self.assertEqual((buy["type"], sell["type"]), (4, 5))
        self.assertEqual((buy["price"], sell["price"]), (4195.88, 4192.64))
        self.assertFalse(app._ss_pairs()[-1].get("rev"))


class TestKeoLenhCho(unittest.TestCase):
    def _app(self, **extra):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_reverse=True, **extra)
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_modify_pending_order = mock.Mock(return_value=True)
        return app

    @staticmethod
    def _pair():
        pr = {"sym": "XAUUSDm", "buy": 501, "sell": 502, "filled": False, "auto": True, "pk": "XAUUSD",
              "scalp": True, "rev": True}
        o_buy = SimpleNamespace(ticket=501, price_open=4192.88, sl=4177.88, tp=4193.43)
        o_sell = SimpleNamespace(ticket=502, price_open=4195.64, sl=4210.64, tp=4195.09)
        return pr, {501: o_buy, 502: o_sell}

    def test_gia_tang_keo_buy_limit_len_khong_day_sell_limit(self):
        app = self._app()
        pr, pend = self._pair()
        with mock.patch.object(b, "mt5", _fake(None, bid=4194.80, ask=4195.00)):
            app._ss_trail_pending_pair(pr, pend, sync=True)
        calls = [c.args[1:] for c in app._ss_modify_pending_order.call_args_list]
        # BUY LIMIT 4192.88 -> 4193.50 (Ask - 1.5), SL/TP đi theo, giữ khoảng cách
        self.assertEqual(calls, [(501, 4193.5, 4178.5, 4194.05)])

    def test_gia_giam_keo_sell_limit_xuong_khong_ha_buy_limit(self):
        app = self._app()
        pr, pend = self._pair()
        with mock.patch.object(b, "mt5", _fake(None, bid=4193.50, ask=4193.70)):
            app._ss_trail_pending_pair(pr, pend, sync=True)
        calls = [c.args[1:] for c in app._ss_modify_pending_order.call_args_list]
        self.assertEqual(calls, [(502, 4195.0, 4210.0, 4194.45)])

    def test_keo_theo_mau_nen_do_keo_tren_xanh_keo_duoi(self):
        app = self._app(ssb_pend_candle=True)
        pr, _pend = self._pair()
        # 2 lệnh đều đang xa giá (cả 2 đều cần kéo): nến trước đỏ chỉ kéo SELL LIMIT (trên), xanh chỉ kéo BUY LIMIT (dưới)
        pend = {501: SimpleNamespace(ticket=501, price_open=4191.00, sl=4176.00, tp=4191.55),
                502: SimpleNamespace(ticket=502, price_open=4197.00, sl=4212.00, tp=4196.45)}
        for (o, c), want in (((4195.0, 4194.0), [502]), ((4194.0, 4195.0), [501])):
            app._ss_modify_pending_order.reset_mock()
            pr.pop("cc_m", None)
            fk = _fake(None, bid=4194.00, ask=4194.20)
            fk.TIMEFRAME_M1 = 1
            fk.copy_rates_from_pos = lambda s, tf, pos, n, o=o, c=c: [{"time": 160, "open": o, "close": c}]
            with mock.patch.object(b, "mt5", fk):
                app._ss_trail_pending_pair(pr, pend, sync=True)
            self.assertEqual([x.args[1] for x in app._ss_modify_pending_order.call_args_list], want)


class TestCauHinhVaLuatO(unittest.TestCase):
    def test_du_6_buoc_va_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertIs(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_reverse"], False)
        self.assertIn("ssb_reverse", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertIn("ssb_reverse", b.PARAM_HELP_GUIDE)
        src = open(b.__file__, encoding="utf-8").read()
        self.assertIn('"ssb_reverse": self.ssb_reverse_var', src)

    def _errs(self, rev, slp, tpp):
        cfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], ssb_mode=SCALP, ssb_reverse=rev,
                   ssb_sl_price=slp, ssb_tp_price=tpp, ssb_sl_usd="0")
        return [i for i in param_rules.validate_param_values(cfg) if i["level"] == "error"]

    def test_dao_chieu_bat_buoc_o_tp_cu_lam_sl(self):
        errs = self._errs(True, "0.55", "0")
        self.assertTrue(any("ssb_tp_price" in i["keys"] for i in errs))
        self.assertEqual(self._errs(True, "0", "15"), [])

    def test_cach_cu_van_bat_buoc_o_sl(self):
        errs = self._errs(False, "0", "15")
        self.assertTrue(any("ssb_sl_price" in i["keys"] for i in errs))



from test_manual_be import _pos  # noqa: E402


class TestTruotTpKhiAm(unittest.TestCase):
    """Đánh đảo chiều: không trượt SL khi dương; lệnh âm >= khoảng trượt thì TP bám giá cách khoảng trượt, chỉ đi về phía giá."""

    def _step(self, p, bid, ask, trail_tp=True):
        app = _app([p])
        app.SS_SL_MIN_GAP = 0.0
        with mock.patch.object(b, "mt5", _fake(None, bid=bid, ask=ask)):
            app._manual_be_step("XAUUSDm", 1e9, 0.2, act=True, trig_price=True, magics=app._ss_magic_set(),
                                st_key="XAUUSDm|ss", kind="ss", sl_price=15.0, trail_price=0.35, trail_tp=trail_tp)
        return [c.args for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "MANUAL_TRAIL"]

    def test_buy_am_du_khoang_truot_thi_keo_tp_ve_entry(self):
        # Mức âm đo theo Ask (đã trừ spread): Ask 4199.65 = âm 0.35 -> TP = Ask + 0.35 = đúng Entry, SL giữ nguyên
        p = _pos(801, magic=VM, price_open=4200.00, price_current=4199.45, sl=4185.00, tp=4200.55)
        calls = self._step(p, 4199.45, 4199.65)
        self.assertEqual([(c[3], c[4]) for c in calls], [(4185.0, 4200.0)])

    def test_spread_gian_luc_khop_khong_tu_kich_hoat(self):
        # Bid âm 0.40 nhưng chỉ do spread giãn 0.50 (Ask mới âm -0.10 so với Entry) -> chưa kéo TP
        p = _pos(806, magic=VM, price_open=4200.00, price_current=4199.60, sl=4185.00, tp=4200.55)
        self.assertEqual(self._step(p, 4199.60, 4199.90), [])
        p2 = _pos(807, typ=1, magic=VM, price_open=4200.00, price_current=4200.50, sl=4215.00, tp=4199.45)
        self.assertEqual(self._step(p2, 4200.10, 4200.50), [])

    def test_buy_am_chua_du_thi_chua_keo(self):
        p = _pos(802, magic=VM, price_open=4200.00, price_current=4199.80, sl=4185.00, tp=4200.55)
        self.assertEqual(self._step(p, 4199.80, 4200.00), [])

    def test_buy_tp_chi_ha_khong_nang(self):
        p = _pos(803, magic=VM, price_open=4200.00, price_current=4199.40, sl=4185.00, tp=4199.95)
        self.assertEqual(self._step(p, 4199.40, 4199.60), [])  # TP mới = Ask 4199.60 + 0.35 = TP đang có -> không đụng

    def test_lenh_duong_khong_truot_sl(self):
        p = _pos(804, magic=VM, price_open=4200.00, price_current=4200.50, sl=4185.00, tp=4200.55)
        self.assertEqual(self._step(p, 4200.50, 4200.70), [])
        # Cách cũ (không đảo chiều) vẫn trượt SL khi dương
        calls = self._step(p, 4200.50, 4200.70, trail_tp=False)
        self.assertEqual([c[3] for c in calls], [4200.15])

    def test_sell_am_du_khoang_truot_thi_nang_tp(self):
        p = _pos(805, typ=1, magic=VM, price_open=4200.00, price_current=4200.55, sl=4215.00, tp=4199.45)
        calls = self._step(p, 4200.35, 4200.55)
        self.assertEqual([(c[3], c[4]) for c in calls], [(4215.0, 4200.0)])  # đo theo Bid: TP = Bid - 0.35 = Entry

    def test_ss_mgr_run_truyen_co_dao_chieu(self):
        app = _app([])
        app._manual_be_step = mock.Mock(return_value=[])
        c = {"mode": SCALP, "be_price": 0.0, "be_plus": 0.2, "sl_usd": 5.0, "tp_usd": 0.0, "trail_usd": 0.0,
             "sl_price": 15.0, "trail_price": 0.35, "reverse": True}
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", c)
        self.assertTrue(app._manual_be_step.call_args.kwargs["trail_tp"])
        app._ss_mgr_run("XAUUSDm", "XAUUSDm|ss", dict(c, reverse=False))
        self.assertFalse(app._manual_be_step.call_args.kwargs["trail_tp"])


class TestTpDoiAmLaThua(unittest.TestCase):
    """Lịch sử lệnh (16/12/2026): chạm TP mà vẫn lỗ (TP đã bị kéo dưới Entry) phải là LOSS, không phải WIN."""

    def _classify(self, close_px, profit, comment):
        import time as _t
        t0 = int(_t.time()) - 120
        ein = SimpleNamespace(entry=0, type=0, price=4200.0, time=t0, position_id=1, symbol="XAUUSDm", volume=0.1,
                              profit=0.0, swap=0.0, commission=0.0, fee=0.0, comment="KR_EA_SS", magic=VM)
        eout = SimpleNamespace(entry=1, type=1, price=close_px, time=t0 + 5, position_id=1, symbol="XAUUSDm", volume=0.1,
                               profit=profit, swap=0.0, commission=0.0, fee=0.0, comment=comment, magic=VM)
        order = SimpleNamespace(position_id=1, sl=4198.20, tp=4201.50)
        fm = SimpleNamespace(DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_ENTRY_INOUT=2, DEAL_ENTRY_OUT_BY=3, DEAL_TYPE_BUY=0,
                             DEAL_TYPE_SELL=1, history_deals_get=lambda *a, **k: [ein, eout],
                             history_orders_get=lambda *a, **k: [order], last_error=lambda: (1, "Success"))
        app = _app([])
        with mock.patch.object(b, "mt5", fm), mock.patch.object(b, "MT5_AVAILABLE", True):
            res = app._get_closed_deals_by_range(symbol="XAUUSDm", use_cache=False, magic_scope="ALL", store_cache=False)
        self.assertEqual(len(res), 1)
        return res[0]

    def test_cham_tp_ma_lo_la_thua(self):
        cd = self._classify(4199.97, -0.30, "[tp 4199.97]")
        self.assertEqual(cd["category"], "LOSS")
        self.assertIn("TP ĐÃ DỜI - ĐÓNG LỖ", cd["status"])

    def test_cham_tp_co_lai_van_la_thang(self):
        cd = self._classify(4201.50, 15.0, "[tp 4201.50]")
        self.assertEqual(cd["category"], "WIN")


class TestGoVon(unittest.TestCase):
    """Ô Gỡ vốn Mục 8 (16/12/2026): sổ lỗ trong ngày còn lỗ -> cặp mới đặt TP = % TP cài đặt; gỡ xong TP như cài đặt."""

    @staticmethod
    def _deals(rows):
        import time as _t
        t0 = int(_t.time()) - 600
        out = []
        for i, (magic, pnl) in enumerate(rows):
            pid = 100 + i
            out.append(SimpleNamespace(entry=0, type=0, price=4200.0, time=t0 + i * 10, position_id=pid, symbol="XAUUSDm",
                                       volume=0.1, profit=0.0, swap=0.0, commission=0.0, fee=0.0, magic=magic, ticket=pid * 2))
            out.append(SimpleNamespace(entry=1, type=1, price=4200.0, time=t0 + i * 10 + 5, position_id=pid, symbol="XAUUSDm",
                                       volume=0.1, profit=pnl, swap=0.0, commission=0.0, fee=0.0, magic=magic, ticket=pid * 2 + 1))
        return out

    def _debt(self, rows):
        app = _app([])
        fm = SimpleNamespace(DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_ENTRY_INOUT=2, DEAL_ENTRY_OUT_BY=3,
                             history_deals_get=lambda *a, **k: self._deals(rows), last_error=lambda: (1, "Success"))
        with mock.patch.object(b, "mt5", fm):
            return app._ss_recover_debt("XAUUSDm")

    def test_so_lo_cong_thua_tru_thang_khong_am(self):
        # Thắng 2$ trước (sổ vẫn 0), thua 3$ -> 3, thắng 1$ -> 2; lệnh Magic khác (lỗ 10$) không tính
        self.assertAlmostEqual(self._debt([(VM, 2.0), (VM, -3.0), (12345, -10.0), (VM, 1.0)]), 2.0)
        self.assertAlmostEqual(self._debt([(VM, -3.0), (VM, 5.0)]), 0.0)

    def _cfg_app(self, debt):
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        app._ss_recover_debt = mock.Mock(return_value=debt)
        return app

    def test_con_lo_thi_tp_giam_theo_phan_tram(self):
        app = self._cfg_app(2.0)
        out = app._ss_recover_cfg("XAUUSD", "XAUUSDm", _cfg(True, tp_price=1.5, recover=True, recover_pct=50.0))
        self.assertAlmostEqual(out["tp_price"], 0.75)

    def test_go_xong_hoac_tat_thi_tp_nhu_cai_dat(self):
        app = self._cfg_app(0.0)
        out = app._ss_recover_cfg("XAUUSD", "XAUUSDm", _cfg(True, tp_price=1.5, recover=True, recover_pct=50.0))
        self.assertEqual(out["tp_price"], 1.5)
        app = self._cfg_app(5.0)
        out = app._ss_recover_cfg("XAUUSD", "XAUUSDm", _cfg(True, tp_price=1.5, recover=False, recover_pct=50.0))
        self.assertEqual(out["tp_price"], 1.5)
        app._ss_recover_debt.assert_not_called()

    def test_keo_lenh_cho_giu_tp_da_ha(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        app._ss_modify_pending_order = mock.Mock(return_value=True)
        pr = {"sym": "XAUUSDm", "buy": 601, "sell": 602, "filled": False, "auto": True, "pk": "XAUUSD", "scalp": True}
        pend = {601: SimpleNamespace(ticket=601, price_open=4196.00, sl=4195.45, tp=4203.50),
                602: SimpleNamespace(ticket=602, price_open=4190.00, sl=4190.55, tp=4182.50)}
        with mock.patch.object(b, "mt5", _fake(None, bid=4193.80, ask=4194.00)):
            app._ss_trail_pending_pair(pr, pend, sync=True)
        calls = [c.args[1:] for c in app._ss_modify_pending_order.call_args_list]
        # BUY STOP 4196.00 -> 4195.50 (Ask + 1.5), SELL STOP 4190.00 -> 4192.30 (Bid - 1.5); TP giữ khoảng 7.5 đã hạ (không trả về 15)
        self.assertEqual(calls, [(601, 4195.5, 4194.95, 4203.0), (602, 4192.3, 4192.85, 4184.8)])

    def test_dang_ky_du_cho(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertFalse(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_recover"])
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_recover_pct"], "50")
        for k in ("ssb_recover", "ssb_recover_pct"):
            self.assertIn(k, b.PARAM_HELP_GUIDE)
            self.assertIn(k, b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertEqual(param_rules.PARENT_OF["ssb_recover_pct"], "ssb_recover")
        bad = param_rules.validate_param_values({"ssb_recover": True, "ssb_recover_pct": "150"})
        self.assertTrue(any("ssb_recover_pct" in i["keys"] for i in bad))
        # Cha tắt -> ô con không kiểm tra
        self.assertFalse(param_rules.validate_param_values({"ssb_recover": False, "ssb_recover_pct": "150"}))


if __name__ == "__main__":
    unittest.main()
