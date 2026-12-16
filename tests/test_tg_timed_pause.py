"""Lệnh Telegram 'dung N' (16/12/2026): tạm dừng bot N phút rồi tự chạy lại đúng các hồ sơ đang chạy.
Toàn bộ mock, không Telegram / MT5 thật."""
import os
import queue
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import mt5_scalping_bot as b  # noqa: E402


class FakeTimer:
    made = []

    def __init__(self, sec, fn):
        self.sec, self.fn, self.cancelled, self.daemon = sec, fn, False, False
        FakeTimer.made.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        if not self.cancelled:
            self.fn()


def _app(running=("XAUUSD",)):
    app = object.__new__(b.KronosDesktopApp)
    app.log = mock.Mock()
    app._telegram_queue = queue.Queue()
    app.profile_ctx = {pk: {"auto_loop_running": pk in running} for pk in ("XAUUSD", "BTCUSD")}
    app._ui_after = mock.Mock(side_effect=lambda ms, fn, *a: fn(*a))
    app.stop_auto_scan = mock.Mock()
    app.start_auto_scan = mock.Mock()
    app._tg_can_control = mock.Mock(return_value=True)
    app._telegram_send_with_keyboard = mock.Mock()
    app._telegram_api_call = mock.Mock()
    app.root = mock.Mock()
    return app


class TestTgTimedPause(unittest.TestCase):
    def setUp(self):
        FakeTimer.made = []
        p = mock.patch.object(b.threading, "Timer", FakeTimer)
        p.start()
        self.addCleanup(p.stop)

    def test_dung_30_dung_roi_tu_chay_lai(self):
        app = _app()
        app._handle_telegram_command("dung 30", "1", "T", from_id="1")
        app.stop_auto_scan.assert_called_once_with("XAUUSD")  # BTC không chạy thì không đụng
        self.assertEqual(len(FakeTimer.made), 1)
        self.assertEqual(FakeTimer.made[0].sec, 1800.0)
        self.assertIn("TẠM DỪNG BOT 30 PHÚT", app._telegram_send_with_keyboard.call_args.args[2])
        FakeTimer.made[0].fire()
        app.start_auto_scan.assert_called_once_with("XAUUSD")
        self.assertIn("bot đã chạy lại", app._telegram_queue.get_nowait()[0])

    def test_cac_cach_go(self):
        for txt in ("Dừng 15", "/pause 15", "dung15p", "tạm dừng 15 phút", "stop 15m"):
            FakeTimer.made = []
            app = _app()
            app._handle_telegram_command(txt, "1", "T", from_id="1")
            self.assertEqual(len(FakeTimer.made), 1, txt)
            self.assertEqual(FakeTimer.made[0].sec, 900.0, txt)

    def test_resume_huy_hen_gio(self):
        app = _app()
        app._handle_telegram_command("dung 30", "1", "T", from_id="1")
        app._handle_telegram_command("/resume", "1", "T", from_id="1")
        self.assertTrue(FakeTimer.made[0].cancelled)
        FakeTimer.made[0].fire()
        app.start_auto_scan.assert_not_called()  # /resume bật qua root.after (mock), hẹn giờ cũ không bật thêm

    def test_dung_moi_thay_hen_cu(self):
        app = _app()
        app._handle_telegram_command("dung 30", "1", "T", from_id="1")
        app.profile_ctx["XAUUSD"]["auto_loop_running"] = True
        app._handle_telegram_command("dung 5", "1", "T", from_id="1")
        self.assertTrue(FakeTimer.made[0].cancelled)
        self.assertEqual(FakeTimer.made[1].sec, 300.0)

    def test_khong_chay_hoac_so_phut_sai(self):
        app = _app(running=())
        app._handle_telegram_command("dung 30", "1", "T", from_id="1")
        self.assertEqual(FakeTimer.made, [])
        self.assertIn("không có gì để tạm dừng", app._telegram_send_with_keyboard.call_args.args[2])
        app = _app()
        app._handle_telegram_command("dung 2000", "1", "T", from_id="1")
        self.assertEqual(FakeTimer.made, [])
        app.stop_auto_scan.assert_not_called()

    def test_nguoi_khong_co_quyen_bi_tu_choi(self):
        app = _app()
        app._tg_can_control = mock.Mock(return_value=False)
        app._tg_deny_control_text = mock.Mock(return_value="KHONG")
        app._handle_telegram_command("dung 30", "1", "T", from_id="9")
        app.stop_auto_scan.assert_not_called()
        self.assertEqual(FakeTimer.made, [])


if __name__ == "__main__":
    unittest.main()
