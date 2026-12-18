"""Telegram 19/11/2026: tin gọn 2 dòng, nút chỉ ở tin mới nhất, nút '🧠 Phân tích AI', báo đóng lệnh nhanh
(không ghi bộ đệm của luật giao dịch), lãi ngày tính từ cùng danh sách lệnh đã đóng. Toàn bộ mock, không mạng/MT5."""
import os
import queue
import sys
import threading
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b


class _Var:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v


def make_app(**kw):
    app = object.__new__(b.KronosDesktopApp)
    app.__dict__.update(
        root=types.SimpleNamespace(after=lambda ms, fn=None: fn() if fn else None),
        _telegram_api_call=mock.Mock(),
        _get_telegram_inline_keyboard=mock.Mock(return_value={"inline_keyboard": [[{"text": "x", "callback_data": "tg_stats"}]]}),
        _generate_telegram_stats_report=mock.Mock(return_value="report"),
        _tg_kb_lock=threading.Lock(), _tg_last_kb_msg_id=None,
        _telegram_queue=queue.Queue(), _telegram_sent_deal_tickets=set(),
        telegram_enabled_var=_Var(True),
        profile_ctx={"XAUUSD": {}, "BTCUSD": {}},
    )
    app.__dict__.update(kw)
    return app


class TestKeyboard(unittest.TestCase):
    def test_chi_con_nut_bao_cao(self):
        # 18/12/2026: bỏ bot tự động -> không còn nút Phân tích AI / Bật-Dừng Vàng, BTC
        app = make_app()
        del app.__dict__["_get_telegram_inline_keyboard"]  # dùng hàm thật
        kb = app._get_telegram_inline_keyboard()["inline_keyboard"]
        self.assertEqual(kb, [[{"text": "Báo cáo", "callback_data": "tg_stats"}]])


class TestSendWithKeyboard(unittest.TestCase):
    def _api(self):
        ids = iter([101, 102, 103])

        def call(token, method, data=None, timeout=15):
            if method == "sendMessage":
                return {"ok": True, "result": {"message_id": next(ids)}}
            return {"ok": True}
        return mock.Mock(side_effect=call)

    def test_go_nut_o_tin_truoc(self):
        app = make_app(_telegram_api_call=self._api())
        app._telegram_send_with_keyboard("T", "1", "tin 1")
        self.assertEqual(app._telegram_api_call.call_count, 1)
        app._telegram_send_with_keyboard("T", "1", "tin 2")
        calls = app._telegram_api_call.call_args_list
        self.assertEqual(calls[1][0][1], "sendMessage")
        self.assertIn("inline_keyboard", calls[1][0][2]["reply_markup"])
        self.assertEqual(calls[2][0][1], "editMessageReplyMarkup")
        self.assertEqual(calls[2][0][2]["message_id"], 101)
        self.assertEqual(calls[2][0][2]["reply_markup"], {"inline_keyboard": []})
        self.assertEqual(app._tg_last_kb_msg_id, 102)

    def test_mo_lai_app_van_go_nut_tin_cu(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "kb.json")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        app1 = make_app(_telegram_api_call=self._api(), _tg_kb_state_file=path)
        app1._telegram_send_with_keyboard("T", "1", "tin 1")  # mã 101, ghi ra file
        api2 = mock.Mock(side_effect=lambda t, m, d=None, timeout=15: {"ok": True, "result": {"message_id": 301}} if m == "sendMessage" else {"ok": True})
        app2 = make_app(_telegram_api_call=api2, _tg_kb_state_file=path)  # app mở lại: bộ nhớ trống
        app2._telegram_send_with_keyboard("T", "1", "tin 2")
        edit = app2._telegram_api_call.call_args_list[1][0]
        self.assertEqual((edit[1], edit[2]["message_id"]), ("editMessageReplyMarkup", 101))

    def test_go_nut_loi_mang_thi_thu_lai_lan_sau(self):
        ids = iter([201, 202])
        state = {"fail": True}

        def call(token, method, data=None, timeout=15):
            if method == "sendMessage":
                return {"ok": True, "result": {"message_id": next(ids)}}
            if state["fail"]:
                app._tg_tls_set("not_sent", "x")
                return None
            return {"ok": True}
        app = make_app(_telegram_api_call=mock.Mock(side_effect=call), _tg_last_kb_msg_id=100)
        app._telegram_send_with_keyboard("T", "1", "a")  # gỡ nút tin 100 lỗi mạng
        state["fail"] = False
        app._telegram_send_with_keyboard("T", "1", "b")
        edited = [c[0][2]["message_id"] for c in app._telegram_api_call.call_args_list if c[0][1] == "editMessageReplyMarkup"]
        self.assertEqual(edited, [100, 201, 100])  # lần sau gỡ tin 201 và thử lại tin 100

    def test_bam_nut_o_tin_cu_thi_go_nut_tin_do(self):
        # Tin 7 còn nút từ bản cũ (bot không nhớ), tin 50 đang giữ nút: bấm Báo cáo ở tin 7 -> gỡ nút cả 7 và 50
        app = make_app(_telegram_api_call=self._api(), _tg_last_kb_msg_id=50)
        app._handle_telegram_callback({"id": "c", "data": "tg_stats", "message": {"message_id": 7}}, "1", "T")
        edited = sorted(c[0][2]["message_id"] for c in app._telegram_api_call.call_args_list if c[0][1] == "editMessageReplyMarkup")
        self.assertEqual(edited, [7, 50])
        self.assertEqual(app._tg_last_kb_msg_id, 101)

    def test_gui_loi_khong_go_nut_cu(self):
        app = make_app(_telegram_api_call=mock.Mock(return_value=None), _tg_last_kb_msg_id=55)
        self.assertIsNone(app._telegram_send_with_keyboard("T", "1", "tin"))
        self.assertEqual(app._telegram_api_call.call_count, 1)
        self.assertEqual(app._tg_last_kb_msg_id, 55)


OFF2 = "VÀNG · AUTO TẮT\nBTC · AUTO TẮT"  # cả 2 mã AUTO TẮT: chỉ gửi chữ


class TestPlainTextAndChart(unittest.TestCase):
    """19/11/2026: tin Telegram chỉ chữ (giữ chấm 🟢/🔴) + nút Phân tích AI gửi kèm ảnh biểu đồ."""

    def test_bo_icon_giu_cham_xanh_do(self):
        f = b.KronosDesktopApp._tg_plain_text
        self.assertEqual(f("🧠 VÀNG · AI M5 lúc 19:00:03 · AUTO BẬT"), "VÀNG · AI M5 lúc 19:00:03 · AUTO BẬT")
        self.assertEqual(f("🟢 TÍN HIỆU [XAUUSD]: BUY"), "🟢 TÍN HIỆU [XAUUSD]: BUY")
        self.assertEqual(f("🔴 VÀNG SELL -7.58$"), "🔴 VÀNG SELL -7.58$")
        self.assertEqual(f("⏳ Đang canh vùng BUY ≤ 3718.79"), "Đang canh vùng BUY ≤ 3718.79")
        self.assertEqual(f("🟡 VÀNG: ⏸ DỪNG"), "VÀNG: DỪNG")
        self.assertEqual(f("🟠 BTC: ▶️ BẬT"), "BTC: BẬT")
        self.assertEqual(f("⏸️ TẠM DỪNG"), "TẠM DỪNG")
        self.assertEqual(f("3733.14 → 3733.49 · giữ 10s"), "3733.14 → 3733.49 · giữ 10s")
        self.assertEqual(f("📊 [X] BÁO CÁO\n   • Lãi ngày: +1$\n────"), "[X] BÁO CÁO\n   • Lãi ngày: +1$\n────")
        self.assertEqual(f("🧠"), "🧠")  # bỏ xong rỗng -> giữ nguyên

    def test_payload_api_bo_icon_ca_nut(self):
        app = make_app()
        del app.__dict__["_telegram_api_call"]
        sent = {}

        class _Resp:
            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

            def read(s):
                return b'{"ok": true}'

        def fake_open(req, context=None, timeout=None):
            import json
            sent.update(json.loads(req.data.decode("utf-8")))
            return _Resp()
        data = {"chat_id": "1", "text": "🧠 VÀNG\n🟢 TÍN HIỆU",
                "reply_markup": {"inline_keyboard": [[{"text": "📊 Báo cáo", "callback_data": "tg_stats"}]]}}
        with mock.patch.object(b.urllib.request, "urlopen", side_effect=fake_open):
            app._telegram_api_call("T", "sendMessage", data)
        self.assertEqual(sent["text"], "VÀNG\n🟢 TÍN HIỆU")
        self.assertEqual(sent["reply_markup"]["inline_keyboard"][0][0]["text"], "Báo cáo")
        self.assertEqual(data["text"], "🧠 VÀNG\n🟢 TÍN HIỆU")  # không sửa dict gốc


class TestStoreCacheFlag(unittest.TestCase):
    def _app(self):
        return make_app(_get_profile_magic_number=lambda pk: 1, _resolve_profile_by_symbol=lambda s: "XAUUSD",
                        _mt5_lock=threading.RLock(), _cached_closed_deals_map={})

    def test_khong_ghi_bo_dem_khi_store_cache_false(self):
        fake_mt5 = types.SimpleNamespace(history_deals_get=lambda *a, **k: (), history_orders_get=lambda *a, **k: ())
        with mock.patch.object(b, "MT5_AVAILABLE", True), mock.patch.object(b, "mt5", fake_mt5):
            app = self._app()
            app._get_closed_deals_by_range(symbol="XAUUSDm", use_cache=False, profile_key="XAUUSD", store_cache=False)
            self.assertEqual(app._cached_closed_deals_map, {})
            app._get_closed_deals_by_range(symbol="XAUUSDm", use_cache=False, profile_key="XAUUSD")
            self.assertEqual(len(app._cached_closed_deals_map), 1)


if __name__ == "__main__":
    unittest.main()
