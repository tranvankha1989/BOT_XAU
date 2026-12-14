"""Test cảnh báo giá Telegram (06/12/2026): 'cb xau 4000' đặt, giá chạm thì báo 1 lần rồi xóa; 'cb xau off', 'cb off',
'cb' xem; lưu file. Toàn bộ mock, không MT5 / Telegram thật."""
import json
import os
import queue
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import mt5_scalping_bot as b  # noqa: E402


class FakeMT5:
    def __init__(self):
        self.px = {
            "XAUUSDm": 3990.0, "BTCUSDm": 60000.0, "USOILm": 60.0,
            "ETHUSDm": 1484.77, "GBPUSDm": 1.2891, "USTECm": 26489.9,
            "USDCADm": 1.4150, "XAGUSDm": 43.062, "EURUSDm": 1.07665,
            "DXYm": 105.664,
        }
        self.visible = {k: (k in ("XAUUSDm", "BTCUSDm", "USOILm")) for k in self.px}
        self.selected = []

    def symbol_select(self, s, enable=True):
        if s in self.px:
            self.visible[s] = bool(enable)
            self.selected.append(s)
            return True
        return False

    def symbol_info_tick(self, s):
        return SimpleNamespace(bid=self.px[s]) if (s in self.px and self.visible.get(s, True)) else None

    def symbol_info(self, s):
        if s not in self.px:
            return None
        dg = 5 if s.startswith(("GBPUSD", "EURUSD", "USDCAD")) else (3 if s.startswith(("USOIL", "XAGUSD", "DXY")) else 2)
        return SimpleNamespace(digits=dg, visible=self.visible.get(s, True), bid=self.px[s])


def _app(path=None):
    app = object.__new__(b.KronosDesktopApp)
    app._mt5_lock = threading.RLock()
    app.log = mock.Mock()
    app._write_file_log = mock.Mock()
    app._pa_path = path
    app._pa_sym_snap = {"XAUUSD": "XAUUSDm", "BTCUSD": "BTCUSDm", "USOIL": "USOILm"}
    app._telegram_queue = queue.Queue()
    app._cm_tg_on = True
    return app


class TestPriceAlerts(unittest.TestCase):
    def setUp(self):
        self.mt5 = FakeMT5()
        p = mock.patch.object(b, "mt5", self.mt5)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "price_alerts.json")

    def _sent(self, app):
        out = []
        while not app._telegram_queue.empty():
            out.append(app._telegram_queue.get()[0])
        return out

    def test_dat_cham_len_thi_bao_1_lan_roi_xoa(self):
        app = _app(self.path)
        r = app._pa_command("cb xau 4000")
        self.assertIn("LÊN tới", r)
        self.assertIn("3990.00", r)
        app._pa_tick()
        self.assertEqual(self._sent(app), [])
        self.mt5.px["XAUUSDm"] = 4000.2
        app._pa_tick()
        msgs = self._sent(app)
        self.assertEqual(len(msgs), 1)
        self.assertIn("CẢNH BÁO GIÁ Vàng", msgs[0])
        self.assertIn("lên tới 4000", msgs[0])
        app._pa_tick()
        self.assertEqual(self._sent(app), [])  # chỉ báo 1 lần
        self.assertEqual(app._pa_alerts(), [])

    def test_xuong_toi_va_nhieu_muc(self):
        app = _app(self.path)
        r = app._pa_command("cb btc 59000 61000 59000")
        self.assertIn("XUỐNG tới", r)
        self.assertIn("đã có, bỏ qua", r)
        self.assertEqual(len(app._pa_alerts()), 2)
        self.mt5.px["BTCUSDm"] = 58990.0
        app._pa_tick()
        msgs = self._sent(app)
        self.assertEqual(len(msgs), 1)
        self.assertIn("xuống tới 59000", msgs[0])
        self.assertIn("Còn 1 cảnh báo BTC", msgs[0])

    def test_off_tung_ma_va_tat_ca_va_xem(self):
        app = _app(self.path)
        app._pa_command("cb xau 4000")
        app._pa_command("cb usoil 61,5")
        app._pa_command("cb btc 65000")
        self.assertIn("Dầu: 61.5", app._pa_command("cb"))
        self.assertIn("Đã xóa 1 cảnh báo giá Vàng", app._pa_command("cb xau off"))
        self.assertNotIn("Vàng", app._pa_command("cb").split("\nCú pháp")[0])
        self.assertIn("Chưa có cảnh báo giá nào cho Vàng", app._pa_command("cb xau"))
        self.assertIn("Đã xóa tất cả 2", app._pa_command("cb off"))
        self.assertEqual(app._pa_alerts(), [])

    def test_ghi_chu_kem_canh_bao(self):
        app = _app(self.path)
        r = app._pa_command("cb btc 59000 chốt bớt lệnh", raw="cb btc 59000 Chốt bớt lệnh")
        self.assertIn("Ghi chú: Chốt bớt lệnh", r)
        self.assertIn("[Chốt bớt lệnh]", app._pa_command("cb"))
        # Cùng mức giá + ghi chú mới -> đổi ghi chú, không thêm cảnh báo
        app._pa_command("cb btc 59000 vào lệnh", raw="cb btc 59000 Vào lệnh")
        self.assertEqual(len(app._pa_alerts()), 1)
        self.mt5.px["BTCUSDm"] = 58990.0
        app._pa_tick()
        msgs = self._sent(app)
        self.assertEqual(len(msgs), 1)
        self.assertIn("Ghi chú: Vào lệnh", msgs[0])

    def test_sai_cu_phap(self):
        app = _app(self.path)
        self.assertIn("Không hiểu mã", app._pa_command("cb pi 0.1"))
        self.assertIn("Không hiểu mã", app._pa_command("cb okb 80"))
        self.assertIn("không hợp lệ", app._pa_command("cb xau abc"))
        self.assertIn("không hợp lệ", app._pa_command("cb xau -5"))
        self.assertEqual(app._pa_alerts(), [])

    def test_7_cap_moi_tu_chon_hau_to_va_bat_market_watch(self):
        app = _app(self.path)
        cases = [
            ("CB ETH 1500", "ETH", "ETHUSDm", "ETHUSD", 1500.5, "up"),
            ("cb GU 1.29", "GBPUSD", "GBPUSDm", "GBPUSD", 1.2905, "up"),
            ("cb USTec 26500", "USTEC", "USTECm", "USTEC", 26510.0, "up"),
            ("CB CAD 1.42", "USDCAD", "USDCADm", "USDCAD", 1.421, "up"),
            ("cb XAG 43.5", "Bạc (XAG)", "XAGUSDm", "XAGUSD", 43.6, "up"),
            ("CB Euro 1.07", "EURUSD", "EURUSDm", "EURUSD", 1.069, "down"),
            ("cb DXY 106", "DXY", "DXYm", "DXY", 106.1, "up"),
        ]
        # Kiểm tra thêm bí danh không phân biệt hoa thường (USD -> USDCAD, USOI -> Dầu, nas100 -> USTEC, bac -> Bạc, EU -> EURUSD)
        self.assertIn("Dầu", app._pa_command("CB USOI 62"))
        self.assertIn("USDCAD", app._pa_command("cb USD 1.41"))
        self.assertIn("USTEC", app._pa_command("CB NAS100 26600"))
        self.assertIn("Bạc (XAG)", app._pa_command("CB BAC 44"))
        self.assertIn("EURUSD", app._pa_command("CB EU 1.08"))
        app._pa_command("CB OFF")
        for cmd, name, sym, pk, trig_px, exp_dir in cases:
            r = app._pa_command(cmd)
            self.assertIn(name, r)
            self.assertIn(sym, r)
            self.assertIn(sym, self.mt5.selected)
        self.assertEqual(len(app._pa_alerts()), 7)
        # Kiểm tra nạp lại từ file giữ đủ 7 mã mới
        app_reload = _app(self.path)
        self.assertEqual(len(app_reload._pa_alerts()), 7)
        # Chạm giá -> bắn cảnh báo cho từng mã
        for _, name, sym, _, trig_px, _ in cases:
            self.mt5.px[sym] = trig_px
        app._pa_tick()
        msgs = self._sent(app)
        self.assertEqual(len(msgs), 7)
        joined = "\n".join(msgs)
        for _, name, sym, _, _, _ in cases:
            self.assertIn(f"CẢNH BÁO GIÁ {name} ({sym})", joined)
        self.assertEqual(app._pa_alerts(), [])

    def test_canh_bao_khi_san_khong_co_dxy(self):
        self.mt5.px.pop("DXYm", None)
        app = _app(self.path)
        r = app._pa_command("cb dxy 106")
        self.assertIn("chưa thấy mã DXY", r)
        self.assertEqual(len(app._pa_alerts()), 1)
        self.assertIsNone(app._pa_alerts()[0]["dir"])

    def test_luu_file_va_nap_lai(self):
        app = _app(self.path)
        app._pa_command("cb xau 4000")
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), [{"pk": "XAUUSD", "price": 4000.0, "dir": "up"}])
        app2 = _app(self.path)
        self.assertEqual(app2._pa_alerts(), [{"pk": "XAUUSD", "price": 4000.0, "dir": "up"}])

    def test_khong_doc_duoc_gia_luc_dat_thi_xac_dinh_chieu_o_lan_kiem_tra_dau(self):
        app = _app(self.path)
        app._pa_sym_snap = {}
        self.assertIn("báo khi giá chạm", app._pa_command("cb xau 3980"))
        app._pa_sym_snap = {"XAUUSD": "XAUUSDm"}
        app._pa_tick()  # giá 3990 > 3980 -> chờ giá XUỐNG và lưu luôn chiều xuống vào file
        self.assertEqual(self._sent(app), [])
        self.assertEqual(app._pa_alerts()[0]["dir"], "down")
        app2 = _app(self.path)
        self.assertEqual(app2._pa_alerts()[0]["dir"], "down")
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_khong_co_canh_bao_thi_khong_doc_mt5_va_replay_khong_loi(self):
        app = _app(None)
        self.mt5.symbol_info_tick = mock.Mock(side_effect=AssertionError("không được gọi"))
        app._pa_tick()
        bare = object.__new__(b.KronosDesktopApp)  # như Replayer: không chạy __init__
        bare._pa_tick()

    def test_telegram_chi_nguoi_dieu_khien(self):
        app = _app(self.path)
        app._telegram_api_call = mock.Mock()
        app._tg_deny_control_text = mock.Mock(return_value="KHONG")
        app._tg_can_control = mock.Mock(return_value=False)
        app._handle_telegram_command("cb xau 4000", "1", "T", from_id="9")
        self.assertEqual(app._pa_alerts(), [])
        app._tg_can_control = mock.Mock(return_value=True)
        app._handle_telegram_command("CB XAU 4000", "1", "T", from_id="9")
        self.assertEqual(len(app._pa_alerts()), 1)
        self.assertIn("Cảnh báo giá Vàng", app._telegram_api_call.call_args.args[2]["text"])


if __name__ == "__main__":
    unittest.main()
