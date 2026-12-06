"""Tự ẩn khung tín hiệu + bảng dưới khi không rê chuột (06/12/2026, chỉ giao diện)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tkinter as tk
from tkinter import ttk

import mt5_scalping_bot as bot


class TestAutoHidePanels(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("không có Tk")
        self.root.geometry("800x600+0+0")
        app = object.__new__(bot.KronosDesktopApp)
        app.root = self.root
        right = tk.Frame(self.root)
        right.pack(fill=tk.BOTH, expand=True)
        app.live_sig_box = tk.Frame(right, height=80, bg="red")
        app.live_sig_box.pack(fill=tk.X)
        app.right_paned = tk.PanedWindow(right, orient=tk.VERTICAL)
        app.right_paned.pack(fill=tk.BOTH, expand=True)
        app.chart_holder = tk.Frame(app.right_paned, height=300)
        app.bottom_notebook = ttk.Notebook(app.right_paned)
        app.bottom_notebook.add(tk.Frame(app.bottom_notebook, height=150), text="A")
        app.right_paned.add(app.chart_holder, minsize=180, stretch="always")
        app.right_paned.add(app.bottom_notebook, minsize=120, stretch="always")
        app._saved_bottom_panel_h = 200
        app.BOTTOM_PANEL_DEFAULT_H = 200
        app.auto_hide_panels_var = tk.BooleanVar(value=True)
        self.app = app
        self.right = right
        self.root.update()
        self.clock = [1000.0]
        p = mock.patch.object(bot.time, "time", side_effect=lambda: self.clock[0])
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
            self.root.destroy()
        except Exception:
            pass

    def _tick_at(self, px, py):
        with mock.patch.object(self.root, "winfo_pointerxy", return_value=(px, py)):
            self.app._auto_hide_tick()
        self.root.update()

    def _mid(self):
        return self.right.winfo_rootx() + 400, self.right.winfo_rooty() + 250

    def test_an_sau_tre_roi_hien_khi_cham_mep(self):
        app = self.app
        x, y = self._mid()
        self._tick_at(x, y)               # chuột ở giữa biểu đồ: chưa ẩn ngay (đếm từ lần đầu)
        self.clock[0] += 1.5
        self._tick_at(x, y)
        self.assertFalse(app.live_sig_box.winfo_manager())
        self.assertFalse(app.bottom_notebook.winfo_manager())
        # Chạm mép trên -> hiện khung tín hiệu, bảng dưới vẫn ẩn
        self._tick_at(x, self.right.winfo_rooty() + 2)
        self.assertTrue(app.live_sig_box.winfo_manager())
        self.assertFalse(app.bottom_notebook.winfo_manager())
        # Chạm mép dưới -> hiện bảng dưới
        self._tick_at(x, self.right.winfo_rooty() + self.right.winfo_height() - 2)
        self.assertTrue(app.bottom_notebook.winfo_manager())

    def test_chuot_trong_khung_thi_khong_an(self):
        app = self.app
        sb = app.live_sig_box
        px, py = sb.winfo_rootx() + 20, sb.winfo_rooty() + 20
        for _ in range(5):
            self.clock[0] += 1.0
            self._tick_at(px, py)
        self.assertTrue(sb.winfo_manager())

    def test_tat_o_thi_hien_lai_du(self):
        app = self.app
        x, y = self._mid()
        self._tick_at(x, y)
        self.clock[0] += 2
        self._tick_at(x, y)
        self.assertFalse(app.bottom_notebook.winfo_manager())
        app.auto_hide_panels_var.set(False)
        self._tick_at(x, y)
        self.assertTrue(app.live_sig_box.winfo_manager())
        self.assertTrue(app.bottom_notebook.winfo_manager())
        self.assertIsNone(app.__dict__.get("_ah_job"))  # tắt thì không lặp nữa

    def test_man_hinh_backtest_khong_dung_khung_tin_hieu(self):
        app = self.app
        app.live_sig_box.pack_forget()
        app.bt_ws_frame = tk.Frame(app.chart_holder)
        app.bt_ws_frame.pack()
        self.root.update()
        self._tick_at(self.right.winfo_rootx() + 50, self.right.winfo_rooty() + 2)
        self.assertFalse(app.live_sig_box.winfo_manager())


if __name__ == "__main__":
    unittest.main()
