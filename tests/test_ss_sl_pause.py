"""Siêu Scalp (17/12/2026, người dùng yêu cầu): ô 'Chạm hết SL thì nghỉ (phút)' (ssb_sl_pause_mins) + Mục 8 sắp xếp theo nhóm.
Toàn bộ mock, không MT5 thật."""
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
from test_ss_bot_mode import VM  # noqa: E402


class TestNghiSauKhiChamHetSl(unittest.TestCase):
    T = 1_700_000_000

    def _mt5(self, tick_t, deals):
        return SimpleNamespace(symbol_info_tick=lambda s: SimpleNamespace(time=tick_t, bid=1.0, ask=1.1),
                               symbol_info=lambda s: SimpleNamespace(digits=2),
                               history_deals_get=lambda a, b_: deals,
                               DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_ENTRY_INOUT=2, DEAL_ENTRY_OUT_BY=3, DEAL_TYPE_BUY=0)

    def _deals(self, entry, exit_, typ=0, magic=VM, close_t=None):
        close_t = self.T if close_t is None else close_t
        return [SimpleNamespace(position_id=77, entry=0, time=close_t - 60, price=entry, type=typ, magic=magic,
                                symbol="XAUUSDm", ticket=770),
                SimpleNamespace(position_id=77, entry=1, time=close_t, price=exit_, type=1 - typ, magic=magic,
                                symbol="XAUUSDm", ticket=771)]

    def _app(self):
        app = _app([])
        app.profile_ctx = {"XAUUSD": {}}
        app.log_error = mock.Mock()
        return app

    CFG = {"sl_pause_mins": 15.0, "sl_price": 3.0}

    def test_buy_cham_het_sl_thi_nghi_dung_so_phut(self):
        app = self._app()
        d = self._deals(4200.0, 4196.9)  # lỗ 3.1 >= 90% của 3
        with mock.patch.object(b, "mt5", self._mt5(self.T + 5, d)):
            self.assertTrue(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))
        self.assertTrue(any("chạm hết SL" in str(c.args[0]) for c in app.log.call_args_list))
        with mock.patch.object(b, "mt5", self._mt5(self.T + 14 * 60, d)):
            self.assertTrue(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))
        with mock.patch.object(b, "mt5", self._mt5(self.T + 15 * 60 + 1, d)):
            app.profile_ctx["XAUUSD"]["_ss_slp_read_ts"] = -1e9
            self.assertFalse(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))

    def test_sell_cham_het_sl(self):
        app = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T + 5, self._deals(4200.0, 4202.8, typ=1))):
            self.assertTrue(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))  # lỗ 2.8 >= 2.7

    def test_lo_nho_lenh_tay_hoac_tat_o_thi_khong_nghi(self):
        app = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T + 5, self._deals(4200.0, 4198.0))):  # lỗ 2.0 < 2.7
            self.assertFalse(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))
        app2 = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T + 5, self._deals(4200.0, 4196.0, magic=0))):
            self.assertFalse(app2._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))
        app3 = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T + 5, self._deals(4200.0, 4196.0))):
            self.assertFalse(app3._ss_sl_pause_block("XAUUSD", "XAUUSDm", dict(self.CFG, sl_pause_mins=0.0)))

    def test_lenh_da_xet_khong_xet_lai(self):
        app = self._app()
        d = self._deals(4200.0, 4198.0)
        with mock.patch.object(b, "mt5", self._mt5(self.T + 5, d)):
            self.assertFalse(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))
        self.assertEqual(app.profile_ctx["XAUUSD"]["_ss_slp_seen"], 771)

    def test_dong_qua_lau_thi_khong_nghi(self):
        app = self._app()
        with mock.patch.object(b, "mt5", self._mt5(self.T + 16 * 60, self._deals(4200.0, 4196.0))):
            self.assertFalse(app._ss_sl_pause_block("XAUUSD", "XAUUSDm", self.CFG))


class TestDangKy(unittest.TestCase):
    def test_du_6_buoc_mac_dinh_tat(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["ssb_sl_pause_mins"], "0")
        self.assertIn("ssb_sl_pause_mins", b.KronosDesktopApp.SETTINGS_SECTION_MAP[8][1])
        self.assertIn("ssb_sl_pause_mins", b.PARAM_HELP_GUIDE)
        with open(b.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"ssb_sl_pause_mins": self.ssb_sl_pause_mins_var', src)
        self.assertEqual(param_rules.validate_param_values({"ssb_sl_pause_mins": "0"}), [])
        self.assertTrue(param_rules.validate_param_values({"ssb_sl_pause_mins": "-1"}))
        # Mục 8 có các nhóm tiêu đề
        for g in ("CÁCH ĐẶT LỆNH CHỜ", "SL VÀ TP KHI KHỚP", "GỒNG LỆNH VÀ TRƯỢT SL", "DỜI SL VỀ ENTRY + BE+",
                  "NGHỈ GIỮA CÁC LỆNH", "GỠ VỐN"):
            self.assertIn(f'_grp8(scalp_frame', src)
            self.assertIn(f'"{g}"', src)

    def test_cfg_doc_o(self):
        app = _app([])
        pcfg = dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"], symbol="XAUUSDm", ssb_sl_pause_mins="10")
        app._get_profile_cfg = mock.Mock(return_value=pcfg)
        self.assertEqual(app._ss_bot_cfg("XAUUSD")["sl_pause_mins"], 10.0)


if __name__ == "__main__":
    unittest.main()
