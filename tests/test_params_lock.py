"""Ổ khóa thông số + nút 'Lưu cấu hình mặc định' (chỉ giao diện / mặc định khôi phục)."""
import json
import os
import sys
import tempfile
import tkinter as tk
import unittest
from tkinter import ttk
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b  # noqa: E402


class TestParamsLock(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"Không có Tk: {e}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(b, "SETTINGS_DIR", self.tmp.name)
        p.start()
        self.addCleanup(p.stop)

        app = object.__new__(b.KronosDesktopApp)
        self.vars = {
            "chart_view_bars": tk.StringVar(master=self.root, value="110"),
            "realtime_chart": tk.BooleanVar(master=self.root, value=True),
            "mt5_path": tk.StringVar(master=self.root, value="C:/mt5/terminal64.exe"),
        }
        rows = {}
        for k, v in self.vars.items():
            fr = tk.Frame(self.root)
            if isinstance(v, tk.BooleanVar):
                w = tk.Checkbutton(fr, variable=v)
            else:
                w = tk.Entry(fr, textvariable=v)
            tk.Label(fr, text=k).pack()
            rows[str(v)] = (fr, w)
        app.__dict__.update(
            root=self.root, _param_rows=rows, _param_syncs=[], _params_locked=True,
            _get_settings_vars_map=lambda: self.vars, active_profile_key="XAUUSD",
            log=mock.Mock(), show_toast=mock.Mock(), params_lock_btn=tk.Canvas(self.root),
            _validate_menu_settings=lambda: [], hf_token_var=tk.StringVar(master=self.root, value=""),
        )
        self.app = app
        self.rows = rows

    def test_lock_and_unlock(self):
        a = self.app
        a._apply_params_lock()
        for _row, w in self.rows.values():
            self.assertEqual(str(w.cget("state")), "disabled")
        self.assertTrue(a.params_lock_btn.find_withtag("locked"))
        self.assertFalse(a.params_lock_btn.find_withtag("unlocked"))
        # đặt giá trị bằng code khi đang khóa vẫn được
        self.vars["chart_view_bars"].set("90")
        self.assertEqual(self.vars["chart_view_bars"].get(), "90")
        a.toggle_params_lock()
        self.assertFalse(a._params_locked)
        for k in ("chart_view_bars", "realtime_chart", "mt5_path"):
            self.assertEqual(str(self.rows[str(self.vars[k])][1].cget("state")), "normal", k)
        self.assertTrue(a.params_lock_btn.find_withtag("unlocked"))
        self.assertFalse(a.params_lock_btn.find_withtag("locked"))
        a.toggle_params_lock()
        self.assertTrue(a._params_locked)

    def test_reset_blocked_when_locked(self):
        a = self.app
        a.save_user_settings = mock.Mock()
        a.apply_live_settings_and_rescan = mock.Mock()
        self.vars["chart_view_bars"].set("99")
        a.reset_section_settings(1)
        self.assertEqual(self.vars["chart_view_bars"].get(), "99")
        a.save_user_settings.assert_not_called()

    def test_save_defaults_and_reset_uses_them(self):
        a = self.app
        a.save_user_settings = mock.Mock()
        a.apply_live_settings_and_rescan = mock.Mock()
        a.profile_settings = {"XAUUSD": {}}
        a._params_locked = True
        a.save_current_as_defaults()  # đang khóa -> không ghi file
        path = os.path.join(self.tmp.name, b.KronosDesktopApp.USER_DEFAULTS_FILE_NAME)
        self.assertFalse(os.path.exists(path))
        a._params_locked = False
        self.vars["chart_view_bars"].set("80")
        with mock.patch.object(b.messagebox, "askyesno", return_value=True):
            a.save_current_as_defaults()
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["XAUUSD"]["chart_view_bars"], "80")
        self.assertNotIn("mt5_path", data["XAUUSD"])  # khóa riêng máy không lưu
        d = a._get_effective_defaults("XAUUSD")
        self.assertEqual(d["chart_view_bars"], "80")
        self.assertEqual(d["mt5_path"], b.DEFAULT_PROFILE_SETTINGS["XAUUSD"]["mt5_path"])
        # khôi phục Mục 1 -> về mặc định riêng (chart_view_bars nằm ở Mục 1)
        self.vars["chart_view_bars"].set("99")
        a.reset_section_settings(1)
        self.assertEqual(self.vars["chart_view_bars"].get(), "80")

    def test_defaults_file_corrupt_falls_back(self):
        with open(os.path.join(self.tmp.name, b.KronosDesktopApp.USER_DEFAULTS_FILE_NAME), "w") as f:
            f.write("{hong")
        self.assertEqual(self.app._get_effective_defaults("XAUUSD"), dict(b.DEFAULT_PROFILE_SETTINGS["XAUUSD"]))

    def test_save_defaults_refused_when_declined(self):
        a = self.app
        a._params_locked = False
        with mock.patch.object(b.messagebox, "askyesno", return_value=False):
            a.save_current_as_defaults()
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, b.KronosDesktopApp.USER_DEFAULTS_FILE_NAME)))


if __name__ == "__main__":
    unittest.main()
