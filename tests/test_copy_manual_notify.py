"""Test báo Telegram lệnh copy / lệnh tay (dời BE, đóng lệnh), lệnh GIỮ (/giu) và thống kê copy/tay (02/12/2026). Toàn mock."""
import os
import sys
import types
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_signal_copy import make_app, b  # noqa: E402

CP = b.KronosDesktopApp.SIGCOPY_MAGIC


def pos(ticket, typ=0, magic=CP, open_=3600.0, vol=0.01, profit=5.0):
    return types.SimpleNamespace(ticket=ticket, symbol="XAUUSDm", type=typ, volume=vol, price_open=open_,
                                 price_current=open_ + 1, sl=3590.0, tp=0.0, profit=profit, magic=magic)


class TestProtect(unittest.TestCase):
    def test_lenh_giu_them_bo_xem(self):
        a = make_app()
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=[])):
            out = a._cm_protect_command("/giu 881302323")
        self.assertIn("Đã GIỮ lệnh #881302323", out)
        self.assertIn("không thấy lệnh", out)          # không có trên MT5 -> nhắc kiểm tra
        self.assertEqual(a._cm_protected(), {881302323})
        self.assertIn("#881302323", a._cm_protect_command("/giu"))
        self.assertIn("BỎ GIỮ", a._cm_protect_command("/bo_giu 881302323"))
        self.assertEqual(a._cm_protected(), set())
        self.assertIsNone(a._cm_protect_command("/copy"))

    def test_gui_so_lenh_hoac_thang_hoac_gach_cheo_la_giu(self):
        a = make_app()
        a._tg_can_control = mock.Mock(return_value=True)
        a._telegram_api_call = mock.Mock()
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=[])):
            for txt, t in (("881302323", 881302323), ("#881302324", 881302324), ("/881302325", 881302325)):
                a._handle_telegram_command(txt, "111", "T", from_id="111")
                self.assertIn(t, a._cm_protected())
                self.assertIn(f"Đã GIỮ lệnh #{t}", a._telegram_api_call.call_args[0][2]["text"])
        self.assertIsNone(a._cm_protect_command("123"))          # số quá ngắn: không phải số lệnh

    def test_nguoi_khac_go_so_trong_nhom_thi_im_lang(self):
        a = make_app()
        a._tg_can_control = mock.Mock(return_value=False)
        a._telegram_api_call = mock.Mock()
        a._handle_telegram_command("881302323", "-100777", "T", from_id="888", in_group=True)
        a._telegram_api_call.assert_not_called()
        self.assertEqual(a._cm_protected(), set())

    def test_chi_chu_bot_duoc_giu_lenh(self):
        a = make_app()
        a._tg_can_control = mock.Mock(return_value=False)
        a._tg_deny_control_text = mock.Mock(return_value="no")
        a._telegram_api_call = mock.Mock()
        a._handle_telegram_command("/giu 5", "-100777", "T", from_id="888", in_group=True)
        self.assertEqual(a._cm_protected(), set())

    def test_dong_het_bo_qua_lenh_giu(self):
        a = make_app()
        a._positions_get_checked = mock.Mock(side_effect=lambda symbol=None: [pos(1), pos(2), pos(3, magic=0)] if symbol == a._sigcopy_snap.get("symbol") else [])
        a._close_single_pos = mock.Mock(return_value=(True, "ok"))
        a.__dict__["_cm_protect_set"] = {2}
        with mock.patch.multiple(b.mt5, create=True, POSITION_TYPE_BUY=0, orders_get=mock.Mock(return_value=[])):
            out = a._sigcopy_manual_action("cp_close")
        self.assertEqual(sorted(c.args[0].ticket for c in a._close_single_pos.call_args_list), [1, 3])
        self.assertIn("Giữ nguyên (lệnh GIỮ): #2", out)

    def test_huy_lenh_cho_bo_qua_lenh_giu(self):
        a = make_app()
        a._sigcopy_remove_order = mock.Mock(return_value=True)
        a.__dict__["_cm_protect_set"] = {2}
        ords = [types.SimpleNamespace(ticket=1, magic=CP, type=2), types.SimpleNamespace(ticket=2, magic=CP, type=2)]
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=ords)):
            self.assertEqual(a._sigcopy_cancel_all("x"), 1)
        self.assertEqual(a._sigcopy_remove_order.call_args[0][0].ticket, 1)


class TestNotify(unittest.TestCase):
    def test_lenh_bien_mat_thi_bao_dong(self):
        a = make_app()
        known = {}
        with mock.patch.multiple(b.mt5, create=True, POSITION_TYPE_BUY=0), \
                mock.patch.object(b.threading, "Thread") as th:
            a._cm_track_closed("copy", known, [pos(1), pos(2)], True)
            th.assert_not_called()                                   # lần đầu: chỉ ghi nhớ
            a._cm_track_closed("copy", known, [pos(1)], True)
            th.assert_called_once()
            self.assertEqual(th.call_args[1]["args"][1], 2)
            a._cm_track_closed("copy", known, [], False)               # đang tắt: không báo, quên danh sách
            self.assertEqual(th.call_count, 1)
            self.assertEqual(known, {})

    def deal(self, entry, price, profit, reason=0, comment=""):
        return types.SimpleNamespace(entry=entry, price=price, profit=profit, commission=-0.1, swap=0.0,
                                     reason=reason, comment=comment, time=1, time_msc=1)

    def test_bao_dong_lenh_cham_tp(self):
        a = make_app()
        deals = [self.deal(0, 3600.0, 0.0), self.deal(1, 3610.0, 10.0, reason=5)]
        with mock.patch.multiple(b.mt5, create=True, history_deals_get=mock.Mock(return_value=deals)):
            a._cm_notify_closed("copy", 7, ("BUY", 3600.0, 0.01, "XAUUSDm"))
        msg = a._telegram_queue.put.call_args[0][0][0]
        self.assertIn("Đóng lệnh copy BUY #7 (0.01 lot): LÃI +9.80$", msg)
        self.assertIn("- Lý do: chạm TP", msg)

    def test_dong_bang_nut_dong_het_khong_bao_rieng(self):
        a = make_app()
        deals = [self.deal(0, 3600.0, 0.0), self.deal(1, 3605.0, 5.0, reason=3, comment="KR_CPALL")]
        with mock.patch.multiple(b.mt5, create=True, history_deals_get=mock.Mock(return_value=deals)):
            a._cm_notify_closed("copy", 7, ("BUY", 3600.0, 0.01, "XAUUSDm"))
        a._telegram_queue.put.assert_not_called()

    def test_lenh_tay_chi_gui_telegram_khi_bat(self):
        a = make_app()
        a._modify_position_sltp = mock.Mock(return_value=True)
        self.assertTrue(a._cm_modify_notify(pos(1, magic=0), 3600.2, 0.0, "manual", "Dời BE lệnh tay"))
        a._telegram_queue.put.assert_not_called()                   # chưa chụp cờ Telegram bật
        a.__dict__["_cm_tg_on"] = True
        a._cm_modify_notify(pos(1, magic=0), 3600.2, 0.0, "manual", "Dời BE lệnh tay")
        a._telegram_queue.put.assert_not_called()                   # mặc định chỉ báo đóng lệnh (06/12)
        a.__dict__["_mm_notify_mode"] = "all"
        a._cm_modify_notify(pos(1, magic=0), 3600.2, 0.0, "manual", "Dời BE lệnh tay")
        a._telegram_queue.put.assert_called_once()

    def test_muc_bao_lenh_tay_va_tin_1_dong(self):
        """06/12/2026: mặc định chỉ báo đóng lệnh, tin 1 dòng; 'Tắt' không gửi gì; tin copy kèo giữ nguyên."""
        a = make_app()
        a.__dict__["_cm_tg_on"] = True
        deals = [self.deal(0, 3600.0, 0.0), self.deal(1, 3610.0, 10.0, reason=5)]
        with mock.patch.multiple(b.mt5, create=True, history_deals_get=mock.Mock(return_value=deals)):
            a._cm_notify_closed("manual", 7, ("BUY", 3600.0, 0.04, "BTCUSDm"))
        msg = a._telegram_queue.put.call_args[0][0][0]
        self.assertEqual(len(msg.splitlines()), 1)
        self.assertIn("BTCUSDm BUY 0.04 #7: LÃI +9.80$ |", msg)
        self.assertIn("| chạm TP", msg)
        a._telegram_queue.put.reset_mock()
        a.__dict__["_mm_notify_mode"] = "off"
        with mock.patch.multiple(b.mt5, create=True, history_deals_get=mock.Mock(return_value=deals)):
            a._cm_notify_closed("manual", 7, ("BUY", 3600.0, 0.04, "BTCUSDm"))
        a._telegram_queue.put.assert_not_called()
        a.log.assert_called()                                        # vẫn ghi nhật ký app

    def test_telegram_set_bao(self):
        a = make_app()
        a._ui_after = mock.Mock(side_effect=lambda ms, fn, *x: fn(*x))
        a.save_user_settings = mock.Mock()
        a.manual_notify_var = types.SimpleNamespace(v="", set=lambda x: setattr(a.manual_notify_var, "v", x))
        r = a._mm_set_command("set bao tat")
        self.assertIn("báo Telegram lệnh tay (cả 3 mã): Tắt", r)
        self.assertEqual(a.manual_notify_var.v, "Tắt")
        self.assertEqual(a.__dict__["_mm_notify_mode"], "off")
        a._mm_set_command("set bao het")
        self.assertEqual(a.__dict__["_mm_notify_mode"], "all")
        a._mm_set_command("set bao đóng")
        self.assertEqual(a.__dict__["_mm_notify_mode"], "close")
        self.assertIn("manual_notify", b.PARAM_HELP_GUIDE)


class TestTodayStats(unittest.TestCase):
    def test_thong_ke_copy_va_lenh_tay(self):
        a = make_app()
        now = int(datetime.now(tz=b.VN_TZ).timestamp())

        def d(pid, entry, magic, profit):
            return types.SimpleNamespace(position_id=pid, entry=entry, magic=magic, symbol="XAUUSDm", time=now,
                                         profit=profit, swap=0.0, commission=0.0, fee=0.0)
        deals = [d(1, 0, CP, 0), d(1, 1, CP, 5.0), d(2, 0, CP, 0), d(2, 1, CP, -3.0),
                 d(3, 0, 0, 0), d(3, 1, 0, 0.01), d(4, 0, 20260501, 0), d(4, 1, 20260501, 9.0)]
        with mock.patch.multiple(b.mt5, create=True, history_deals_get=mock.Mock(return_value=deals), DEAL_ENTRY_IN=0), \
                mock.patch.object(b, "MT5_AVAILABLE", True):
            st = a._cm_today_stats("XAUUSDm")
        self.assertEqual(st["copy"], (2.0, 1, 1, 0))
        self.assertEqual(st["manual"], (0.01, 0, 0, 1))

    def test_bao_cao_toan_dien_co_lenh_tay_btc(self):
        a = make_app()
        a.profile_ctx = {"XAUUSD": {"auto_loop_running": False}, "BTCUSD": {"auto_loop_running": False}}
        a._get_profile_cfg = mock.Mock(side_effect=lambda pk: {"symbol": "XAUUSDc" if pk == "XAUUSD" else "BTCUSDc"})
        a._manual_mgr_symbol = mock.Mock(return_value="USOILc")
        a._get_today_deals_stats = mock.Mock(return_value=(0.0, 0, None))
        a._get_today_closed_deals = mock.Mock(return_value=[])
        a._cm_today_stats = mock.Mock(side_effect=lambda sym: {
            "XAUUSDc": {"copy": (-10.0, 1, 1, 0), "manual": (5.0, 1, 0, 0)},
            "BTCUSDc": {"copy": (0.0, 0, 0, 0), "manual": (25.5, 2, 1, 0)},
            "USOILc": {"copy": (0.0, 0, 0, 0), "manual": (3.5, 1, 0, 0)},
        }[sym])
        a._cm_protected = mock.Mock(return_value=set())
        acc = types.SimpleNamespace(login=263688992, balance=3000.0, equity=3000.0)
        with mock.patch.multiple(b.mt5, create=True, account_info=mock.Mock(return_value=acc),
                                 positions_get=mock.Mock(return_value=[]),
                                 orders_get=mock.Mock(return_value=[])), \
                mock.patch.object(b, "MT5_AVAILABLE", True):
            rep = a._generate_telegram_stats_report()
        self.assertIn("LỆNH TAY (XAUUSDc):", rep)
        self.assertIn("LỆNH TAY BTC (BTCUSDc):", rep)
        self.assertIn("• Lãi ngày (lệnh đã đóng): +25.50 USD", rep)
        self.assertIn("• 3 lệnh: 2W - 1L - 0 hòa", rep)
        self.assertIn("LỆNH TAY DẦU (USOILc):", rep)
        # Tổng lãi/lỗ hôm nay: -10 + 5 + 25.5 + 3.5 = +24.00 USD
        self.assertIn("Tổng Lãi/Lỗ hôm nay: +24.00 USD", rep)


class TestChartStable(unittest.TestCase):
    def test_truc_gia_khong_nhay_khi_van_vua(self):
        a = make_app()
        a.active_profile_key = "XAUUSD"
        a.chart_view_tf_by_profile = {"XAUUSD": "M1"}
        y1 = a._stable_ylim((3570.0, 3600.0))
        self.assertEqual(a._stable_ylim((3572.0, 3599.0)), y1)       # vẫn vừa khung cũ -> giữ nguyên, không nhảy
        y2 = a._stable_ylim((3570.0, 3610.0))                         # giá vượt đỉnh -> đổi khung
        self.assertGreaterEqual(y2[1], 3610.0)
        y3 = a._stable_ylim((3590.0, 3600.0))                         # vùng cần thấy nhỏ hẳn -> thu lại cho nến cao
        self.assertLess(y3[1] - y3[0], 20.0)
        a.chart_view_tf_by_profile["XAUUSD"] = "H1"                   # đổi khung giờ -> tính lại
        self.assertNotEqual(a._stable_ylim((3591.0, 3599.0)), y3)


if __name__ == "__main__":
    unittest.main()
