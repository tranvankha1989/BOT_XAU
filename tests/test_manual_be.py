"""Test tab LỆNH TAY (29/11/2026): quản lý lệnh vào tay bật/tắt RIÊNG. Lệnh Magic = 0 có SL, lãi đạt mức kích hoạt x 1R
-> dời SL về Entry + BE+ đúng 1 lần; lệnh không SL, lệnh bot, lệnh EA khác không bị đụng; tab tắt thì chỉ hiện bảng.
Toàn bộ mock, không MT5 thật."""
import os
import sys
import threading
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import mt5_scalping_bot as b  # noqa: E402

FAKE_MT5 = SimpleNamespace(POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1,
                           symbol_info=lambda s: SimpleNamespace(digits=2))
BUY, SELL = 0, 1


class FakeVar:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


def _pos(ticket, typ=BUY, price_open=3800.0, price_current=3803.0, sl=3797.0, tp=3810.0, magic=0):
    return SimpleNamespace(ticket=ticket, type=typ, price_open=price_open, price_current=price_current,
                           sl=sl, tp=tp, magic=magic, symbol="XAUUSDm", profit=1.0, volume=0.01, time=1764400000)


def _app(positions=None):
    app = object.__new__(b.KronosDesktopApp)
    app._mt5_lock = threading.RLock()
    app.log = mock.Mock()
    app._write_file_log = mock.Mock()
    app._get_symbol_tolerances = mock.Mock(return_value={"eps_equal": 0.05, "min_stop_dist": 0.1})
    app._positions_get_checked = mock.Mock(return_value=positions)
    app._dispatch_pos_action_async = mock.Mock()
    app._modify_position_sltp = mock.Mock(return_value=True)
    app.manual_mgr_enabled_var = FakeVar(True)
    app.manual_mgr_trigger_var = FakeVar("1.0")
    app.manual_mgr_be_plus_var = FakeVar("0.2")
    app.active_profile_key = "XAUUSD"
    app.profile_settings = {"XAUUSD": {"symbol": "XAUUSDm"}}
    app._loading_settings = False
    return app


class TestManualBeStep(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _step(self, app, trig=1.0, be_plus=0.2, act=True):
        return app._manual_be_step("XAUUSDm", trig, be_plus, act=act)

    def _sent(self, app):
        """Danh sách (ticket, SL mới, TP) đã gửi qua luồng giao diện."""
        return [(c.args[2].ticket, c.args[3], c.args[4]) for c in app._dispatch_pos_action_async.call_args_list]

    def test_buy_dat_1r_doi_sl_ve_be_plus_giu_tp(self):
        app = _app([_pos(1)])  # Entry 3800, SL 3797 (1R = 3), giá 3803 = +1R
        rows = self._step(app)
        self.assertEqual(self._sent(app), [(1, 3800.2, 3810.0)])
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[0], ("MANUAL_BE", 1))
        self.assertEqual(rows[0]["ticket"], 1)
        self.assertAlmostEqual(rows[0]["cur_r"], 1.0)

    def test_sell_dat_1r(self):
        app = _app([_pos(2, SELL, price_open=3800.0, price_current=3797.0, sl=3803.0, tp=3790.0)])
        self._step(app)
        self.assertEqual(self._sent(app), [(2, 3799.8, 3790.0)])

    def test_chua_du_1r_khong_lam_gi(self):
        app = _app([_pos(1, price_current=3802.9)])
        rows = self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        self.assertIn("Chờ đạt 1R", rows[0]["status"])

    def test_muc_kich_hoat_0_8r_va_be_plus_rieng(self):
        app = _app([_pos(1, price_current=3802.5)])
        self._step(app, trig=0.8, be_plus=0.5)
        self.assertEqual(self._sent(app), [(1, 3800.5, 3810.0)])

    def test_tab_tat_chi_hien_bang_khong_sua_lenh(self):
        app = _app([_pos(1, price_current=3810.0)])
        rows = self._step(app, act=False)
        app._dispatch_pos_action_async.assert_not_called()
        app._modify_position_sltp.assert_not_called()
        self.assertIn("TẮT", rows[0]["status"])

    def test_lenh_khong_sl_bo_qua(self):
        app = _app([_pos(1, sl=0.0, price_current=3820.0)])
        rows = self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        self.assertIn("Không có SL", rows[0]["status"])

    def test_lenh_bot_va_ea_khac_khong_dung(self):
        app = _app([_pos(1, magic=20260501), _pos(2, magic=12345)])
        rows = self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        self.assertEqual(rows, [])

    def test_doc_lenh_loi_tra_none(self):
        app = _app(None)
        self.assertIsNone(self._step(app))
        app._dispatch_pos_action_async.assert_not_called()

    def test_gia_qua_sat_muc_be_cho_luot_sau(self):
        # 1R = 0.25 -> giá +0.25 đã đủ 1R nhưng SL mới 3800.2 cách giá 0.05 < khoảng dừng tối thiểu 0.1
        app = _app([_pos(1, sl=3799.75, price_current=3800.25)])
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()

    def test_1r_lay_theo_sl_dau_tien_ke_ca_luc_tab_tat(self):
        p = _pos(1, price_current=3801.0)  # SL ban đầu 3797 -> 1R = 3
        app = _app([p])
        self._step(app, act=False)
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
        rows = self._step(app)
        self.assertIn("Bot đã dời", rows[0]["status"])
        p.sl = 3797.0  # người dùng tự kéo SL về vùng lỗ
        self._step(app)
        self.assertEqual(len(self._sent(app)), 1)

    def test_nguoi_dung_tu_doi_be_thi_bot_khong_dung(self):
        p = _pos(1, sl=3800.0, price_current=3810.0)
        app = _app([p])
        rows = self._step(app)
        self.assertIn("SL đã ở Entry", rows[0]["status"])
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
        self.assertIn(1, app._manual_be_r)
        app._positions_get_checked.return_value = []
        self._step(app)
        self.assertEqual(app._manual_be_r, {})


class TestManualMgrSettings(unittest.TestCase):
    def test_doc_o_so_sai_dung_mac_dinh_va_bao_loi(self):
        app = _app()
        self.assertEqual(app._manual_mgr_cfg(), (True, 1.0, 0.2, ""))
        app.manual_mgr_trigger_var.set("0")
        app.manual_mgr_be_plus_var.set("-1")
        on, trig, be_plus, err = app._manual_mgr_cfg()
        self.assertEqual((trig, be_plus), (1.0, 0.2))
        self.assertIn("lớn hơn 0", err)
        self.assertIn("không được âm", err)
        app.manual_mgr_trigger_var.set("0,8")
        self.assertEqual(app._manual_mgr_cfg()[1], 0.8)

    def test_luu_va_nap_lai(self):
        app = _app()
        app.manual_mgr_trigger_var.set("0.8")
        saved = {"manual_mgr": app._manual_mgr_settings_dict()}
        self.assertEqual(saved["manual_mgr"], {"enabled": True, "trigger_r": "0.8", "be_plus": "0.2"})
        app2 = _app()
        app2.manual_mgr_enabled_var.set(False)
        app2._manual_mgr_apply_saved(saved)
        self.assertEqual(app2._manual_mgr_settings_dict(), saved["manual_mgr"])

    def test_chuyen_tu_o_cu_v1_3_53(self):
        app = _app()
        app.manual_mgr_enabled_var.set(False)
        app._manual_mgr_apply_saved({"profiles": {"XAUUSD": {"manual_be": True, "manual_be_trigger_r": "0.9",
                                                             "be_plus_price": "0.3"}}})
        self.assertEqual(app._manual_mgr_settings_dict(), {"enabled": True, "trigger_r": "0.9", "be_plus": "0.3"})

    def test_file_khong_co_gi_thi_giu_mac_dinh(self):
        app = _app()
        app.manual_mgr_enabled_var.set(False)
        app._manual_mgr_apply_saved({"profiles": {"XAUUSD": {"lot": "0.01"}}})
        self.assertFalse(app.manual_mgr_enabled_var.get())

    def test_khong_con_trong_ho_so_tab_vang_btc(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertNotIn("manual_be", b.DEFAULT_PROFILE_SETTINGS[pk])
            self.assertNotIn("manual_be_trigger_r", b.DEFAULT_PROFILE_SETTINGS[pk])
        for k in ("manual_be", "manual_be_trigger_r", "manual_be_plus"):
            self.assertIn(k, b.PARAM_HELP_GUIDE)
        with open(os.path.join(ROOT, "mt5_scalping_bot.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('self.bottom_notebook.add(self.manual_tab, text="LỆNH TAY")', src)
        self.assertIn('payload["manual_mgr"] = self._manual_mgr_settings_dict()', src)
        self.assertIn("self._manual_mgr_apply_saved(data)", src)
        self.assertIn("elif selected_idx == 4:", src)
        loop = src[src.index("    def _realtime_tick_loop(self):"):]
        loop = loop[:loop.index("\n    def ", 10)]
        self.assertIn("self._manual_mgr_tick()", loop)


class TestManualMgrTick(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _app(self, enabled, visible):
        app = _app([_pos(1)])
        app.manual_mgr_enabled_var.set(enabled)
        app._manual_tab_visible = mock.Mock(return_value=visible)
        app._manual_tab_render = mock.Mock()
        return app

    def test_tat_va_khong_xem_tab_thi_khong_doc_mt5(self):
        app = self._app(False, False)
        app._manual_mgr_tick()
        app._positions_get_checked.assert_not_called()

    def test_tat_nhung_dang_xem_tab_thi_hien_bang_khong_sua(self):
        app = self._app(False, True)
        app._manual_mgr_tick()
        app._dispatch_pos_action_async.assert_not_called()
        app._manual_tab_render.assert_called_once()
        self.assertFalse(app._manual_tab_render.call_args.args[2])

    def test_bat_va_khong_xem_tab_van_doi_sl(self):
        app = self._app(True, False)
        app._manual_mgr_tick()
        app._dispatch_pos_action_async.assert_called_once()
        app._manual_tab_render.assert_not_called()

    def test_loi_khong_lam_vo_vong_tick(self):
        app = self._app(True, False)
        app._positions_get_checked.side_effect = RuntimeError("x")
        app._manual_mgr_tick()
        app._write_file_log.assert_called_once()


class TestManualTabUi(unittest.TestCase):
    def test_dung_tab_va_ve_bang(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Không có Tk")
        root.withdraw()
        self.addCleanup(root.destroy)
        app = _app()
        app.manual_mgr_enabled_var = tk.BooleanVar(master=root, value=True)
        app.manual_mgr_trigger_var = tk.StringVar(master=root, value="1.0")
        app.manual_mgr_be_plus_var = tk.StringVar(master=root, value="0.2")
        frame = tk.Frame(root)
        app._build_manual_tab_ui(frame)
        rows = [{"ticket": 7, "time": 1764400000, "type": "BUY", "volume": 0.01, "price_open": 3800.0,
                 "price_current": 3803.0, "sl": 3797.0, "tp": 0.0, "profit": 3.0, "one_r": 3.0, "cur_r": 1.0,
                 "status": "Chờ đạt 1R", "digits": 2}]
        app._manual_tab_render("XAUUSDm", rows, True, 1.0, 0.2, "")
        self.assertEqual(app.manual_tree.get_children(), ("7",))
        vals = app.manual_tree.item("7", "values")
        self.assertEqual(str(vals[7]), "---")  # không có TP
        self.assertIn("+1.00R", str(vals[9]))
        self.assertIn("ĐANG BẬT", app.manual_status_lbl.cget("text"))
        app._manual_tab_render("XAUUSDm", [], True, 1.0, 0.2, "")
        self.assertEqual(app.manual_tree.get_children(), ())


if __name__ == "__main__":
    unittest.main()
