"""Telegram đổi cách vào lệnh bot Vàng (17/12/2026): buy/sell limit = Buy Sell 2 đầu + BẬT đảo chiều, buy/sell stop = TẮT
đảo chiều, 'phân tích ai' / 'phantichai' = Phân tích AI. Toàn bộ mock, không gọi mạng/MT5."""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b  # noqa: E402


class FakeVar:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


def make_app(active="XAUUSD", can=True):
    app = object.__new__(b.KronosDesktopApp)
    smap = {"trade_method": FakeVar(b.TRADE_METHODS[0]), "ssb_reverse": FakeVar(False), "ssb_mode": FakeVar("Nến M5")}
    app.__dict__.update(
        root=types.SimpleNamespace(after=lambda ms, fn=None: fn() if fn else None),
        start_auto_scan=mock.Mock(), stop_auto_scan=mock.Mock(),
        _telegram_api_call=mock.Mock(), _telegram_send_with_keyboard=mock.Mock(),
        _tg_can_control=mock.Mock(return_value=can), _tg_deny_control_text=mock.Mock(return_value="khong duoc"),
        _ui_after=lambda ms, fn, *a: fn(*a), _get_settings_vars_map=mock.Mock(return_value=smap),
        save_user_settings=mock.Mock(return_value=True), apply_live_settings_and_rescan=mock.Mock(),
        log=mock.Mock(), log_error=mock.Mock(), active_profile_key=active,
        profile_settings={"XAUUSD": {"trade_method": b.TRADE_METHODS[0]}},
        profile_ctx={"XAUUSD": {"auto_loop_running": True}, "BTCUSD": {}},
    )
    return app, smap


class TestTelegramMode(unittest.TestCase):
    def test_limit_bat_dao_chieu(self):
        for t in ("buy limit", "SELL LIMIT", "/buylimit", "  Sell   Limit "):
            app, smap = make_app()
            app._handle_telegram_command(t, "1", "T")
            self.assertEqual(smap["trade_method"].v, b.TRADE_METHODS[1])
            self.assertIs(smap["ssb_reverse"].v, True)
            self.assertEqual(smap["ssb_mode"].v, b.KronosDesktopApp.SS_MODE_SCALP)
            app.save_user_settings.assert_called_once()
            app.apply_live_settings_and_rescan.assert_called_once()
            self.assertIn("BẬT ĐÁNH ĐẢO CHIỀU", app._telegram_send_with_keyboard.call_args[0][2])

    def test_stop_tat_dao_chieu(self):
        for t in ("buy stop", "sell stop", "SellStop"):
            app, smap = make_app()
            smap["ssb_reverse"].v = True
            app._handle_telegram_command(t, "1", "T")
            self.assertEqual(smap["trade_method"].v, b.TRADE_METHODS[1])
            self.assertIs(smap["ssb_reverse"].v, False)
            self.assertEqual(smap["ssb_mode"].v, "Nến M5")  # tắt đảo chiều không đổi kiểu đặt lệnh
            self.assertIn("TẮT ĐÁNH ĐẢO CHIỀU", app._telegram_send_with_keyboard.call_args[0][2])

    def test_phan_tich_ai_ve_kronos(self):
        for t in ("Phân tích AI", "phantichai", "phan tich ai"):
            app, smap = make_app()
            smap["trade_method"].v = b.TRADE_METHODS[1]
            app._handle_telegram_command(t, "1", "T")
            self.assertEqual(smap["trade_method"].v, b.TRADE_METHODS[0])
            self.assertIn("PHÂN TÍCH AI", app._telegram_send_with_keyboard.call_args[0][2])

    def test_tab_khac_dang_mo_thi_ghi_ho_so_vang(self):
        app, smap = make_app(active="BTCUSD")
        app._handle_telegram_command("sell limit", "1", "T")
        self.assertEqual(smap["trade_method"].v, b.TRADE_METHODS[0])  # ô của tab BTC không bị đổi
        self.assertEqual(app.profile_settings["XAUUSD"]["trade_method"], b.TRADE_METHODS[1])
        self.assertIs(app.profile_settings["XAUUSD"]["ssb_reverse"], True)
        app.apply_live_settings_and_rescan.assert_not_called()

    def test_nguoi_khac_khong_duoc_doi(self):
        app, smap = make_app(can=False)
        app._handle_telegram_command("buy limit", "1", "T")
        self.assertEqual(smap["trade_method"].v, b.TRADE_METHODS[0])
        app.save_user_settings.assert_not_called()

    def test_tin_keo_khong_kich_hoat(self):
        app, smap = make_app()
        app._handle_telegram_command("BUY LIMIT 4200 SL 4190", "1", "T")
        self.assertEqual(smap["trade_method"].v, b.TRADE_METHODS[0])
        app.save_user_settings.assert_not_called()

    def test_huong_dan_moi_lenh_1_dong(self):
        app, _ = make_app()
        app._handle_telegram_command("abc", "1", "T")
        txt = app._telegram_api_call.call_args[0][2]["text"]
        lines = txt.split("\n")
        self.assertGreater(len(lines), 15)
        self.assertTrue(all(ln.startswith("- ") for ln in lines[1:]))
        self.assertIn("- buy limit / sell limit", txt)


class TestTelegramChot50(unittest.TestCase):
    def _app(self, active="XAUUSD", can=True, half=False, lot="0.04"):
        app, smap = make_app(active=active, can=can)
        smap["ssb_half_1r"] = FakeVar(half)
        app.profile_settings["XAUUSD"].update(ssb_half_1r=half, ssb_lot=lot, trade_method=b.TRADE_METHODS[1],
                                              ssb_mode=b.KronosDesktopApp.SS_MODE_SCALP)
        app._get_profile_cfg = lambda pk: app.profile_settings[pk]
        return app, smap

    def _txt(self, app):
        return app._telegram_send_with_keyboard.call_args[0][2]

    def test_bat_tat(self):
        for t in ("chot50 on", "/chot50 bat", "Chốt 50 bật", "CHOT50 ON"):
            app, smap = self._app()
            app._handle_telegram_command(t, "1", "T")
            self.assertIs(smap["ssb_half_1r"].v, True)
            app.save_user_settings.assert_called_once()
            app.apply_live_settings_and_rescan.assert_called_once()
            self.assertIn("ĐÃ BẬT Ô CHỐT 50% TẠI 1R", self._txt(app))
            self.assertNotIn("không chia đôi", self._txt(app))
        app, smap = self._app(half=True)
        app._handle_telegram_command("chot50 off", "1", "T")
        self.assertIs(smap["ssb_half_1r"].v, False)
        self.assertIn("ĐÃ TẮT", self._txt(app))

    def test_xem_khong_doi(self):
        app, smap = self._app(half=True)
        app._handle_telegram_command("chot50 xem", "1", "T")
        self.assertIs(smap["ssb_half_1r"].v, True)
        app.save_user_settings.assert_not_called()
        self.assertIn("ĐANG BẬT", self._txt(app))

    def test_lot_nho_thi_nhac(self):
        app, _ = self._app(lot="0.01")
        app._handle_telegram_command("chot50 on", "1", "T")
        self.assertIn("không chia đôi", self._txt(app))

    def test_tab_khac_va_nguoi_khac(self):
        app, smap = self._app(active="BTCUSD")
        app._handle_telegram_command("chot50 on", "1", "T")
        self.assertIs(smap["ssb_half_1r"].v, False)
        self.assertIs(app.profile_settings["XAUUSD"]["ssb_half_1r"], True)
        app.apply_live_settings_and_rescan.assert_not_called()
        app, smap = self._app(can=False)
        app._handle_telegram_command("chot50 on", "1", "T")
        self.assertIs(smap["ssb_half_1r"].v, False)
        app.save_user_settings.assert_not_called()

    def test_huong_dan_co_lenh(self):
        app, _ = make_app()
        app._handle_telegram_command("abc", "1", "T")
        self.assertIn("- chot50 on / chot50 off / chot50 xem", app._telegram_api_call.call_args[0][2]["text"])


if __name__ == "__main__":
    unittest.main()
