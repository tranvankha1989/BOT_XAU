"""Ô tick hiện / ẩn khung tín hiệu + bảng dưới (06/12/2026, chỉ giao diện)."""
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
        app.show_panels_var = tk.BooleanVar(value=True)
        self.app = app
        self.right = right
        self.root.update()

    def tearDown(self):
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
            self.root.destroy()
        except Exception:
            pass

    def test_bo_tick_thi_an_tick_thi_hien(self):
        app = self.app
        app.show_panels_var.set(False)
        app._apply_panels_visibility()
        self.root.update()
        self.assertFalse(app.live_sig_box.winfo_manager())
        self.assertFalse(app.bottom_notebook.winfo_manager())
        app.show_panels_var.set(True)
        app._apply_panels_visibility()
        self.root.update()
        self.assertTrue(app.live_sig_box.winfo_manager())
        self.assertTrue(app.bottom_notebook.winfo_manager())

    def test_man_hinh_backtest_khong_dung_khung_tin_hieu(self):
        app = self.app
        app.live_sig_box.pack_forget()
        app.bt_ws_frame = tk.Frame(app.chart_holder)
        app.bt_ws_frame.pack()
        self.root.update()
        app._apply_panels_visibility()
        self.assertFalse(app.live_sig_box.winfo_manager())

    def test_roi_backtest_khi_bo_tick_khong_hien_lai(self):
        app = self.app
        app.show_panels_var.set(False)
        app._apply_panels_visibility()
        app.live_chart_frame = tk.Frame(app.chart_holder)
        app.bt_ws_frame = None
        app._bt_set_workspace_visible(False)
        self.assertFalse(app.live_sig_box.winfo_manager())


if __name__ == "__main__":
    unittest.main()
