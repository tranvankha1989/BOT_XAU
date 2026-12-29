"""Telegram nhanh hơn (29/12/2026): luồng nền đọc bản chụp ô Mục 2 thay vì ô Tk; giữ kết nối Telegram để dùng lại. Toàn mock."""
import os
import sys
import threading
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b
from test_phase1 import make_app


def run_in_thread(fn):
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("v", fn()))
    t.start()
    t.join(5)
    return out.get("v")


class TestTgCfgSnap(unittest.TestCase):
    def test_luong_nen_doc_ban_chup_khong_dong_o_tk(self):
        app = make_app()
        bad = types.SimpleNamespace(get=mock.Mock(side_effect=AssertionError("luồng nền không được đọc ô Tk")))
        app.telegram_bot_token_var = bad
        app.telegram_chat_id_var = bad
        app._tg_cfg_snap = {"enabled": True, "bot_token": "T", "chat_id": "", "admin_ids": "111, 222"}
        self.assertEqual(run_in_thread(lambda: app._tg_cfg("bot_token")), "T")
        self.assertEqual(run_in_thread(app._tg_target_chat_id), "111")  # nhóm trống -> người điều khiển đầu tiên
        bad.get.assert_not_called()

    def test_luong_giao_dien_doc_thang_va_pump_chup(self):
        app = make_app()
        app.root = types.SimpleNamespace(after=mock.Mock())
        app.telegram_enabled_var = types.SimpleNamespace(get=lambda: True)
        app.telegram_bot_token_var = types.SimpleNamespace(get=lambda: "  TOK ")
        app.telegram_chat_id_var = types.SimpleNamespace(get=lambda: "-100")
        app.telegram_admin_ids_var = types.SimpleNamespace(get=lambda: "111")
        self.assertEqual(app._tg_cfg("bot_token"), "TOK")
        app._tg_cfg_pump()
        self.assertEqual(app._tg_cfg_snap, {"enabled": True, "bot_token": "TOK", "chat_id": "-100", "admin_ids": "111"})
        app.root.after.assert_called_once_with(1000, app._tg_cfg_pump)

    def test_chua_co_ban_chup_thi_doc_thang(self):
        app = make_app()
        app.telegram_chat_id_var = types.SimpleNamespace(get=lambda: "-5")
        self.assertEqual(run_in_thread(lambda: app._tg_cfg("chat_id")), "-5")


class FakeConn:
    made = []
    plan = []  # mỗi phần tử: Exception (ném ở request), ("resp_exc", exc) hoặc (status, body)

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.sock, self.timeout, self.closed, self.reqs = host, None, timeout, False, []
        FakeConn.made.append(self)

    def request(self, method, path, body=None, headers=None):
        step = FakeConn.plan[0]
        if isinstance(step, Exception):
            FakeConn.plan.pop(0)
            raise step
        self.sock = types.SimpleNamespace(settimeout=lambda t: None)
        self.reqs.append((method, path, body))

    def getresponse(self):
        step = FakeConn.plan.pop(0)
        if step[0] == "resp_exc":
            raise step[1]
        status, body = step
        return types.SimpleNamespace(status=status, reason="x", headers={}, will_close=False, read=lambda: body)

    def close(self):
        self.closed, self.sock = True, None


class TestTgKeepAlive(unittest.TestCase):
    TOKEN = "123:SECRET"

    def call(self, app, plan, method="sendMessage", data=None, select_ready=False):
        FakeConn.plan = list(plan)
        with mock.patch("http.client.HTTPSConnection", FakeConn), \
                mock.patch("select.select", return_value=([1] if select_ready else [], [], [])):
            return app._telegram_api_call(self.TOKEN, method, data if data is not None else {"chat_id": "1", "text": "a"})

    def setUp(self):
        FakeConn.made = []

    def test_dung_lai_ket_noi(self):
        app = make_app(_tg_strip_icons_payload=lambda d: d)
        self.assertEqual(self.call(app, [(200, b'{"ok": true, "n": 1}')]), {"ok": True, "n": 1})
        self.assertEqual(self.call(app, [(200, b'{"ok": true, "n": 2}')]), {"ok": True, "n": 2})
        self.assertEqual(len(FakeConn.made), 1)
        self.assertEqual(FakeConn.made[0].reqs[0][:2], ("POST", "/bot123:SECRET/sendMessage"))

    def test_ket_noi_da_dong_thi_mo_moi(self):
        app = make_app(_tg_strip_icons_payload=lambda d: d)
        self.call(app, [(200, b'{"ok": true}')])
        self.call(app, [(200, b'{"ok": true}')], select_ready=True)  # Telegram đã đóng kết nối cũ
        self.assertEqual(len(FakeConn.made), 2)
        self.assertTrue(FakeConn.made[0].closed)

    def test_gui_loi_tren_ket_noi_cu_thu_lai_1_lan(self):
        app = make_app(_tg_strip_icons_payload=lambda d: d)
        self.call(app, [(200, b'{"ok": true}')])
        res = self.call(app, [ConnectionResetError("reset"), (200, b'{"ok": true}')])
        self.assertEqual(res, {"ok": True})
        self.assertEqual(len(FakeConn.made), 2)

    def test_chua_ket_noi_duoc_la_chua_gui(self):
        app = make_app(_tg_strip_icons_payload=lambda d: d)
        self.assertIsNone(self.call(app, [TimeoutError("timed out")]))
        self.assertEqual(app._tg_tls_get("kind"), "not_sent")

    def test_cho_tra_loi_qua_gio_la_da_gui(self):
        app = make_app(_tg_strip_icons_payload=lambda d: d)
        self.assertIsNone(self.call(app, [("resp_exc", TimeoutError("timed out"))]))
        self.assertEqual(app._tg_tls_get("kind"), "sent_slow")
        self.assertTrue(FakeConn.made[0].closed)

    def test_ma_loi_http_doc_mo_ta(self):
        app = make_app(_tg_strip_icons_payload=lambda d: d)
        self.assertIsNone(self.call(app, [(409, b'{"ok": false, "description": "Conflict"}')], method="getUpdates", data={}))
        self.assertEqual(app._tg_tls_get("kind"), "http")
        self.assertIn("HTTP 409 (máy khác đang nghe cùng token): Conflict", app._tg_last_error)
        self.assertNotIn(self.TOKEN, app._tg_last_error)


class TestReportBg(unittest.TestCase):
    def test_bao_cao_chay_luong_rieng(self):
        app = make_app(_telegram_api_call=mock.Mock(), _sigcopy_snap={})
        app._tg_bg = mock.Mock()
        app._handle_telegram_command("/stats", "1", "T")
        app._tg_bg.assert_called_once_with(app._tg_send_report, "T", "1")


if __name__ == "__main__":
    unittest.main()
