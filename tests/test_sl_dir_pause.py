"""sl_dir_pause_mins: 2 lệnh bot cùng chiều chạm SL liên tiếp -> nghỉ chiều đó (mock, không MT5 thật)."""
import os
import sys
import time
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b

PK = "XAUUSD"


def deal(ticket, typ, ago_s, sl=True, cat=None):
    cat = cat or ("LOSS" if sl else "WIN")
    return {"ticket": ticket, "type": typ, "close_ts": int(time.time()) - ago_s, "is_sl_loss": sl, "category": cat}


def make_app(deals, mins="60"):
    app = object.__new__(b.KronosDesktopApp)
    ctx = {"cooldown_until": None, "basket_cooldown_until": None, "fast_sl_cooldown_until": None,
           "pending_pullback_order": {"action": "BUY"}}
    logs = []
    app.__dict__.update(active_profile_key="BTCUSD", profile_ctx={PK: ctx},
                        _get_profile_cfg=lambda pk: {"analysis_tf": "M5"},
                        _get_today_closed_deals=lambda symbol=None, profile_key=None: list(deals),
                        _server_offset_sec=lambda symbol: 0, log=logs.append,
                        show_toast=lambda *a, **k: None, enqueue_ai_scan=lambda **k: None)
    cfg = {"sl_dir_pause_mins": mins}
    return app, ctx, cfg, logs


class TestSlDirPause(unittest.TestCase):
    def step(self, app, ctx, cfg):
        app._sl_dir_pause_step(PK, cfg, ctx, "XAUUSDm", False)

    def test_two_buy_sl_pause_buy_only(self):
        app, ctx, cfg, logs = make_app([deal(1, "BUY", 900), deal(2, "BUY", 300)])
        self.step(app, ctx, cfg)
        self.assertEqual(ctx["sl_dir_pause_dir"], "BUY")
        self.assertTrue(app._is_cooldown_active(PK, action="BUY"))
        self.assertFalse(app._is_cooldown_active(PK, action="SELL"))
        self.assertTrue(app._is_cooldown_active(PK))
        self.assertIn("chiều BUY", app._get_cooldown_remaining_str(PK))
        self.assertIsNone(ctx["pending_pullback_order"])  # vùng canh BUY đang chờ bị bỏ
        rem = (ctx["sl_dir_pause_until"] - datetime.now()).total_seconds()
        self.assertTrue(55 * 60 - 5 <= rem <= 55 * 60 + 5)  # tính từ lúc lệnh SL thứ 2 đóng (5 phút trước)

    def test_stacked_same_minute_counts_once(self):
        app, ctx, cfg, _ = make_app([deal(1, "BUY", 300), deal(2, "BUY", 290)])
        self.step(app, ctx, cfg)
        self.assertIsNone(ctx.get("sl_dir_pause_until"))
        app2, ctx2, cfg2, _ = make_app([deal(1, "BUY", 900), deal(2, "BUY", 895), deal(3, "BUY", 300)])
        self.step(app2, ctx2, cfg2)
        self.assertEqual(ctx2["sl_dir_pause_dir"], "BUY")

    def test_opposite_or_win_breaks_chain(self):
        for mid in (deal(9, "SELL", 600, sl=False), deal(9, "SELL", 600), deal(9, "BUY", 600, sl=False)):
            app, ctx, cfg, _ = make_app([deal(1, "BUY", 900), mid, deal(2, "BUY", 300)])
            self.step(app, ctx, cfg)
            self.assertIsNone(ctx.get("sl_dir_pause_until"), mid)

    def test_only_real_sl_counts(self):
        # bot tự cắt lỗ (không có [sl) hoặc SL sát BE (category BE+) không tính
        app, ctx, cfg, _ = make_app([deal(1, "SELL", 900, sl=False, cat="LOSS"), deal(2, "SELL", 300)])
        self.step(app, ctx, cfg)
        self.assertIsNone(ctx.get("sl_dir_pause_until"))
        app, ctx, cfg, _ = make_app([deal(1, "SELL", 900, sl=True, cat="BE+"), deal(2, "SELL", 300)])
        self.step(app, ctx, cfg)
        self.assertIsNone(ctx.get("sl_dir_pause_until"))

    def test_old_trigger_and_once_only(self):
        app, ctx, cfg, logs = make_app([deal(1, "SELL", 5000), deal(2, "SELL", 4000)])
        self.step(app, ctx, cfg)  # quá 60 phút -> không nghỉ
        self.assertIsNone(ctx.get("sl_dir_pause_until"))
        app, ctx, cfg, logs = make_app([deal(1, "SELL", 900), deal(2, "SELL", 300)])
        self.step(app, ctx, cfg)
        n = len(logs)
        self.step(app, ctx, cfg)
        self.assertEqual(len(logs), n)  # không báo lại cùng 1 lần kích hoạt

    def test_third_sl_needs_two_new(self):
        app, ctx, cfg, _ = make_app([deal(1, "BUY", 5000), deal(2, "BUY", 4900), deal(3, "BUY", 300)])
        self.step(app, ctx, cfg)  # lần kích hoạt ở lệnh 2 đã quá hạn; lệnh 3 mới là 1 lần -> chưa nghỉ
        self.assertIsNone(ctx.get("sl_dir_pause_until"))

    def test_zero_off_and_expiry(self):
        app, ctx, cfg, _ = make_app([deal(1, "BUY", 900), deal(2, "BUY", 300)], mins="0")
        self.step(app, ctx, cfg)
        self.assertIsNone(ctx.get("sl_dir_pause_until"))
        app, ctx, cfg, logs = make_app([])
        ctx.update(sl_dir_pause_until=datetime.now() - timedelta(seconds=1), sl_dir_pause_dir="BUY")
        self.step(app, ctx, cfg)
        self.assertIsNone(ctx["sl_dir_pause_until"])
        self.assertFalse(app._is_cooldown_active(PK, action="BUY"))

    def test_defaults_and_registration(self):
        for pk in ("XAUUSD", "BTCUSD"):
            self.assertEqual(b.DEFAULT_PROFILE_SETTINGS[pk]["sl_dir_pause_mins"], "60")
        self.assertIn("sl_dir_pause_mins", b.PARAM_HELP_GUIDE)
        self.assertIn("sl_dir_pause_mins", b.KronosDesktopApp.SETTINGS_SECTION_MAP[3][1])


if __name__ == "__main__":
    unittest.main()
