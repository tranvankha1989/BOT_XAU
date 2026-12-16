"""Test tab LỆNH TAY (29/11/2026): quản lý lệnh vào tay, bật/tắt RIÊNG từng mã Vàng / BTC. Lệnh Magic = 0 có SL,
lãi đạt mức kích hoạt x 1R -> dời SL về Entry + BE+ (của mã đó) đúng 1 lần; lệnh không SL, lệnh bot, lệnh EA khác không bị
đụng; mã đang tắt thì chỉ hiện bảng. Toàn bộ mock, không MT5 thật."""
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
                           symbol_info=lambda s: SimpleNamespace(
                               digits=2, trade_tick_size=(0.01 if s.startswith("BTC") else 0.001),
                               trade_tick_value=(0.01 if s.startswith("BTC") else 0.1)))
BUY, SELL = 0, 1


class FakeVar:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


def _pos(ticket, typ=BUY, price_open=3800.0, price_current=3803.0, sl=3797.0, tp=3810.0, magic=0, symbol="XAUUSDm"):
    return SimpleNamespace(ticket=ticket, type=typ, price_open=price_open, price_current=price_current,
                           sl=sl, tp=tp, magic=magic, symbol=symbol, profit=1.0, volume=0.01, time=1764400000)


def _vars(xau_on=True, btc_on=False):
    return {"XAUUSD": {"enabled": FakeVar(xau_on), "trigger_r": FakeVar("1.0"), "be_plus": FakeVar("0.2"),
                       "sl_usd": FakeVar("0"), "tp_usd": FakeVar("0"), "trail_usd": FakeVar("0"), "cover": FakeVar(False), "own_only": FakeVar(False),
                       "ss_dist": FakeVar("1"), "ss_lot": FakeVar("0.01"), "ss_mode": FakeVar("Giá hiện tại"), "pip": FakeVar("0.1")},
            "BTCUSD": {"enabled": FakeVar(btc_on), "trigger_r": FakeVar("1.0"), "be_plus": FakeVar("5.0"),
                       "sl_usd": FakeVar("0"), "tp_usd": FakeVar("0"), "trail_usd": FakeVar("0"), "cover": FakeVar(False), "own_only": FakeVar(False),
                       "ss_dist": FakeVar("1"), "ss_lot": FakeVar("0.01"), "ss_mode": FakeVar("Giá hiện tại"), "pip": FakeVar("1")},
            "USOIL": {"enabled": FakeVar(False), "trigger_r": FakeVar("1.0"), "be_plus": FakeVar("0.02"),
                      "sl_usd": FakeVar("0"), "tp_usd": FakeVar("0"), "trail_usd": FakeVar("0"), "cover": FakeVar(False), "own_only": FakeVar(False), "symbol": FakeVar("USOILm"),
                      "ss_dist": FakeVar("0.1"), "ss_lot": FakeVar("0.01"), "ss_mode": FakeVar("Giá hiện tại"), "pip": FakeVar("0.01")}}


def _app(positions=None):
    app = object.__new__(b.KronosDesktopApp)
    app._mt5_lock = threading.RLock()
    app.log = mock.Mock()
    app._write_file_log = mock.Mock()
    app._get_symbol_tolerances = mock.Mock(return_value={"eps_equal": 0.05, "min_stop_dist": 0.1})
    if isinstance(positions, dict):  # {symbol: [lệnh]}
        app._positions_get_checked = mock.Mock(side_effect=lambda symbol: positions.get(symbol, []))
    else:
        app._positions_get_checked = mock.Mock(return_value=positions)
    app._dispatch_pos_action_async = mock.Mock()
    app._modify_position_sltp = mock.Mock(return_value=True)
    app.manual_mgr_vars = _vars()
    app.active_profile_key = "XAUUSD"
    app.profile_settings = {"XAUUSD": {"symbol": "XAUUSDm"}, "BTCUSD": {"symbol": "BTCUSDm"}}
    app._loading_settings = False
    app.daily_limit_locked_date = None  # app thật tạo ở __init__ (bot 2 đầu kiểm giới hạn Lãi/Lỗ ngày, 16/12/2026)
    return app


def _sent(app):
    """Danh sách (ticket, SL mới, TP) đã gửi qua luồng giao diện."""
    return [(c.args[2].ticket, c.args[3], c.args[4]) for c in app._dispatch_pos_action_async.call_args_list]


class TestManualBeStep(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _step(self, app, trig=1.0, be_plus=0.2, act=True, symbol="XAUUSDm"):
        return app._manual_be_step(symbol, trig, be_plus, act=act)

    def test_buy_dat_1r_doi_sl_ve_be_plus_giu_tp(self):
        app = _app([_pos(1)])  # Entry 3800, SL 3797 (1R = 3), giá 3803 = +1R
        rows = self._step(app)
        self.assertEqual(_sent(app), [(1, 3800.2, 3810.0)])
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[0], ("MANUAL_BE", 1))
        self.assertEqual((rows[0]["ticket"], rows[0]["symbol"]), (1, "XAUUSDm"))
        self.assertAlmostEqual(rows[0]["cur_r"], 1.0)

    def test_sell_dat_1r(self):
        app = _app([_pos(2, SELL, price_open=3800.0, price_current=3797.0, sl=3803.0, tp=3790.0)])
        self._step(app)
        self.assertEqual(_sent(app), [(2, 3799.8, 3790.0)])

    def test_chua_du_1r_khong_lam_gi(self):
        app = _app([_pos(1, price_current=3802.9)])
        rows = self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        self.assertIn("Chờ đạt 1R", rows[0]["status"])

    def test_muc_kich_hoat_0_8r_va_be_plus_rieng(self):
        app = _app([_pos(1, price_current=3802.5)])
        self._step(app, trig=0.8, be_plus=0.5)
        self.assertEqual(_sent(app), [(1, 3800.5, 3810.0)])

    def test_ma_tat_chi_hien_bang_khong_sua_lenh(self):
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

    def test_1r_lay_theo_sl_dau_tien_ke_ca_luc_ma_tat(self):
        p = _pos(1, price_current=3801.0)  # SL ban đầu 3797 -> 1R = 3
        app = _app([p])
        self._step(app, act=False)
        p.sl, p.price_current = 3799.0, 3802.0  # người dùng siết SL; +2 giá vẫn < 1R gốc
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        p.price_current = 3803.0
        self._step(app)
        self.assertEqual(_sent(app), [(1, 3800.2, 3810.0)])

    def test_chi_doi_1_lan_nguoi_dung_sua_lai_thi_khong_dung(self):
        p = _pos(1)
        app = _app([p])
        self._step(app)
        p.sl = 3800.2  # sàn đã dời BE+
        rows = self._step(app)
        self.assertIn("Bot đã dời", rows[0]["status"])
        p.sl = 3797.0  # người dùng tự kéo SL về vùng lỗ
        self._step(app)
        self.assertEqual(len(_sent(app)), 1)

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
        self.assertIn("XAUUSDm", app.log.call_args.args[0])
        app._dispatch_pos_action_async.assert_not_called()

    def test_lenh_dong_thi_xoa_bo_nho(self):
        app = _app([_pos(1, price_current=3801.0)])
        self._step(app)
        self.assertIn(1, app._manual_be_state["XAUUSDm"]["r"])
        app._positions_get_checked.return_value = []
        self._step(app)
        self.assertEqual(app._manual_be_state["XAUUSDm"]["r"], {})

    def test_bo_nho_rieng_tung_ma(self):
        app = _app({"XAUUSDm": [_pos(1, price_current=3801.0)],
                    "BTCUSDm": [_pos(9, price_open=90000.0, price_current=90100.0, sl=89700.0, symbol="BTCUSDm")]})
        self._step(app, symbol="XAUUSDm")
        self._step(app, symbol="BTCUSDm", be_plus=5.0)
        self.assertIn(1, app._manual_be_state["XAUUSDm"]["r"])
        self.assertIn(9, app._manual_be_state["BTCUSDm"]["r"])
        self._step(app, symbol="XAUUSDm")  # xét vàng không được xóa nhớ của BTC
        self.assertIn(9, app._manual_be_state["BTCUSDm"]["r"])


class TestManualMgrSettings(unittest.TestCase):
    def test_doc_o_so_sai_dung_mac_dinh_tung_ma(self):
        app = _app()
        self.assertEqual(app._manual_mgr_cfg("XAUUSD"), (True, 1.0, 0.2, 0.0, 0.0, ""))
        self.assertEqual(app._manual_mgr_cfg("BTCUSD"), (False, 1.0, 5.0, 0.0, 0.0, ""))
        app.manual_mgr_vars["BTCUSD"]["trigger_r"].set("0")
        app.manual_mgr_vars["BTCUSD"]["be_plus"].set("-1")
        app.manual_mgr_vars["BTCUSD"]["sl_usd"].set("-5")
        app.manual_mgr_vars["BTCUSD"]["tp_usd"].set("x")
        on, trig, be_plus, sl_usd, tp_usd, err = app._manual_mgr_cfg("BTCUSD")
        self.assertEqual((trig, be_plus, sl_usd, tp_usd), (100.0, 5.0, 0.0, 0.0))
        self.assertIn("SL tự đặt (USD) không được âm", err)
        self.assertIn("Chốt lời (USD) không được âm", err)
        app.manual_mgr_vars["BTCUSD"]["tp_usd"].set("10")
        self.assertEqual(app._manual_mgr_cfg("BTCUSD")[4], 10.0)
        app.manual_mgr_vars["BTCUSD"]["sl_usd"].set("200")
        self.assertEqual(app._manual_mgr_cfg("BTCUSD")[3], 200.0)
        app.manual_mgr_vars["BTCUSD"]["sl_usd"].set("")
        self.assertEqual(app._manual_mgr_cfg("BTCUSD")[3], 0.0)
        self.assertIn("lớn hơn 0", err)
        self.assertIn("không được âm", err)
        app.manual_mgr_vars["XAUUSD"]["trigger_r"].set("0,8")
        self.assertEqual(app._manual_mgr_cfg("XAUUSD")[1], 0.8)

    def test_mac_dinh(self):
        d = b.KronosDesktopApp.MANUAL_MGR_DEFAULTS
        self.assertEqual(d["XAUUSD"], {"enabled": False, "trigger_r": "3", "be_plus": "0.2", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": True,
                                       "trig_unit": "price", "ss_dist": "1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "0.1"})
        self.assertEqual(d["BTCUSD"], {"enabled": False, "trigger_r": "100", "be_plus": "5.0", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": True,
                                       "trig_unit": "price", "ss_dist": "50", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "1"})
        self.assertEqual(d["USOIL"]["trigger_r"], "0.1")

    def test_luu_va_nap_lai(self):
        app = _app()
        app.manual_mgr_vars["XAUUSD"]["trigger_r"].set("0.8")
        app.manual_mgr_vars["BTCUSD"]["enabled"].set(True)
        app.manual_mgr_vars["BTCUSD"]["be_plus"].set("10")
        app.manual_mgr_vars["BTCUSD"]["sl_usd"].set("200")
        app.manual_mgr_vars["BTCUSD"]["tp_usd"].set("10")
        saved = {"manual_mgr": app._manual_mgr_settings_dict()}
        self.assertEqual(saved["manual_mgr"], {
            "XAUUSD": {"enabled": True, "be_price": "0.8", "be_plus": "0.2", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": False, "ss_dist": "1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "0.1"},
            "BTCUSD": {"enabled": True, "be_price": "1.0", "be_plus": "10", "sl_usd": "200", "tp_usd": "10", "trail_usd": "0", "cover": False, "own_only": False, "ss_dist": "1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "1"},
            "USOIL": {"enabled": False, "be_price": "1.0", "be_plus": "0.02", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": False,
                      "ss_dist": "0.1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "0.01", "symbol": "USOILm"}})
        app2 = _app()
        app2.manual_mgr_vars = _vars(False, False)
        app2._manual_mgr_apply_saved(saved)
        self.assertEqual(app2._manual_mgr_settings_dict(), saved["manual_mgr"])
        self.assertEqual(app2._manual_mgr_last_on, {"XAUUSD": True, "BTCUSD": True, "USOIL": False})

    def test_dau_ma_rieng_luu_nap_va_luong_nen(self):
        """Dầu (02/12/2026): chỉ lệnh tay, mã lấy ở ô 'Mã trên MT5'; luồng nền đọc bản chụp, không đọc ô Tk."""
        d = b.KronosDesktopApp.MANUAL_MGR_DEFAULTS["USOIL"]
        self.assertEqual((d["enabled"], d["be_plus"], d["symbol"]), (False, "0.02", "USOILm"))
        self.assertEqual(b.KronosDesktopApp.MANUAL_MGR_NAMES["USOIL"], "Dầu")
        self.assertIn("manual_symbol", b.PARAM_HELP_GUIDE)
        app = _app()
        app.manual_mgr_vars["USOIL"]["symbol"].set("XTIUSD")
        app.manual_mgr_vars["USOIL"]["enabled"].set(True)
        self.assertEqual(app._manual_mgr_symbol("USOIL"), "XTIUSD")
        app.manual_mgr_vars["USOIL"]["symbol"].set("USOIL")
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("s", app._manual_mgr_symbol("USOIL")))
        t.start()
        t.join()
        self.assertEqual(out["s"], "XTIUSD")  # luồng nền: bản chụp lần đọc gần nhất ở luồng giao diện
        saved = {"manual_mgr": app._manual_mgr_settings_dict()}
        self.assertEqual(saved["manual_mgr"]["USOIL"]["symbol"], "USOIL")
        app2 = _app()
        app2._manual_mgr_apply_saved(saved)
        self.assertEqual(app2._manual_mgr_symbol("USOIL"), "USOIL")
        self.assertTrue(app2.manual_mgr_vars["USOIL"]["enabled"].get())
        # File cũ chưa có Dầu: giữ mặc định
        app3 = _app()
        app3._manual_mgr_apply_saved({"manual_mgr": {"XAUUSD": {"enabled": True}}})
        self.assertEqual(app3._manual_mgr_symbol("USOIL"), "USOILm")

    def test_dau_dung_sai_va_lich_su(self):
        from trading_modules.symbol_profile import symbol_tolerances
        t = symbol_tolerances("USOILm", 0.02, 0.0)
        self.assertEqual(t["eps_equal"], 0.005)
        self.assertAlmostEqual(t["min_stop_dist"], 0.03)
        self.assertEqual(symbol_tolerances("XAUUSDm", 0.1, 0.0)["eps_equal"], 0.05)  # vàng không đổi
        app = _app()
        app.hist_symbol_var = FakeVar("USOIL")
        app.hist_include_manual_var = FakeVar(False)
        self.assertEqual(app._hist_filter_args(), ("USOILm", None, "ALL"))

    def test_chuyen_tu_v1_3_54_bo_phang_sang_vang(self):
        app = _app()
        app.manual_mgr_vars = _vars(False, False)
        app._manual_mgr_apply_saved({"manual_mgr": {"enabled": True, "trigger_r": "0.9", "be_plus": "0.35"}})
        d = app._manual_mgr_settings_dict()
        self.assertEqual(d["XAUUSD"], {"enabled": True, "be_price": "3", "be_plus": "0.35", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": False, "ss_dist": "1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "0.1"})
        self.assertEqual(d["BTCUSD"], {"enabled": False, "be_price": "1.0", "be_plus": "5.0", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": False, "ss_dist": "1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "1"})

    def test_chuyen_tu_o_cu_v1_3_53(self):
        app = _app()
        app.manual_mgr_vars = _vars(False, False)
        app._manual_mgr_apply_saved({"profiles": {"XAUUSD": {"manual_be": True, "manual_be_trigger_r": "0.9",
                                                             "be_plus_price": "0.3"}}})
        self.assertEqual(app._manual_mgr_settings_dict()["XAUUSD"],
                         {"enabled": True, "be_price": "3", "be_plus": "0.3", "sl_usd": "0", "tp_usd": "0", "trail_usd": "0", "cover": False, "own_only": False, "ss_dist": "1", "ss_lot": "0.01", "ss_mode": "Giá hiện tại", "pip": "0.1"})

    def test_file_khong_co_gi_thi_giu_mac_dinh(self):
        app = _app()
        app.manual_mgr_vars = _vars(False, False)
        app._manual_mgr_apply_saved({"profiles": {"XAUUSD": {"lot": "0.01"}}})
        self.assertFalse(app.manual_mgr_vars["XAUUSD"]["enabled"].get())

    def test_khong_con_trong_ho_so_tab_vang_btc(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertNotIn("manual_be", b.DEFAULT_PROFILE_SETTINGS[pk])
            self.assertNotIn("manual_be_trigger_r", b.DEFAULT_PROFILE_SETTINGS[pk])
        for k in ("manual_be", "manual_be_trigger_r", "manual_be_plus", "manual_auto_sl", "manual_tp_usd"):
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

    def _app(self, xau_on, btc_on, visible):
        app = _app({"XAUUSDm": [_pos(1)],
                    "BTCUSDm": [_pos(9, price_open=90000.0, price_current=90300.0, sl=89700.0, tp=0.0, symbol="BTCUSDm")]})
        app.manual_mgr_vars = _vars(xau_on, btc_on)
        app._manual_tab_visible = mock.Mock(return_value=visible)
        app._manual_tab_render = mock.Mock()
        return app

    def _read_syms(self, app):
        return [c.kwargs["symbol"] for c in app._positions_get_checked.call_args_list]

    def test_tat_ca_2_va_khong_xem_tab_thi_khong_doc_mt5(self):
        app = self._app(False, False, False)
        app._manual_mgr_tick()
        app._positions_get_checked.assert_not_called()

    def test_tat_nhung_dang_xem_tab_thi_hien_bang_ca_2_ma_khong_sua(self):
        app = self._app(False, False, True)
        app._manual_mgr_tick()
        app._dispatch_pos_action_async.assert_not_called()
        rows, head, _fg = app._manual_tab_render.call_args.args
        self.assertEqual(sorted(r["symbol"] for r in rows), ["BTCUSDm", "XAUUSDm"])
        self.assertIn("Vàng XAUUSDm: TẮT", head)
        self.assertIn("BTC BTCUSDm: TẮT", head)

    def test_chi_bat_btc_thi_chi_doi_lenh_btc_voi_be_plus_cua_btc(self):
        app = self._app(False, True, False)
        app._manual_mgr_tick()
        self.assertEqual(self._read_syms(app), ["BTCUSDm"])
        self.assertEqual(_sent(app), [(9, 90005.0, 0.0)])
        app._manual_tab_render.assert_not_called()

    def test_bat_ca_2_ma(self):
        app = self._app(True, True, False)
        app._manual_mgr_tick()
        self.assertEqual(sorted(_sent(app)), [(1, 3800.2, 3810.0), (9, 90005.0, 0.0)])

    def test_2_tab_cung_ma_chi_xet_1_lan(self):
        app = self._app(True, True, False)
        app.profile_settings["BTCUSD"]["symbol"] = "XAUUSDm"
        app._manual_mgr_tick()
        self.assertEqual(self._read_syms(app), ["XAUUSDm"])

    def test_loi_khong_lam_vo_vong_tick(self):
        app = self._app(True, False, False)
        app._positions_get_checked.side_effect = RuntimeError("x")
        app._manual_mgr_tick()
        app._write_file_log.assert_called_once()


class TestManualAutoSl(unittest.TestCase):
    """Lệnh tay chưa có SL + ô 'SL tự đặt' > 0 -> bot đặt SL cách Entry đúng số giá đó, 1 lần mỗi lệnh."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _step(self, app, sl_usd=10.0, act=True, symbol="XAUUSDm", be_plus=0.2, tp_usd=0.0):
        return app._manual_be_step(symbol, 1.0, be_plus, act=act, sl_usd=sl_usd, tp_usd=tp_usd)

    def test_buy_chua_sl_dat_sl_duoi_entry_10_gia(self):
        app = _app([_pos(1, sl=0.0, price_current=3801.0)])
        rows = self._step(app)
        self.assertEqual(_sent(app), [(1, 3790.0, 3810.0)])
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[0], ("MANUAL_SL", 1))
        self.assertIn("đang đặt SL 3790.00", rows[0]["status"])

    def test_sell_chua_sl_dat_sl_tren_entry(self):
        app = _app([_pos(2, SELL, sl=0.0, price_current=3799.0, tp=0.0)])
        self._step(app)
        self.assertEqual(_sent(app), [(2, 3810.0, 0.0)])

    def test_btc_2_usd_lot_001_la_200_gia(self):
        app = _app([_pos(9, price_open=90000.0, price_current=89950.0, sl=0.0, tp=0.0, symbol="BTCUSDm")])
        self._step(app, sl_usd=2.0, symbol="BTCUSDm", be_plus=5.0)
        self.assertEqual(_sent(app), [(9, 89800.0, 0.0)])

    def test_o_bang_0_hoac_ma_tat_thi_khong_dat(self):
        app = _app([_pos(1, sl=0.0)])
        rows = self._step(app, sl_usd=0.0)
        self.assertIn("SL tự đặt = 0", rows[0]["status"])
        rows = self._step(app, act=False)
        self.assertIn("mã đang TẮT", rows[0]["status"])
        app._dispatch_pos_action_async.assert_not_called()

    def test_gia_da_nguoc_qua_muc_thi_khong_dat_va_bao_1_lan(self):
        app = _app([_pos(1, sl=0.0, price_current=3789.5)])  # BUY đã âm 10.5 giá > 10
        rows = self._step(app)
        self._step(app)
        app._dispatch_pos_action_async.assert_not_called()
        self.assertIn("không đặt được", rows[0]["status"])
        app.log.assert_called_once()

    def test_dat_sl_xong_thi_1r_bang_so_gia_va_doi_be_khi_du_1r(self):
        p = _pos(1, sl=0.0, price_current=3801.0)
        app = _app([p])
        self._step(app)
        p.sl = 3790.0  # sàn đã nhận SL bot đặt
        p.price_current = 3809.0
        rows = self._step(app)
        self.assertAlmostEqual(rows[0]["one_r"], 10.0)
        self.assertIn("Chờ đạt 1R", rows[0]["status"])
        p.price_current = 3810.0
        self._step(app)
        self.assertEqual(_sent(app), [(1, 3790.0, 3810.0), (1, 3800.2, 3810.0)])

    def test_nguoi_dung_bo_sl_bot_dat_thi_khong_dat_lai(self):
        p = _pos(1, sl=0.0, price_current=3801.0)
        app = _app([p])
        self._step(app)
        p.sl = 3790.0
        self._step(app)
        p.sl = 0.0  # người dùng xóa SL
        rows = self._step(app)
        self.assertIn("không đặt lại", rows[0]["status"])
        self.assertEqual(len(_sent(app)), 1)

    def test_sua_sl_that_bai_thi_thu_lai_luot_sau(self):
        p = _pos(1, sl=0.0, price_current=3801.0)
        app = _app([p])
        self._step(app)
        self._step(app)  # SL vẫn = 0 (lần trước sàn chưa nhận) -> gửi lại
        self.assertEqual(len(_sent(app)), 2)

    def test_tick_lay_so_gia_tu_o_cua_tung_ma(self):
        app = _app({"XAUUSDm": [_pos(1, sl=0.0, price_current=3801.0)],
                    "BTCUSDm": [_pos(9, price_open=90000.0, price_current=90010.0, sl=0.0, tp=0.0, symbol="BTCUSDm")]})
        app.manual_mgr_vars = _vars(True, True)
        app.manual_mgr_vars["XAUUSD"]["sl_usd"].set("10")
        app.manual_mgr_vars["BTCUSD"]["sl_usd"].set("2")
        app._manual_tab_visible = mock.Mock(return_value=False)
        app._manual_mgr_tick()
        self.assertEqual(sorted(_sent(app)), [(1, 3790.0, 3810.0), (9, 89800.0, 0.0)])

    def test_luong_nen_goi_truc_tiep(self):
        app = _app([_pos(1, sl=0.0, price_current=3801.0)])
        t = threading.Thread(target=self._step, args=(app,))
        t.start()
        t.join()
        self.assertEqual(app._modify_position_sltp.call_args.args[1:], (3790.0, 3810.0))
        app.log.assert_called_once()


class TestManualUsd(unittest.TestCase):
    """30/11: SL tự đặt theo USD (theo lot) và chốt lời theo USD từng lệnh."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def test_sl_usd_theo_lot_0_1_lot_10_usd_la_1_gia(self):
        p = _pos(1, sl=0.0, price_current=3800.5)
        p.volume = 0.1
        app = _app([p])
        app._manual_be_step("XAUUSDm", 1.0, 0.2, act=True, sl_usd=10.0)
        self.assertEqual(_sent(app), [(1, 3799.0, 3810.0)])

    def test_khong_doc_duoc_gia_tri_lot_thi_khong_dat(self):
        app = _app([_pos(1, sl=0.0)])
        with mock.patch.object(b, "mt5", SimpleNamespace(POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1,
                                                          symbol_info=lambda s: SimpleNamespace(digits=2))):
            rows = app._manual_be_step("XAUUSDm", 1.0, 0.2, act=True, sl_usd=10.0)
        app._dispatch_pos_action_async.assert_not_called()
        self.assertIn("không đọc được giá trị lot", rows[0]["status"])

    def test_lai_du_tp_usd_thi_dong_lenh(self):
        p = _pos(1, price_current=3812.0)
        p.profit = 10.05
        app = _app([p])
        rows = app._manual_be_step("XAUUSDm", 1.0, 0.2, act=True, tp_usd=10.0)
        c = app._dispatch_pos_action_async.call_args
        self.assertEqual(c.args[0], ("MANUAL_TP", 1))
        self.assertEqual(c.args[1], app._close_single_pos)
        self.assertEqual(c.args[2:], (p, "MTP"))
        self.assertIn("đang chốt lời", rows[0]["status"])
        app._manual_be_step("XAUUSDm", 1.0, 0.2, act=True, tp_usd=10.0)  # 1 giây sau: chưa thử lại
        self.assertEqual(app._dispatch_pos_action_async.call_count, 1)

    def test_chua_du_tp_hoac_tat_hoac_ma_tat_thi_khong_dong(self):
        p = _pos(1, price_current=3801.0)
        p.profit = 9.99
        app = _app([p])
        app._manual_be_step("XAUUSDm", 1.0, 0.2, act=True, tp_usd=10.0)
        p.profit = 50.0
        app._manual_be_step("XAUUSDm", 1.0, 0.2, act=True, tp_usd=0.0)
        app._manual_be_step("XAUUSDm", 1.0, 0.2, act=False, tp_usd=10.0)
        app._dispatch_pos_action_async.assert_not_called()

    def test_luong_nen_dong_truc_tiep_va_ghi_log(self):
        p = _pos(1, price_current=3812.0)
        p.profit = 12.0
        app = _app([p])
        app._close_single_pos = mock.Mock(return_value=(True, "Đã đóng lệnh #1"))
        t = threading.Thread(target=app._manual_be_step, args=("XAUUSDm", 1.0, 0.2),
                             kwargs={"act": True, "tp_usd": 10.0})
        t.start()
        t.join()
        app._close_single_pos.assert_called_once_with(p, "MTP")
        self.assertIn("Chốt lời lệnh tay BUY #1", app.log.call_args.args[0])

    def test_tick_truyen_tp_usd_tung_ma(self):
        p = _pos(1, price_current=3812.0)
        p.profit = 11.0
        app = _app({"XAUUSDm": [p]})
        app.manual_mgr_vars["XAUUSD"]["tp_usd"].set("10")
        app._manual_tab_visible = mock.Mock(return_value=False)
        app._manual_mgr_tick()
        self.assertEqual(app._dispatch_pos_action_async.call_args.args[0], ("MANUAL_TP", 1))


class TestManualTabUi(unittest.TestCase):
    def test_dung_tab_va_ve_bang(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Không có Tk")
        root.withdraw()
        self.addCleanup(root.destroy)
        app = _app()
        app.manual_mgr_vars = {
            pk: {"enabled": tk.BooleanVar(master=root, value=False), "trigger_r": tk.StringVar(master=root, value="1.0"),
                 "be_plus": tk.StringVar(master=root, value=d["be_plus"]),
                 "sl_usd": tk.StringVar(master=root, value="0"),
                 "tp_usd": tk.StringVar(master=root, value="0"),
                 "trail_usd": tk.StringVar(master=root, value="0"),
                 "cover": tk.BooleanVar(master=root, value=False),
                 "own_only": tk.BooleanVar(master=root, value=False)}
            for pk, d in b.KronosDesktopApp.MANUAL_MGR_DEFAULTS.items()}
        frame = tk.Frame(root)
        app._build_manual_tab_ui(frame)
        rows = [{"ticket": 7, "symbol": "BTCUSDm", "time": 1764400000, "type": "BUY", "volume": 0.01,
                 "price_open": 90000.0, "price_current": 90300.0, "sl": 89700.0, "tp": 0.0, "profit": 3.0,
                 "one_r": 300.0, "cur_r": 1.0, "status": "Chờ đạt 1R", "digits": 2}]
        app._manual_tab_render(rows, "Vàng XAUUSDm: TẮT | BTC BTCUSDm: BẬT", "#00ff00")
        self.assertEqual(app.manual_tree.get_children(), ("7",))
        vals = app.manual_tree.item("7", "values")
        self.assertEqual(str(vals[1]), "BTCUSDm")
        self.assertEqual(str(vals[8]), "---")  # không có TP
        self.assertIn("+1.00R", str(vals[10]))
        self.assertIn("BTC BTCUSDm: BẬT", app.manual_status_lbl.cget("text"))
        app._manual_tab_render([], "x", "#94a3b8")
        self.assertEqual(app.manual_tree.get_children(), ())


class TestManualGoldPriceTriggerAndTelegramSet(unittest.TestCase):
    """04/12/2026: Vàng dời BE khi lãi N GIÁ (không theo R); lệnh Telegram 'set sl10 / set be3 / set tp5'."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def test_doi_be_theo_gia_khong_can_1r(self):
        # SL cách 10 giá (1R = 10), lãi 3 giá: theo R chưa đủ, theo giá (3) thì dời
        app = _app([_pos(1, price_open=3800.0, price_current=3803.0, sl=3790.0)])
        rows = app._manual_be_step("XAUUSDm", 1.0, 0.2, trig_price=False)
        self.assertEqual(_sent(app), [])
        self.assertIn("1R", rows[0]["status"])
        app2 = _app([_pos(1, price_open=3800.0, price_current=3803.0, sl=3790.0)])
        app2._manual_be_step("XAUUSDm", 3.0, 0.2, trig_price=True)
        self.assertEqual(_sent(app2), [(1, 3800.2, 3810.0)])

    def test_chua_du_gia_thi_cho(self):
        app = _app([_pos(1, typ=SELL, price_open=3800.0, price_current=3798.0, sl=3805.0, tp=3790.0)])
        rows = app._manual_be_step("XAUUSDm", 3.0, 0.2, trig_price=True)
        self.assertEqual(_sent(app), [])
        self.assertEqual(rows[0]["status"], "Chờ lãi 3 giá")

    def test_tick_vang_dung_don_vi_gia(self):
        app = _app()
        self.assertTrue(app._mm_trig_price("XAUUSD"))
        self.assertTrue(app._mm_trig_price("BTCUSD"))  # 06/12: BTC + Dầu cũng theo giá
        self.assertTrue(app._mm_trig_price("USOIL"))
        self.assertEqual(app._mm_trig_text("XAUUSD", 3.0), "30 pip (3 giá)")  # ô theo pip (11/12/2026)
        self.assertIn("manual_be_trigger_price", b.PARAM_HELP_GUIDE)

    def _tg_app(self):
        app = _app()
        app._ui_after = mock.Mock(side_effect=lambda ms, fn, *a: fn(*a))
        app.save_user_settings = mock.Mock()
        app._manual_mgr_tick = mock.Mock()
        app._mm_cfg_snap = {"XAUUSD": (True, 3.0, 0.2, 0.0, 0.0)}
        return app

    def test_set_tung_thong_so_va_gop(self):
        app = self._tg_app()
        r = app._mm_set_command("set sl10")
        self.assertIn("SL tự đặt 10 USD", r)
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["sl_usd"].get(), "10")
        app._mm_set_command("set be30")                              # 30 pip vàng = 3 giá (11/12/2026)
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["trigger_r"].get(), "3")
        app._mm_set_command("set tp5")
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["tp_usd"].get(), "5")
        r = app._mm_set_command("set sl 12.5 be25 tp=0")
        v = app.manual_mgr_vars["XAUUSD"]
        self.assertEqual((v["sl_usd"].get(), v["trigger_r"].get(), v["tp_usd"].get()), ("12.5", "2.5", "0"))
        self.assertIn("chốt lời: TẮT", r)
        self.assertEqual(app.save_user_settings.call_count, 4)
        self.assertEqual(app.manual_mgr_vars["BTCUSD"]["sl_usd"].get(), "0")  # chỉ Vàng

    def test_set_sai_va_xem(self):
        app = self._tg_app()
        self.assertIn("Không hiểu", app._mm_set_command("set abc"))
        self.assertIn("lớn hơn 0", app._mm_set_command("set be0"))
        self.assertIn("Không hiểu", app._mm_set_command("set sl10 xyz"))
        app._ui_after.assert_not_called()
        r = app._mm_set_command("set")
        self.assertIn("đang BẬT", r)
        self.assertIn("Dời BE khi lãi 30 pip (3 giá)", r)
        app._mm_cfg_snap = {"XAUUSD": (False, 3.0, 0.2, 0.0, 0.0)}
        self.assertIn("đang TẮT", app._mm_set_command("set tp5"))

    def test_set_on_off(self):
        app = self._tg_app()
        app._mm_cfg_snap = {"XAUUSD": (False, 3.0, 0.2, 0.0, 0.0)}
        app.manual_mgr_vars["XAUUSD"]["enabled"].set(False)
        r = app._mm_set_command("set on")
        self.assertIn("BẬT quản lý lệnh tay", r)
        self.assertNotIn("đang TẮT", r)
        self.assertIs(app.manual_mgr_vars["XAUUSD"]["enabled"].get(), True)
        app._mm_set_command("set off")
        self.assertIs(app.manual_mgr_vars["XAUUSD"]["enabled"].get(), False)
        r = app._mm_set_command("set on sl10 be3")
        self.assertIs(app.manual_mgr_vars["XAUUSD"]["enabled"].get(), True)
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["sl_usd"].get(), "10")
        self.assertIn("Không hiểu", app._mm_set_command("set on off"))
        self.assertIn("Không hiểu", app._mm_set_command("set onx"))
        self.assertIs(app.manual_mgr_vars["BTCUSD"]["enabled"].get(), False)  # chỉ Vàng

    def test_set_btc_va_dau(self):
        app = self._tg_app()
        app._mm_cfg_snap = {"XAUUSD": (True, 3.0, 0.2, 0.0, 0.0), "BTCUSD": (False, 100.0, 5.0, 0.0, 0.0),
                            "USOIL": (False, 0.1, 0.02, 0.0, 0.0)}
        r = app._mm_set_command("set btc sl20 be150")
        self.assertIn("lệnh tay BTC", r)
        self.assertIn("set btc on", r)
        v = app.manual_mgr_vars
        self.assertEqual((v["BTCUSD"]["sl_usd"].get(), v["BTCUSD"]["trigger_r"].get()), ("20", "150"))
        self.assertEqual(v["XAUUSD"]["sl_usd"].get(), "0")  # Vàng không đổi
        app._mm_set_command("set dầu on be50 tp3")                  # dầu 1 pip = 0.01 giá
        self.assertIs(v["USOIL"]["enabled"].get(), True)
        self.assertEqual((v["USOIL"]["trigger_r"].get(), v["USOIL"]["tp_usd"].get()), ("0.5", "3"))
        app._mm_set_command("set dau off")
        self.assertIs(v["USOIL"]["enabled"].get(), False)
        app._mm_set_command("set sl7")
        self.assertEqual(v["XAUUSD"]["sl_usd"].get(), "7")  # không ghi mã = Vàng
        self.assertIn("1 mã", app._mm_set_command("set btc dau sl5"))
        r = app._mm_set_command("set")
        for nm in ("Lệnh tay Vàng", "Lệnh tay BTC", "Lệnh tay Dầu"):
            self.assertIn(nm, r)
        self.assertEqual(r.count("Cú pháp:"), 1)
        self.assertIn("Dời BE khi lãi 100 pip (100 giá)", app._mm_set_command("set btc"))

    def test_telegram_chi_nguoi_dieu_khien(self):
        app = self._tg_app()
        app._telegram_api_call = mock.Mock()
        app._tg_can_control = mock.Mock(return_value=False)
        app._tg_deny_control_text = mock.Mock(return_value="KHONG")
        app._handle_telegram_command("set sl10", "1", "T", from_id="9")
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["sl_usd"].get(), "0")
        app._tg_can_control = mock.Mock(return_value=True)
        app._handle_telegram_command("Set SL10", "1", "T", from_id="9")
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["sl_usd"].get(), "10")
        self.assertIn("SL tự đặt 10 USD", app._telegram_api_call.call_args.args[2]["text"])




class TestManualTrailUsd(unittest.TestCase):
    """06/12/2026: trượt SL lệnh tay theo bậc lãi USD. Vàng giả lập: lot 0.01 -> 1 giá = 1 USD."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _run(self, pos, trail=2.0, act=True, app=None):
        app = app or _app([pos])
        rows = app._manual_be_step("XAUUSDm", 100.0, 0.2, act=act, trig_price=True, trail_usd=trail)
        return app, rows

    def test_bac_1_ve_be_plus(self):
        app, rows = self._run(_pos(1, price_current=3803.0))
        self.assertEqual(_sent(app), [(1, 3800.2, 3810.0)])
        self.assertIn("bậc 1", rows[0]["status"])

    def test_bac_3_khoa_4_usd(self):
        app, _ = self._run(_pos(1, price_current=3807.0))
        self.assertEqual(_sent(app), [(1, 3804.0, 3810.0)])

    def test_chi_nhich_len_khong_lui(self):
        app, _ = self._run(_pos(1, price_current=3807.0, sl=3804.0))
        self.assertEqual(_sent(app), [])
        app, _ = self._run(_pos(1, price_current=3808.1, sl=3804.0))
        self.assertEqual(_sent(app), [(1, 3806.0, 3810.0)])
        app, _ = self._run(_pos(1, price_current=3803.0, sl=3806.5))  # người dùng tự kéo cao hơn: không kéo xuống
        self.assertEqual(_sent(app), [])

    def test_sell(self):
        app, _ = self._run(_pos(1, typ=SELL, price_current=3795.0, sl=3805.0, tp=3790.0))
        self.assertEqual(_sent(app), [(1, 3798.0, 3790.0)])

    def test_tat_hoac_ma_tat_thi_khong_truot(self):
        app, _ = self._run(_pos(1, price_current=3807.0), trail=0.0)
        self.assertEqual(_sent(app), [])
        app, _ = self._run(_pos(1, price_current=3807.0), act=False)
        self.assertEqual(_sent(app), [])

    def test_sat_gia_qua_thi_cho(self):
        app = _app([_pos(1, price_current=3804.0)])
        app._get_symbol_tolerances = mock.Mock(return_value={"eps_equal": 0.05, "min_stop_dist": 3.0})
        self._run(None, app=app)
        self.assertEqual(_sent(app), [])

    def test_lenh_bot_tu_dat_sl_van_truot(self):
        """Lỗi 06/12: lệnh bot tự đặt SL (ô SL tự đặt) không bao giờ trượt SL."""
        holder = [_pos(1, price_current=3801.0, sl=0.0, tp=0.0)]
        app = _app()
        app._positions_get_checked = mock.Mock(side_effect=lambda symbol: list(holder))
        step = lambda: app._manual_be_step("XAUUSDm", 100.0, 0.2, act=True, sl_usd=5.0, trig_price=True, trail_usd=2.0)
        step()  # đặt SL 5 USD
        holder[0] = _pos(1, price_current=3807.0, sl=3795.0, tp=0.0)  # sàn đã nhận SL, lãi 7 USD
        rows = step()
        self.assertIn("bậc 3", rows[0]["status"])
        # người dùng xóa SL bot đặt -> không đặt lại, không trượt
        holder[0] = _pos(1, price_current=3809.0, sl=0.0, tp=0.0)
        rows = step()
        self.assertIn("bỏ SL", rows[0]["status"])

    def test_lenh_khong_sl_van_khoa_lai(self):
        app, _ = self._run(_pos(1, price_current=3805.0, sl=0.0))
        self.assertEqual(_sent(app), [(1, 3802.0, 3810.0)])

    def test_luong_nen_goi_truc_tiep(self):
        app = _app([_pos(1, price_current=3807.0)])
        t = threading.Thread(target=lambda: app._manual_be_step("XAUUSDm", 100.0, 0.2, trig_price=True, trail_usd=2.0))
        t.start()
        t.join()
        app._modify_position_sltp.assert_called_once()
        self.assertEqual(app._modify_position_sltp.call_args.args[1:], (3804.0, 3810.0))
        self.assertIn("khóa khoảng 4.00 USD", app.log.call_args.args[0])

    def _run_tp(self, pos, tp=5.0, trail=2.0):
        app = _app([pos])
        rows = app._manual_be_step("XAUUSDm", 100.0, 0.2, act=True, trig_price=True, tp_usd=tp, trail_usd=trail)
        closes = [c for c in app._dispatch_pos_action_async.call_args_list if c.args[0][0] == "MANUAL_TP"]
        return app, rows, closes

    def test_tp_va_truot_cham_tp_khong_dong(self):
        """08/12: có ô Chốt lời + trượt SL -> chạm Chốt lời không đóng, chưa trượt (lãi 6 < 5 + 2)."""
        p = _pos(1, price_current=3806.0)
        p.profit = 6.0
        app, rows, closes = self._run_tp(p)
        self.assertEqual(closes, [])
        self.assertEqual(_sent(app), [])
        self.assertIn("đã đạt Chốt lời 5 USD", rows[0]["status"])

    def test_tp_va_truot_chi_truot_sau_tp(self):
        p = _pos(1, price_current=3807.0)  # lãi 7 = TP 5 + 1 bậc -> khóa 5
        p.profit = 7.0
        app, rows, closes = self._run_tp(p)
        self.assertEqual(closes, [])
        self.assertEqual(_sent(app), [(1, 3805.0, 3810.0)])
        self.assertIn("sau Chốt lời bậc 1", rows[0]["status"])
        p = _pos(1, price_current=3809.5, sl=3805.0)  # lãi 9.5 -> bậc 2 -> khóa 7
        app, _, _ = self._run_tp(p)
        self.assertEqual(_sent(app), [(1, 3807.0, 3810.0)])
        p = _pos(1, price_current=3804.0)  # dưới TP: trượt không chạy (cách cũ sẽ khóa 2)
        app, _, _ = self._run_tp(p)
        self.assertEqual(_sent(app), [])

    def test_tp_va_truot_sell(self):
        p = _pos(1, typ=SELL, price_current=3791.0, sl=3805.0, tp=3780.0)  # lãi 9 -> bậc 2 -> khóa 7
        app, _, _ = self._run_tp(p)
        self.assertEqual(_sent(app), [(1, 3793.0, 3780.0)])

    def test_tp_khong_truot_thi_dong_ngay(self):
        p = _pos(1, price_current=3806.0)
        p.profit = 6.0
        _, rows, closes = self._run_tp(p, trail=0.0)
        self.assertEqual(len(closes), 1)
        self.assertIn("đang chốt lời", rows[0]["status"])

    def test_telegram_set_tr_va_xem(self):
        app = _app()
        app._ui_after = mock.Mock(side_effect=lambda ms, fn, *a: fn(*a))
        app.save_user_settings = mock.Mock()
        app._manual_mgr_tick = mock.Mock()
        app._mm_cfg_snap = {"XAUUSD": (True, 3.0, 0.2, 0.0, 0.0), "BTCUSD": (True, 100.0, 5.0, 0.0, 0.0)}
        self.assertIn("trượt SL mỗi 2 USD lãi", app._mm_set_command("set tr2"))
        self.assertEqual(app.manual_mgr_vars["XAUUSD"]["trail_usd"].get(), "2")
        app._mm_set_command("set btc tr3")
        self.assertEqual(app.manual_mgr_vars["BTCUSD"]["trail_usd"].get(), "3")
        app._mm_trail_snap = {"XAUUSD": 2.0}
        self.assertIn("Trượt SL: mỗi 2 USD lãi", app._mm_set_command("set xau"))
        self.assertEqual(app._mm_trail_usd("XAUUSD"), (2.0, ""))
        app.manual_mgr_vars["XAUUSD"]["trail_usd"].set("-1")
        self.assertEqual(app._mm_trail_usd("XAUUSD")[0], 0.0)
        self.assertIn("manual_trail_usd", b.PARAM_HELP_GUIDE)


class TestManualCover(unittest.TestCase):
    """06/12/2026: lệnh tay lãi gánh SL lệnh vào sau cùng chiều. Vàng giả lập: lot 0.01 -> 1 giá = 1 USD."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _run(self, positions, cover=True, trail=0.0, sl_usd=0.0):
        app = _app(positions)
        rows = app._manual_be_step("XAUUSDm", 100.0, 0.2, trig_price=True, trail_usd=trail, sl_usd=sl_usd, cover=cover)
        return app, {r["ticket"]: r for r in rows}

    def test_lenh_1_lai_8_gánh_lenh_2_lo_5(self):
        app, rows = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                               _pos(2, price_open=3807.0, price_current=3808.0, sl=3802.0)])
        self.assertEqual(_sent(app), [(1, 3805.2, 3810.0)])  # khóa 5 USD + BE+ 0.2
        self.assertIn("Gánh SL", rows[1]["status"])

    def test_chua_du_lai_thi_cho(self):
        app, rows = self._run([_pos(1, price_open=3800.0, price_current=3804.0, sl=3795.0),
                               _pos(2, price_open=3803.0, price_current=3804.0, sl=3798.0)])
        self.assertEqual(_sent(app), [])
        self.assertIn("chờ đủ lãi để gánh 5.00 USD", rows[1]["status"])

    def test_tat_thi_khong_ganh(self):
        app, _ = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                            _pos(2, price_open=3807.0, price_current=3808.0, sl=3802.0)], cover=False)
        self.assertEqual(_sent(app), [])

    def test_truot_sl_cao_hon_thi_lay_truot(self):
        app, _ = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                            _pos(2, price_open=3807.0, price_current=3808.0, sl=3802.0)], trail=2.0)
        self.assertEqual(_sent(app), [(1, 3806.0, 3810.0)])  # trượt khóa 6 > gánh 5.2

    def test_lenh_sau_khong_sl(self):
        app, rows = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                               _pos(2, price_open=3807.0, price_current=3808.0, sl=0.0)])
        self.assertEqual(_sent(app), [])
        self.assertIn("chưa có SL", rows[1]["status"])
        app, _ = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                            _pos(2, price_open=3807.0, price_current=3808.0, sl=0.0)], sl_usd=3.0)
        self.assertIn((1, 3803.2, 3810.0), _sent(app))  # gánh theo ô SL tự đặt 3 USD

    def test_lenh_sau_da_be_hoac_nguoc_chieu_khong_tinh(self):
        app, _ = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                            _pos(2, price_open=3806.0, price_current=3808.0, sl=3806.2)])
        self.assertEqual(_sent(app), [])
        app, _ = self._run([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                            _pos(2, typ=SELL, price_open=3809.0, price_current=3808.0, sl=3814.0, tp=3790.0)])
        self.assertEqual(_sent(app), [])

    def test_sell(self):
        app, _ = self._run([_pos(1, typ=SELL, price_open=3800.0, price_current=3792.0, sl=3805.0, tp=3780.0),
                            _pos(2, typ=SELL, price_open=3793.0, price_current=3792.0, sl=3797.0, tp=3780.0)])
        self.assertEqual(_sent(app), [(1, 3795.8, 3780.0)])  # khóa 4 USD + 0.2

    def test_lenh_giu_khong_dung(self):
        app = _app([_pos(1, price_open=3800.0, price_current=3808.0, sl=3795.0),
                    _pos(2, price_open=3807.0, price_current=3808.0, sl=3802.0)])
        app._cm_protect_set = {1}
        app._manual_be_step("XAUUSDm", 100.0, 0.2, trig_price=True, cover=True)
        self.assertEqual(_sent(app), [])

    def test_telegram_set_gop(self):
        app = _app()
        app._ui_after = mock.Mock(side_effect=lambda ms, fn, *a: fn(*a))
        app.save_user_settings = mock.Mock()
        app._manual_mgr_tick = mock.Mock()
        app._mm_cfg_snap = {"XAUUSD": (True, 3.0, 0.2, 0.0, 0.0), "BTCUSD": (True, 100.0, 5.0, 0.0, 0.0)}
        v = app.manual_mgr_vars
        r = app._mm_set_command("set gop on")
        self.assertIn("BẬT lệnh lãi gánh SL", r)
        self.assertIs(v["XAUUSD"]["cover"].get(), True)
        self.assertIs(v["XAUUSD"]["enabled"].get(), True)  # không đổi ô bật quản lý
        app._mm_set_command("set gop off")
        self.assertIs(v["XAUUSD"]["cover"].get(), False)
        app._mm_set_command("set btc gop on tr2")
        self.assertIs(v["BTCUSD"]["cover"].get(), True)
        self.assertEqual(v["BTCUSD"]["trail_usd"].get(), "2")
        self.assertIn("Không hiểu", app._mm_set_command("set gop on gop off"))
        app._mm_cover_snap = {"XAUUSD": True}
        self.assertIn("Lệnh lãi gánh SL lệnh vào sau: bật", app._mm_set_command("set xau"))
        self.assertIn("manual_cover", b.PARAM_HELP_GUIDE)


class TestManualCoverBotSl(unittest.TestCase):
    """Lỗi 07/12: lệnh bot tự đặt SL (ô SL tự đặt) không bao giờ gánh SL lệnh vào sau."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def test_lenh_bot_tu_dat_sl_van_ganh(self):
        book = {1: _pos(1, price_current=3800.2, sl=0.0, tp=0.0)}
        app = _app()
        app._positions_get_checked = mock.Mock(side_effect=lambda symbol: list(book.values()))
        step = lambda: app._manual_be_step("XAUUSDm", 100.0, 0.1, act=True, sl_usd=10.0, trig_price=True, cover=True)
        step()  # bot đặt SL lỗ 10 USD cho #1
        book[1] = _pos(1, price_current=3812.0, sl=3790.0, tp=0.0)
        step()  # sàn đã nhận SL
        book[2] = _pos(2, price_open=3812.0, price_current=3812.0, sl=3802.0, tp=0.0)
        app._dispatch_pos_action_async.reset_mock()
        step()
        self.assertIn((1, 3810.1, 0.0), _sent(app))


class TestManualOwnOnly(unittest.TestCase):
    """06/12/2026: chỉ quản lý lệnh tay lúc đầu chưa có SL lẫn TP; 11/12/2026: bạn kéo SL/TP thì bot vẫn quản lý."""
    def setUp(self):
        p = mock.patch.object(b, "mt5", FAKE_MT5)
        p.start()
        self.addCleanup(p.stop)

    def _step(self, app, positions, own=True, sl_usd=0.0, cover=False):
        app._positions_get_checked = mock.Mock(return_value=positions)
        app._dispatch_pos_action_async.reset_mock()
        rows = app._manual_be_step("XAUUSDm", 1.0, 0.2, trig_price=True, sl_usd=sl_usd, own_only=own, cover=cover)
        return {r["ticket"]: r for r in rows}

    def test_lenh_co_sl_luc_dau_thi_bot_khong_dung(self):
        app = _app()
        rows = self._step(app, [_pos(1, price_current=3803.0, sl=3797.0)])
        self.assertEqual(_sent(app), [])
        self.assertIn("bot không đụng", rows[1]["status"])
        app2 = _app()
        self._step(app2, [_pos(1, price_current=3803.0, sl=3797.0)], own=False)  # tắt ô: như cũ
        self.assertEqual(_sent(app2), [(1, 3800.2, 3810.0)])

    def test_lenh_chi_co_tp_cung_khong_dung(self):
        app = _app()
        self._step(app, [_pos(1, price_current=3790.0, sl=0.0, tp=3810.0)], sl_usd=5.0)
        self.assertEqual(_sent(app), [])

    def test_lenh_trong_bot_dat_sl_roi_quan_ly_tiep(self):
        app = _app()
        self._step(app, [_pos(1, price_current=3799.0, sl=0.0, tp=0.0)], sl_usd=10.0)
        self.assertEqual([x[:2] for x in _sent(app)], [(1, 3790.0)])
        # sàn nhận SL bot đặt -> vẫn là lệnh bot quản lý, lãi đủ thì dời BE
        rows = self._step(app, [_pos(1, price_current=3803.0, sl=3790.0, tp=0.0)], sl_usd=10.0)
        self.assertEqual([x[:2] for x in _sent(app)], [(1, 3800.2)])
        self.assertNotIn("bot không đụng", rows[1]["status"])
        # sàn nhận SL BE -> vẫn quản lý
        self._step(app, [_pos(1, price_current=3803.0, sl=3800.2, tp=0.0)], sl_usd=10.0)
        self.assertEqual(app._mm_managed_map()["1"]["sl"], 3800.2)

    def test_nguoi_dung_keo_sl_tp_van_quan_ly(self):
        # 11/12/2026 (người dùng yêu cầu): lệnh bot quản lý mà bạn kéo SL/TP -> bot VẪN quản lý theo mức mới
        app = _app()
        self._step(app, [_pos(1, price_current=3799.0, sl=0.0, tp=0.0)], sl_usd=10.0)
        self.assertEqual([x[:2] for x in _sent(app)], [(1, 3790.0)])                 # bot đặt SL
        rows = self._step(app, [_pos(1, price_current=3799.5, sl=3795.0, tp=0.0)], sl_usd=10.0)  # bạn kéo SL
        self.assertEqual(_sent(app), [])
        self.assertNotIn("bot không đụng", rows[1]["status"])
        self.assertEqual(app._mm_managed_map()["1"]["sl"], 3795.0)
        self.assertIn("bot vẫn quản lý theo mức mới", app.log.call_args.args[0])
        rows = self._step(app, [_pos(1, price_current=3803.0, sl=3795.0, tp=3830.0)], sl_usd=10.0)  # kéo thêm TP, lãi đủ
        self.assertEqual(_sent(app), [(1, 3800.2, 3830.0)])                           # dời BE, giữ TP bạn đặt
        app2 = _app()
        self._step(app2, [_pos(2, price_current=3799.0, sl=0.0, tp=0.0)])
        self._step(app2, [_pos(2, price_current=3803.0, sl=0.0, tp=3820.0)])           # thêm TP sau -> vẫn quản lý
        self.assertIn("2", app2._mm_managed_map())
        # lệnh GIỮ (/giu) thì bot không đụng
        app3 = _app()
        app3._cm_protected = mock.Mock(return_value={3})
        self._step(app3, [_pos(3, price_current=3799.0, sl=0.0, tp=0.0)])
        rows = self._step(app3, [_pos(3, price_current=3803.0, sl=3795.0, tp=0.0)])
        self.assertEqual(_sent(app3), [])
        self.assertIn("Lệnh GIỮ", rows[3]["status"])

    def test_quanly_nhan_lenh_co_sl_tu_dau(self):
        # 11/12/2026: Telegram /quanly <ticket> -> bot quản lý cả lệnh tay có SL/TP từ đầu
        app = _app()
        app._cm_protected = mock.Mock(return_value=set())
        app._cm_protect_save = mock.Mock()
        pos = [_pos(5, price_current=3801.0, sl=3797.0, tp=3810.0)]
        rows = self._step(app, pos)
        self.assertIn("bot không đụng", rows[5]["status"])
        app._pa_sym_snap = {"XAUUSD": "XAUUSDm"}
        app._mm_cfg_snap = {"XAUUSD": (True, 1.0, 0.2, 0.0, 0.0)}
        with mock.patch.object(b, "mt5", FAKE_MT5):
            txt = app._cm_protect_command("/quanly 5")
        self.assertIn("Bot nhận quản lý lệnh tay BUY #5", txt)
        rows = self._step(app, [_pos(5, price_current=3803.0, sl=3797.0, tp=3810.0)])
        self.assertEqual(_sent(app), [(5, 3800.2, 3810.0)])                           # lãi đủ -> dời BE, giữ TP
        self.assertEqual(app._mm_managed_map()["5"]["tp"], 3810.0)
        self.assertNotIn(5, app._mm_adopt)
        # không thấy lệnh / không phải lệnh tay / thiếu số
        self.assertIn("Không thấy lệnh #9", app._cm_protect_command("/quanly 9"))
        app._positions_get_checked = mock.Mock(return_value=[_pos(7, magic=20261201)])
        self.assertIn("không phải lệnh tay", app._cm_protect_command("/quanly 7"))
        self.assertIn("Gõ /quanly", app._cm_protect_command("/quanly"))

    def test_quanly_bo_giu(self):
        app = _app([_pos(6)])
        prot = {6}
        app._cm_protected = mock.Mock(return_value=prot)
        app._cm_protect_save = mock.Mock()
        app._pa_sym_snap = {"XAUUSD": "XAUUSDm"}
        txt = app._cm_protect_command("/quanly #6")
        self.assertEqual(prot, set())
        self.assertIn("Đã bỏ GIỮ", txt)

    def test_luu_file_va_nap_lai(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "manual_managed.json")
            app = _app()
            app._mm_managed_path = path
            self._step(app, [_pos(1, price_current=3799.0, sl=0.0, tp=0.0)], sl_usd=10.0)
            app2 = _app()
            app2._mm_managed_path = path
            self._step(app2, [_pos(1, price_current=3803.0, sl=3790.0, tp=0.0)], sl_usd=10.0)
            self.assertEqual([x[:2] for x in _sent(app2)], [(1, 3800.2)])  # nhớ SL 3790 do bot đặt
            self._step(app2, [])
            self._step(app2, [_pos(9, price_current=3799.0, sl=0.0, tp=0.0)])
            self.assertNotIn("1", app2._mm_managed_map())  # lệnh đã đóng: xóa khỏi danh sách

    def test_gánh_bo_qua_lenh_tu_quan(self):
        app = _app()
        self._step(app, [_pos(1, price_open=3800.0, price_current=3801.0, sl=0.0, tp=0.0)], cover=True)
        positions = [_pos(1, price_open=3800.0, price_current=3808.0, sl=0.0, tp=0.0),
                     _pos(2, price_open=3807.0, price_current=3808.0, sl=3802.0)]  # lệnh 2 vào đã có SL: tự quản
        app._positions_get_checked = mock.Mock(return_value=positions)
        app._manual_be_step("XAUUSDm", 100.0, 0.2, trig_price=True, own_only=True, cover=True)
        self.assertEqual(_sent(app), [])

    def test_telegram_set_rieng(self):
        app = _app()
        app._ui_after = mock.Mock(side_effect=lambda ms, fn, *a: fn(*a))
        app.save_user_settings = mock.Mock()
        app._manual_mgr_tick = mock.Mock()
        app._mm_cfg_snap = {"XAUUSD": (True, 3.0, 0.2, 0.0, 0.0), "BTCUSD": (True, 100.0, 5.0, 0.0, 0.0)}
        v = app.manual_mgr_vars
        v["XAUUSD"]["own_only"].set(True)
        self.assertIn("TẮT chỉ quản lý lệnh chưa có SL/TP", app._mm_set_command("set rieng off"))
        self.assertIs(v["XAUUSD"]["own_only"].get(), False)
        app._mm_set_command("set btc rieng on")
        self.assertIs(v["BTCUSD"]["own_only"].get(), True)
        app._mm_own_snap = {"XAUUSD": True}
        self.assertIn("Chỉ quản lý lệnh chưa có SL/TP: bật", app._mm_set_command("set xau"))
        self.assertIn("manual_own_only", b.PARAM_HELP_GUIDE)


if __name__ == "__main__":
    unittest.main()
