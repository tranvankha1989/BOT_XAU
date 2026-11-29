"""Test lệnh vào tay tự dời SL về BE+ (manual_be, 29/11/2026): lệnh Magic = 0 có SL, lãi đạt manual_be_trigger_r x 1R
-> dời SL về Entry + be_plus_price đúng 1 lần; lệnh không SL, lệnh bot, lệnh EA khác không bị đụng. Toàn bộ mock, không MT5 thật."""
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import mt5_scalping_bot as b  # noqa: E402

FAKE_MT5 = SimpleNamespace(POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1,
                           symbol_info=lambda s: SimpleNamespace(digits=2))
BUY, SELL = 0, 1
CFG = {"manual_be": True, "manual_be_trigger_r": "1.0", "be_plus_price": "0.2"}


def _pos(ticket, typ=BUY, price_open=3800.0, price_current=3803.0, sl=3797.0, tp=3810.0, magic=0):
    return SimpleNamespace(ticket=ticket, type=typ, price_open=price_open, price_current=price_current,
                           sl=sl, tp=tp, magic=magic, symbol="XAUUSDm", profit=1.0)


def _app(positions):
    app = object.__new__(b.KronosDesktopApp)
    app._mt5_lock = threading.RLock()
    app.profile_ctx = {"XAUUSD": {}}
    app.log = mock.Mock()
    app._write_file_log = mock.Mock()
    app._get_symbol_tolerances = mock.Mock(return_value={"eps_equal": 0.05, "min_stop_dist": 0.1})
    app._positions_get_checked = mock.Mock(return_value=positions)
    app._dispatch_pos_action_async = mock.Mock()
    app._modify_position_sltp = mock.Mock(return_value=True)
    return app


class TestManualBe(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _step(self, app, cfg=CFG):
        app._manual_be_step("XAUUSD", "XAUUSDm", cfg)

    def _sent(self, app):
        """Danh sách (ticket, SL mới, TP) đã gửi qua luồng giao diện."""
        return [(c.args[2].ticket, c.args[3], c.args[4]) for c in app._dispatch_pos_action_async.call_args_list]

    def test_mac_dinh_tat_va_du_6_buoc(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertIs(b.DEFAULT_PROFILE_SETTINGS[pk]["manual_be"], False)
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["manual_be_trigger_r"], "1.0")
        for k in ("manual_be", "manual_be_trigger_r"):
            self.assertIn(k, b.PARAM_HELP_GUIDE)
            self.assertIn(k, b.KronosDesktopApp.SETTINGS_SECTION_MAP[3][1])
        with open(os.path.join(ROOT, "mt5_scalping_bot.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"manual_be": self.manual_be_var', src)
        self.assertIn('"manual_be_trigger_r": self.manual_be_trigger_r_var', src)
        self.assertIn('help_key="manual_be"', src)
        self.assertIn('help_key="manual_be_trigger_r"', src)
        self.assertIn("self._bind_param_children(self.manual_be_var, [self.manual_be_trigger_r_var])", src)
        self.assertIn('if self._cfg_flag(cfg, "manual_be"):', src)
        from trading_modules import param_rules as pr
        self.assertIn("manual_be_trigger_r", pr.NUMERIC_RULES)
        self.assertIn("manual_be_trigger_r", pr.PARAM_NAMES)
        self.assertEqual(pr.PARENT_OF["manual_be_trigger_r"], "manual_be")

    def test_buy_dat_1r_doi_sl_ve_be_plus_giu_tp(self):
        app = _app([_pos(1)])  # Entry 3800, SL 3797 (1R = 3), giá 3803 = +1R
        self._step(app)
        self.assertEqual(self._sent(app), [(1, 3800.2, 3810.0)])
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[0], ("MANUAL_BE", 1))

    def test_sell_dat_1r(self):
        app = _app([_pos(2, SELL, price_open=3800.0, price_current=3797.0, sl=3803.0, tp=3790.0)])
        self._step(app)
        self.assertEqual(self._sent(app), [(2, 3799.8, 3790.0)])

    def test_chua_du_1r_khong_lam_gi(self):
        app = _app([_pos(1, price_current=3802.9)])
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_muc_kich_hoat_0_8r(self):
        app = _app([_pos(1, price_current=3802.5)])
        self._step(app, dict(CFG, manual_be_trigger_r="0.8"))
        self.assertEqual(len(self._sent(app)), 1)

    def test_lenh_khong_sl_bo_qua(self):
        app = _app([_pos(1, sl=0.0, price_current=3820.0)])
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_lenh_bot_va_ea_khac_khong_dung(self):
        app = _app([_pos(1, magic=20260501), _pos(2, magic=12345)])
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_doc_lenh_loi_khong_lam_gi(self):
        app = _app(None)
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_gia_qua_sat_muc_be_cho_luot_sau(self):
        # 1R = 0.25 -> giá +0.25 đã đủ 1R nhưng SL mới 3800.2 cách giá 0.05 < khoảng dừng tối thiểu 0.1
        app = _app([_pos(1, sl=3799.75, price_current=3800.25)])
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_1r_lay_theo_sl_dau_tien(self):
        p = _pos(1, price_current=3801.0)  # SL ban đầu 3797 -> 1R = 3
        app = _app([p])
        self._step(app)
        p.sl, p.price_current = 3799.0, 3802.0  # người dùng siết SL; +2 giá vẫn < 1R gốc
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        p.price_current = 3803.0
        self._step(app)
        self.assertEqual(self._sent(app), [(1, 3800.2, 3810.0)])

    def test_chi_doi_1_lan_nguoi_dung_sua_lai_thi_khong_dung(self):
        p = _pos(1)
        app = _app([p])
        self._step(app)
        p.sl = 3800.2  # sàn đã dời BE+
        self._step(app)
        p.sl = 3797.0  # người dùng tự kéo SL về vùng lỗ
        self._step(app)
        self.assertEqual(len(self._sent(app)), 1)

    def test_nguoi_dung_tu_doi_be_thi_bot_khong_dung(self):
        p = _pos(1, sl=3800.0, price_current=3810.0)
        app = _app([p])
        self._step(app)
        p.sl = 3797.0
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_luong_nen_goi_truc_tiep_va_ghi_log(self):
        app = _app([_pos(1)])
        t = threading.Thread(target=self._step, args=(app,))
        t.start()
        t.join()
        app._modify_position_sltp.assert_called_once()
        self.assertEqual(app._modify_position_sltp.call_args.args[1:], (3800.2, 3810.0))
        app.log.assert_called_once()
        app._dispatch_pos_action_async.assert_not_called()

    def test_lenh_dong_thi_xoa_bo_nho(self):
        app = _app([_pos(1, price_current=3801.0)])
        self._step(app)
        self.assertIn(1, app.profile_ctx["XAUUSD"]["_manual_be_r"])
        app._positions_get_checked.return_value = []
        self._step(app)
        self.assertEqual(app.profile_ctx["XAUUSD"]["_manual_be_r"], {})


if __name__ == "__main__":
    unittest.main()
