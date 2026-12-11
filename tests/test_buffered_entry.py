"""Ô cài đặt chỉ áp dụng khi rời ô / Enter (người dùng yêu cầu 10/12/2026): đang gõ dở thì biến thật giữ giá trị cũ."""
import os
import sys
import types
import unittest
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b


class TestBufferedEntry(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("không có Tk")
        self.root.withdraw()
        self.app = object.__new__(b.KronosDesktopApp)
        self.app.__dict__["root"] = self.root

    def tearDown(self):
        self.root.destroy()

    def test_typing_does_not_touch_var_until_commit(self):
        var = tk.StringVar(value="5")
        writes = []
        var.trace_add("write", lambda *a: writes.append(var.get()))
        ent = tk.Entry(self.root)
        commit = self.app._bind_buffered_entry(ent, var)
        self.assertEqual(ent.get(), "5")
        ent.delete(0, tk.END)          # xóa ô
        ent.insert(0, "1")             # gõ dở '1' (định gõ 15)
        self.assertEqual(var.get(), "5")
        self.assertEqual(writes, [])
        ent.insert(tk.END, "5")
        commit()                       # rời ô / Enter
        self.assertEqual(var.get(), "15")
        self.assertEqual(writes, ["15"])
        commit()                       # không đổi -> không ghi lại
        self.assertEqual(writes, ["15"])

    def test_code_change_shows_in_entry(self):
        var = tk.StringVar(value="0.2")
        ent = tk.Entry(self.root)
        self.app._bind_buffered_entry(ent, var)
        var.set("0.5")                 # nạp cấu hình / khôi phục mặc định / Telegram
        self.assertEqual(ent.get(), "0.5")

    def test_click_outside_commits(self):
        var = tk.StringVar(value="60")
        ent = tk.Entry(self.root)
        self.app._bind_buffered_entry(ent, var)
        ent.delete(0, tk.END)
        ent.insert(0, "30")
        other = tk.Frame(self.root)
        self.root.focus_get = lambda: ent
        self.app._on_global_click_commit_entry(types.SimpleNamespace(widget=other))
        self.assertEqual(var.get(), "30")


if __name__ == "__main__":
    unittest.main()


class TestPipEntry(unittest.TestCase):
    """11/12/2026: ô Mục 6/7/8 hiện và nhận số PIP, biến thật (bot đọc, lưu file) vẫn là GIÁ."""
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("không có Tk")
        self.root.withdraw()
        self.app = object.__new__(b.KronosDesktopApp)
        self.app.__dict__["root"] = self.root
        self.pip = tk.StringVar(master=self.root, value="0.1")
        self.app.__dict__["manual_mgr_vars"] = {"XAUUSD": {"pip": self.pip}}

    def tearDown(self):
        self.root.destroy()

    def test_hien_pip_luu_gia(self):
        var = tk.StringVar(master=self.root, value="3")
        ent = tk.Entry(self.root)
        commit = self.app._bind_buffered_entry(ent, var, scale=lambda: self.app._pip_size("XAUUSD"))
        self.assertEqual(ent.get(), "30")              # 3 giá vàng = 30 pip
        ent.delete(0, tk.END)
        ent.insert(0, "25")
        commit()
        self.assertEqual(var.get(), "2.5")             # bot đọc 2.5 giá
        var.set("0.2")                                 # nạp cấu hình / Telegram
        self.assertEqual(ent.get(), "2")
        self.pip.set("0.01")                           # đổi cỡ pip -> hiện lại, giá không đổi
        self.app._pip_refresh_all()
        self.assertEqual(ent.get(), "20")
        self.assertEqual(var.get(), "0.2")
        ent.delete(0, tk.END)
        ent.insert(0, "abc")                           # chữ sai: ghi nguyên để ô báo lỗi như cũ
        commit()
        self.assertEqual(var.get(), "abc")

    def test_pip_sai_dung_gia_tri_cu(self):
        self.assertEqual(self.app._pip_size("XAUUSD"), 0.1)
        self.pip.set("0")
        self.assertEqual(self.app._pip_size("XAUUSD"), 0.1)
        self.assertEqual(self.app._pip_txt("XAUUSD", 3.0), "30 pip (3 giá)")
        self.assertEqual(b.KronosDesktopApp._num_txt(0.2 / 0.1), "2")
        self.assertEqual(b.KronosDesktopApp.MANUAL_MGR_DEFAULTS["USOIL"]["pip"], "0.01")

    def test_goi_y_bang_gia(self):
        var = tk.StringVar(master=self.root, value="0.3")
        row = tk.Frame(self.root)
        lbl = self.app._pip_hint(row, var)
        self.assertEqual(lbl.cget("text"), "=0.3 giá")
        var.set("x")
        self.assertEqual(lbl.cget("text"), "")
