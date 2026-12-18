"""Luật kiểm tra thông số nhập (chỉ giao diện): ô sai tô đỏ, ô cần lưu ý tô cam, chặn nút Lưu.
18/12/2026: bỏ bot tự động -> chỉ còn ô Mục 1 (số nến biểu đồ, mã) và Mục 5 Telegram.
Mock, không MT5; phần giao diện dùng Tk thật (ẩn cửa sổ)."""
import os
import sys
import tkinter as tk
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b
from trading_modules.param_rules import NUMERIC_RULES, PARAM_NAMES, PARENT_OF, validate_param_values


def errs(cfg):
    return [it for it in validate_param_values(cfg) if it["level"] == "error"]


def warns(cfg):
    return [it for it in validate_param_values(cfg) if it["level"] == "warn"]


class TestRules(unittest.TestCase):
    def test_rule_keys_exist(self):
        for pk in ("XAUUSD", "BTCUSD"):
            d = b.DEFAULT_PROFILE_SETTINGS[pk]
            for k in list(NUMERIC_RULES) + list(PARENT_OF.values()):
                self.assertIn(k, d, (pk, k))
        self.assertTrue(set(NUMERIC_RULES) <= set(PARAM_NAMES))

    def test_defaults_ok(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertEqual(validate_param_values(dict(b.DEFAULT_PROFILE_SETTINGS[pk])), [], pk)

    def test_chart_view_bars(self):
        self.assertEqual(errs({"chart_view_bars": "110"}), [])
        for bad, frag in (("", "chưa nhập"), ("abc", "phải là số"), ("1.5", "số nguyên"), ("10", "từ 20 đến 400"),
                          ("500", "từ 20 đến 400")):
            e = errs({"chart_view_bars": bad})
            self.assertEqual(len(e), 1, bad)
            self.assertIn(frag, e[0]["msg"], bad)

    def test_symbol_empty_is_error(self):
        self.assertEqual(len(errs({"symbol": " "})), 1)
        self.assertEqual(errs({"symbol": "XAUUSDm"}), [])

    def test_telegram_warns(self):
        base = {"telegram_enabled": True, "telegram_bot_token": "x", "telegram_chat_id": "", "telegram_admin_ids": "111"}
        self.assertEqual(warns(base), [])
        self.assertIn("ID nhóm chat hoặc ID người điều khiển", warns(dict(base, telegram_admin_ids=""))[0]["msg"])
        self.assertIn("Bot Token", warns(dict(base, telegram_bot_token=""))[0]["msg"])
        self.assertEqual(warns(dict(base, telegram_enabled=False, telegram_bot_token="")), [])


class TestUi(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"Không có Tk: {e}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def make_app(self, values):
        app = object.__new__(b.KronosDesktopApp)
        vars_ = {k: (tk.BooleanVar(master=self.root, value=v) if isinstance(v, bool) else tk.StringVar(master=self.root, value=v))
                 for k, v in values.items()}
        rows = {}
        for var in vars_.values():
            if isinstance(var, tk.StringVar):
                fr = tk.Frame(self.root)
                rows[str(var)] = (fr, tk.Entry(fr, textvariable=var, bg=b.KronosDesktopApp.PARAM_OK_BG))
        holder = tk.Frame(self.root)
        app.__dict__.update(root=self.root, _param_rows=rows, _get_settings_vars_map=lambda: vars_,
                            param_issue_lbl=tk.Label(holder), save_status_lbl=tk.Label(holder),
                            active_profile_key="XAUUSD", log=mock.Mock(), show_toast=mock.Mock())
        return app, vars_, (lambda k: rows[str(vars_[k])][1])

    def test_paint_and_banner(self):
        app, v, ent = self.make_app({"chart_view_bars": "5", "telegram_enabled": True, "telegram_bot_token": "",
                                     "telegram_chat_id": "1", "telegram_admin_ids": ""})
        self.assertEqual(len(app._validate_menu_settings()), 1)
        self.assertEqual(ent("chart_view_bars").cget("bg"), app.PARAM_ERR_BG)
        self.assertEqual(ent("telegram_bot_token").cget("bg"), app.PARAM_WARN_BG)
        self.assertEqual(app.param_issue_lbl.winfo_manager(), "pack")
        self.assertIn("⛔", app.param_issue_lbl.cget("text"))
        v["chart_view_bars"].set("110")
        v["telegram_bot_token"].set("tok")
        self.assertEqual(app._validate_menu_settings(), [])
        self.assertEqual(ent("chart_view_bars").cget("bg"), app.PARAM_OK_BG)
        self.assertEqual(ent("telegram_bot_token").cget("bg"), app.PARAM_OK_BG)
        self.assertEqual(app.param_issue_lbl.winfo_manager(), "")

    def test_traces_revalidate_on_typing(self):
        app, v, ent = self.make_app({"chart_view_bars": "110"})
        app._install_param_validation()
        self.root.update()
        self.assertEqual(ent("chart_view_bars").cget("bg"), app.PARAM_OK_BG)
        v["chart_view_bars"].set("9999")
        self.root.update()
        self.assertEqual(ent("chart_view_bars").cget("bg"), app.PARAM_ERR_BG)

    def test_manual_save_blocked_when_error(self):
        app, v, _ent = self.make_app({"chart_view_bars": "abc"})
        app.save_user_settings = mock.Mock(return_value=True)
        app.apply_live_settings_and_rescan = mock.Mock()
        with mock.patch.object(b.messagebox, "showwarning") as sw:
            app.manual_save_user_settings()
        sw.assert_called_once()
        self.assertIn("nhập lại", sw.call_args[0][1])
        app.save_user_settings.assert_not_called()
        app.apply_live_settings_and_rescan.assert_not_called()
        self.assertIn("Chưa lưu", app.save_status_lbl.cget("text"))
        v["chart_view_bars"].set("110")
        with mock.patch.object(b.messagebox, "showwarning") as sw:
            app.manual_save_user_settings()
        sw.assert_not_called()
        app.save_user_settings.assert_called_once()
        app.apply_live_settings_and_rescan.assert_called_once()

    def test_inline_hint_under_wrong_field(self):
        """Ô sai: hiện dòng báo NGAY DƯỚI ô (giá trị đang nhập + mức hợp lệ); sửa đúng thì ẩn."""
        parent = tk.Frame(self.root)
        parent.pack()
        v = tk.StringVar(master=self.root, value="10")
        row = tk.Frame(parent)
        row.pack(fill=tk.X, padx=(18, 0))
        ent = tk.Entry(row, textvariable=v)
        ent.pack(side=tk.RIGHT)
        below = tk.Frame(parent)
        below.pack(fill=tk.X)
        app = object.__new__(b.KronosDesktopApp)
        app.__dict__.update(root=self.root, _param_rows={str(v): (row, ent)},
                            _get_settings_vars_map=lambda: {"chart_view_bars": v},
                            param_issue_lbl=tk.Label(tk.Frame(self.root)))
        self.assertEqual(len(app._validate_menu_settings()), 1)
        hint = app._param_hint_lbls[str(ent)]
        self.assertEqual(hint.winfo_manager(), "pack")
        self.assertIn("đang nhập 10", hint.cget("text"))
        self.assertIn("20 đến 400", hint.cget("text"))
        slaves = parent.pack_slaves()
        self.assertEqual(slaves.index(hint), slaves.index(row) + 1)  # ngay dưới dòng của ô sai
        v.set("110")
        self.assertEqual(app._validate_menu_settings(), [])
        self.assertEqual(hint.winfo_manager(), "")
        v.set("15")
        app._validate_menu_settings()
        self.assertEqual(app._param_hint_lbls[str(ent)], hint)  # dùng lại nhãn, không tạo thêm
        self.assertIn("đang nhập 15", hint.cget("text"))


if __name__ == "__main__":
    unittest.main()
