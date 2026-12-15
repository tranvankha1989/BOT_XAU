"""Tab COPY KÈO (01/12/2026): đọc tin bắn kèo Telegram và vào lệnh. Toàn bộ mock, không MT5/mạng thật."""
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b
from trading_modules.signal_parser import parse_signal, pick_tp, zone_deviation

SAMPLE = ("Tiếp tục canh sell nha ae\nSell scalp\n#Vàng #Gold #Xauusd\n✅ Entry 3621 3623\n💥 SL 3633\n"
          "🎯 TP 3610- 3666 - 3566\nAE tham khảo plan nha. Chủ động quản lý vốn nhé")
GID = "-1001234567890"


class TestParser(unittest.TestCase):
    def test_tin_mau(self):
        sig, why = parse_signal(SAMPLE)
        self.assertEqual(why, "")
        self.assertEqual((sig["side"], sig["entry_lo"], sig["entry_hi"], sig["sl"]), ("SELL", 3621.0, 3623.0, 3633.0))
        self.assertEqual(sig["tps"], [3610.0, 3566.0])
        self.assertEqual(sig["bad_tps"], [3666.0])

    def test_cac_kieu_viet(self):
        sig, _ = parse_signal("BUY GOLD 2650/52\nSL 2645\nTP1: 2655\nTP2: 2660")
        self.assertEqual((sig["side"], sig["entry_lo"], sig["entry_hi"], sig["sl"], sig["tps"]),
                         ("BUY", 2650.0, 2652.0, 2645.0, [2655.0, 2660.0]))
        sig, _ = parse_signal("Sell 3621 SL 3633 TP 3600")
        self.assertEqual((sig["entry_lo"], sig["sl"], sig["tps"]), (3621.0, 3633.0, [3600.0]))
        sig, _ = parse_signal("buy 3,620.5\nsl: 3615,5")
        self.assertEqual((sig["entry_lo"], sig["sl"], sig["tps"]), (3620.5, 3615.5, []))

    def test_tin_co_ca_buy_va_sell_theo_sl(self):
        """07/12/2026: câu nói thường có chữ 'sell' + kèo BUY -> chiều lệnh theo SL (SL dưới Entry = BUY)."""
        tin = ("Vàng điều chỉnh luôn k đón sell mới buồn chứ.\nBUY #Vàng #Gold #Xauusd\n🔛  Entry 3725 3727\n"
               "😓  SL 3715\n 🔼 TP 3738 - 3755 - Open\nAE tham khảo plan nha. Chủ động quản lý vốn nhé")
        sig, why = parse_signal(tin)
        self.assertEqual(why, "")
        self.assertEqual((sig["side"], sig["entry_lo"], sig["entry_hi"], sig["sl"], sig["tps"], sig["lot"]),
                         ("BUY", 3725.0, 3727.0, 3715.0, [3738.0, 3755.0], None))
        sig, _ = parse_signal("buy hay sell đây ae\nEntry 3621\nSL 3633\nTP 3600")
        self.assertEqual(sig["side"], "SELL")
        self.assertIn("nằm trong vùng vào", parse_signal("buy sell\nEntry 3620 3630\nSL 3625")[1])

    def test_doc_lot_trong_tin(self):
        for tin, lot in (("BUY 3725 lot0.1\nSL 3715", 0.1), ("BUY 3725 lot 0.1\nSL 3715", 0.1),
                         ("Sell 3621 SL 3633 lot: 0,05", 0.05), ("SELL 0.2 lot\nEntry 3621\nSL 3633", 0.2),
                         ("BUY 3725\nSL 3715", None)):
            self.assertEqual(parse_signal(tin)[0]["lot"], lot, tin)

    def test_doc_so_lenh_trong_tin(self):
        for tin, n in (("BUY 3725\nSL 3715\n3 lệnh", 3), ("BUY 3725\nSL 3715 vào 3lenh", 3), ("BUY 3725\nSL 3715\nx4 lệnh", 4),
                       ("BUY 3725\nSL 3715\nlệnh 1 TP1, lệnh 2 TP2", None), ("BUY 3725 lệnh\nSL 3715", None),
                       ("BUY 3725\nSL 3715", None)):
            self.assertEqual(parse_signal(tin)[0]["count"], n, tin)

    def test_khong_vao(self):
        self.assertEqual(parse_signal("chào ae, hôm nay sell nhé")[1], "not_signal")
        self.assertEqual(parse_signal("TP1 đã chạm, ae dời SL về entry")[1], "not_signal")
        self.assertIn("BUY và SELL", parse_signal("buy 3620 sell 3640 SL 3600")[1])
        self.assertIn("SL", parse_signal("Sell 3621-3623\nSL 3615")[1])
        self.assertIn("Entry", parse_signal("Buy now\nSL 3600")[1])
        self.assertIn("SL", parse_signal("Buy 3620\nTP 3630")[1])

    def test_tin_doi_be(self):
        from trading_modules.signal_parser import is_be_message
        for t in ("SL BE", "sl be nhé ae", "Dời SL về entry", "Kéo SL về BE", "BE", "Hòa vốn nhé", "Gold buy dời SL về BE nhé"):
            self.assertTrue(is_be_message(t), t)
        for t in (SAMPLE, "Buy 3620 SL 3610 TP 3630", "ae tham khảo", "TP1 đã chạm", "beauty"):
            self.assertFalse(is_be_message(t), t)

    def test_pick_tp_va_lech(self):
        self.assertEqual([pick_tp([1, 2], i, "each") for i in range(3)], [1, 2, 2])
        self.assertEqual(pick_tp([1, 2], 1, "tp1"), 1)
        self.assertEqual(pick_tp([1, 2], 0, "none"), 0)
        self.assertEqual(pick_tp([], 0, "each"), 0)
        self.assertEqual(zone_deviation(3622, 3621, 3623), 0)
        self.assertAlmostEqual(zone_deviation(3618.5, 3621, 3623), 2.5)


def make_app(snap=None):
    app = object.__new__(b.KronosDesktopApp)
    app.__dict__.update(
        _mt5_lock=mock.MagicMock(), _telegram_queue=mock.Mock(), log=mock.Mock(), _write_file_log=mock.Mock(),
        _tg_diag=mock.Mock(), _get_symbol_tolerances=mock.Mock(return_value={"min_stop_dist": 0.1, "eps_equal": 0.05}),
        _positions_get_checked=mock.Mock(return_value=[]),
    )
    s = {"enabled": True, "group_id": GID, "senders": ["777"], "n": 2, "lot": 0.01, "tp_mode": "each",
         "max_dev": 2.0, "be_mode": "tp1", "be_plus": 0.2, "symbol": "XAUUSDm", "errs": "",
         "entry_mode": "market", "entry_step": 0.0, "pending_hours": 2.0}
    s.update(snap or {})
    app._sigcopy_snap = s
    return app


def fake_mt5(bid, ask):
    tick = types.SimpleNamespace(bid=bid, ask=ask)
    info = types.SimpleNamespace(digits=3, volume_step=0.01, volume_min=0.01, volume_max=100.0, point=0.001)
    return mock.patch.multiple(b.mt5, create=True, symbol_select=mock.Mock(return_value=True), orders_get=mock.Mock(return_value=[]),
                               POSITION_TYPE_BUY=0,
                               symbol_info_tick=mock.Mock(return_value=tick), symbol_info=mock.Mock(return_value=info),
                               TRADE_ACTION_DEAL=1, ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1, ORDER_TIME_GTC=0,
                               ORDER_FILLING_IOC=1, TRADE_ACTION_PENDING=5, ORDER_TYPE_BUY_LIMIT=2,
                               ORDER_TYPE_SELL_LIMIT=3, ORDER_FILLING_RETURN=2, ORDER_FILLING_FOK=0)


class TestHandle(unittest.TestCase):
    def run_handle(self, text, bid, ask, snap=None, age=5.0):
        app = make_app(snap)
        n = [0]

        def send(req, symbol, context_tag="", max_retries=3):
            n[0] += 1
            return True, types.SimpleNamespace(order=1000 + n[0], price=req["price"]), ""
        app._send_mt5_order_with_retry = mock.Mock(side_effect=send)
        with fake_mt5(bid, ask):
            app._sigcopy_handle(text, 1, age, dict(app._sigcopy_snap))
        return app

    def test_vao_2_lenh_theo_tin(self):
        app = self.run_handle(SAMPLE, 3622.0, 3622.2)
        reqs = [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]
        self.assertEqual(len(reqs), 2)
        self.assertEqual([r["type"] for r in reqs], [1, 1])               # SELL
        self.assertEqual([r["sl"] for r in reqs], [3633.0, 3633.0])
        self.assertEqual([r["tp"] for r in reqs], [3610.0, 3566.0])       # lệnh 1 TP1, lệnh 2 TP2
        self.assertEqual({r["magic"] for r in reqs}, {b.KronosDesktopApp.SIGCOPY_MAGIC})
        self.assertEqual(reqs[0]["comment"], "KRCP 3610.00")
        self.assertEqual(reqs[0]["volume"], 0.01)
        self.assertEqual(app._sigcopy_tp1, {1001: 3610.0, 1002: 3610.0})
        app._telegram_queue.put.assert_called_once()
        # Tin báo: dòng đầu là kèo, mỗi lệnh 1 dòng '- #...' (02/12/2026)
        lines = app._telegram_queue.put.call_args[0][0][0].split("\n")
        self.assertTrue(lines[0].startswith("SELL "))
        self.assertEqual([ln[:16] for ln in lines[1:]], ["- Entry 1 #1001 ", "- Entry 2 #1002 "])  # nhãn Entry N (11/12/2026)

    def test_lot_theo_tin(self):
        app = self.run_handle(SAMPLE + "\nlot 0.05", 3622.0, 3622.2)
        reqs = [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]
        self.assertEqual([r["volume"] for r in reqs], [0.05, 0.05])
        self.assertIn("Lot theo tin: 0.05", app._telegram_queue.put.call_args[0][0][0])

    def test_lot_tin_qua_lon_bo_qua(self):
        app = self.run_handle(SAMPLE + "\nlot 5", 3622.0, 3622.2)
        reqs = [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]
        self.assertEqual([r["volume"] for r in reqs], [0.01, 0.01])
        self.assertIn("nên bỏ qua", app._telegram_queue.put.call_args[0][0][0])

    def test_so_lenh_theo_tin(self):
        app = self.run_handle(SAMPLE + "\n3 lệnh", 3622.0, 3622.2)
        self.assertEqual(app._send_mt5_order_with_retry.call_count, 3)
        self.assertIn("Số lệnh theo tin: 3", app._telegram_queue.put.call_args[0][0][0])

    def test_so_lenh_tin_qua_nhieu_bo_qua(self):
        app = self.run_handle(SAMPLE + "\n50 lệnh", 3622.0, 3622.2)
        self.assertEqual(app._send_mt5_order_with_retry.call_count, 2)  # ô Số lệnh mỗi kèo
        self.assertIn("nên bỏ qua", app._telegram_queue.put.call_args[0][0][0])

    def test_gia_lech_xa_khong_vao(self):
        app = self.run_handle(SAMPLE, 3617.0, 3617.2)                    # cách vùng 4 giá > 2
        app._send_mt5_order_with_retry.assert_not_called()
        self.assertIn("lệch tối đa", app._telegram_queue.put.call_args[0][0][0])

    def test_tin_cu_khong_vao(self):
        app = self.run_handle(SAMPLE, 3622.0, 3622.2, age=600)
        app._send_mt5_order_with_retry.assert_not_called()

    def test_gia_qua_sl_khong_vao(self):
        app = self.run_handle("Sell 3621\nSL 3623", 3623.5, 3623.7, snap={"max_dev": 5.0})
        app._send_mt5_order_with_retry.assert_not_called()

    def test_tin_thuong_im_lang(self):
        app = self.run_handle("Chào buổi sáng ae", 3622.0, 3622.2)
        app._send_mt5_order_with_retry.assert_not_called()
        app._telegram_queue.put.assert_not_called()

    def test_tin_admin_sl_be(self):
        app = make_app({"follow_be_msg": True})
        app._sigcopy_be_command = mock.Mock(return_value="ok")
        app._sigcopy_handle("SL BE nhé ae", 1, 5.0, dict(app._sigcopy_snap))
        app._sigcopy_be_command.assert_called_once()
        app = make_app({"follow_be_msg": False})                 # tắt ô -> im lặng
        app._sigcopy_be_command = mock.Mock(return_value="ok")
        app._sigcopy_handle("SL BE nhé ae", 1, 5.0, dict(app._sigcopy_snap))
        app._sigcopy_be_command.assert_not_called()
        app = make_app({"follow_be_msg": True})                  # tin cũ -> bỏ
        app._sigcopy_be_command = mock.Mock(return_value="ok")
        app._sigcopy_handle("SL BE", 1, 999.0, dict(app._sigcopy_snap))
        app._sigcopy_be_command.assert_not_called()

    def test_khong_dat_tp(self):
        app = self.run_handle(SAMPLE, 3622.0, 3622.2, snap={"tp_mode": "none", "n": 1})
        self.assertEqual(app._send_mt5_order_with_retry.call_args[0][0]["tp"], 0.0)


class TestDupAndPassedTp1(unittest.TestCase):
    """01/12/2026: giá đã vượt TP1 vẫn đặt lệnh chờ ở vùng Entry; kèo trùng đang còn lệnh thì không vào thêm."""
    BUY = "Buy scalp\nEntry 3617 - 3619\nSL 3507\nTP 3630- 3635 - 3660"

    def go(self, existing_orders=(), existing_pos=()):
        app = make_app({"entry_mode": "levels", "n": 2})
        app._positions_get_checked = mock.Mock(return_value=list(existing_pos))
        app._send_mt5_order_with_retry = mock.Mock(side_effect=[(True, types.SimpleNamespace(order=10 + i, price=0.0), "") for i in range(5)])
        with fake_mt5(3638.0, 3638.2):
            b.mt5.orders_get.return_value = list(existing_orders)
            app._sigcopy_handle_inner(self.BUY, 1, 5.0, app._sigcopy_snap)
        return app

    def test_gia_da_qua_tp1_van_dat_lenh_cho(self):
        app = self.go()
        reqs = [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]
        self.assertEqual([(r["action"], r["type"], r["price"]) for r in reqs], [(5, 2, 3619.0), (5, 2, 3617.0)])

    def test_keo_trung_khong_vao_them(self):
        o = types.SimpleNamespace(ticket=10, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, type=2, sl=3507.0, comment="KRCP 3630.00")
        app = self.go(existing_orders=[o])
        app._send_mt5_order_with_retry.assert_not_called()
        self.assertIn("đã có 1 lệnh copy", app._telegram_queue.put.call_args[0][0][0])
        p = types.SimpleNamespace(ticket=11, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, type=0, sl=3619.2, comment="KRCP 3630.00")
        app = self.go(existing_pos=[p])  # lệnh đã khớp, SL đã dời BE: vẫn là kèo trùng
        app._send_mt5_order_with_retry.assert_not_called()
        khac = types.SimpleNamespace(ticket=12, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, type=2, sl=3600.0, comment="KRCP 3640.00")
        app = self.go(existing_orders=[khac])  # kèo khác -> vẫn vào
        self.assertEqual(app._send_mt5_order_with_retry.call_count, 2)


class TestLevels(unittest.TestCase):
    LV = {"entry_mode": "levels"}

    def run_handle(self, text, bid, ask, snap=None):
        return TestHandle.run_handle(self, text, bid, ask, snap=dict(self.LV, **(snap or {})))

    def reqs(self, app):
        return [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]

    def test_entry_levels(self):
        from trading_modules.signal_parser import entry_levels
        self.assertEqual(entry_levels("SELL", 3626, 3628, 2), [3626, 3628])
        self.assertEqual(entry_levels("BUY", 3564, 3566, 2), [3566, 3564])
        self.assertEqual(entry_levels("SELL", 3626, 3628, 3, 1.5), [3626, 3627.5, 3629])
        self.assertEqual(entry_levels("BUY", 3564, 3566, 1), [3566])

    def test_doi_entry_so_chan(self):
        # 11/12/2026: chỉ Entry 1 số chẵn dời ra số lẻ để khớp sớm hơn (BUY +, SELL -); Entry sau theo bước giá
        from trading_modules.signal_parser import shift_round_levels
        self.assertEqual(shift_round_levels("BUY", [3648, 3647, 3646], 0.3), [3648.3, 3647, 3646])
        self.assertEqual(shift_round_levels("BUY", [3646.5, 3646], 0.3), [3646.5, 3646])
        self.assertEqual(shift_round_levels("SELL", [3648.0], 0.3), [3647.7])
        self.assertEqual(shift_round_levels("BUY", [3648.0], 0.0), [3648.0])
        # Ngẫu nhiên kiểu 0.123 / 0.212 (0.300 nhìn vẫn tròn, người dùng yêu cầu 11/12/2026)
        from trading_modules.signal_parser import odd_offset
        self.assertEqual(odd_offset(0.5, lambda: 0.0), 0.111)
        seq = iter([(0.2 - 0.111) / 0.389, (0.212 - 0.111) / 0.389])   # 0.200 có số 0 -> chọn lại 0.212
        self.assertEqual(odd_offset(0.5, lambda: next(seq)), 0.212)
        self.assertEqual(odd_offset(0.05, lambda: 0.7), 0.05)
        self.assertEqual(shift_round_levels("SELL", [3648.0, 3647.0], 0.5, rnd=lambda: (0.434 - 0.111) / 0.389), [3647.566, 3647.0])
        for _ in range(200):
            x = odd_offset(0.3, b.random.random)
            self.assertTrue(0.111 <= x <= 0.3 and "0" not in f"{x:.3f}"[2:], x)
        self.assertEqual(b.KronosDesktopApp.SIGCOPY_DEFAULTS["round_offset"], "0.3")   # người dùng chọn 0.3
        tin = ("BUY gold Scalp lại nhịp nha ae.\n#Vàng #Gold #Xauusd\nEntry 3646 3648\nSL 3636\n"
               "TP 3660 - 3665\nNhớ quản lý vốn nha.")
        app = self.run_handle(tin, 3654.0, 3654.2, snap={"round_offset": 0.3})     # giá còn trên vùng -> 2 BUY LIMIT
        r = self.reqs(app)
        # Entry 1 dời ngẫu nhiên 0.111..0.3, 3 chữ số lẻ không có số 0 (vd 3648.212); Entry 2 giữ 3646
        self.assertEqual([x["type"] for x in r], [2, 2])
        self.assertTrue(3648.111 <= r[0]["price"] <= 3648.3, r[0]["price"])
        self.assertNotIn("0", f"{r[0]['price']:.3f}".split(".")[1])
        self.assertEqual(r[1]["price"], 3646.0)
        self.assertEqual([x["sl"] for x in r], [3636.0, 3636.0])                     # SL không đổi
        app = self.run_handle(SAMPLE, 3615.0, 3615.2, snap={"round_offset": 0.3})  # SELL 3621 3623 -> 3620.7xx 3623
        px = [x["price"] for x in self.reqs(app)]
        self.assertTrue(3620.7 <= px[0] <= 3620.889, px)
        self.assertEqual(px[1], 3623.0)
        self.assertIn("Entry 1 #", app._telegram_queue.put.call_args[0][0][0])

    def test_sell_gia_chua_toi_dat_2_lenh_cho(self):
        app = self.run_handle(SAMPLE, 3615.0, 3615.2)                   # Entry 3621 3623, giá còn dưới vùng
        r = self.reqs(app)
        self.assertEqual([(x["action"], x["type"], x["price"]) for x in r], [(5, 3, 3621.0), (5, 3, 3623.0)])
        self.assertEqual([x["tp"] for x in r], [3610.0, 3566.0])
        self.assertEqual(r[0]["type_filling"], 2)                        # lệnh chờ thử RETURN trước

    def test_muc_dau_da_cham_vao_ngay_muc_sau_cho(self):
        app = self.run_handle(SAMPLE, 3621.5, 3621.7)
        r = self.reqs(app)
        self.assertEqual([(x["action"], x["type"]) for x in r], [(1, 1), (5, 3)])
        self.assertEqual(r[1]["price"], 3623.0)

    def test_buong_buoc_gia(self):
        app = self.run_handle(SAMPLE, 3615.0, 3615.2, snap={"n": 3, "entry_step": 4.0})   # 3621, 3625, 3629
        self.assertEqual([x["price"] for x in self.reqs(app)], [3621.0, 3625.0, 3629.0])
        app = self.run_handle(SAMPLE, 3615.0, 3615.2, snap={"n": 3, "entry_step": 6.0})   # 3627 ok, 3633 = SL -> bỏ
        self.assertEqual([x["price"] for x in self.reqs(app)], [3621.0, 3627.0])

    def test_gia_da_toi_tp1_van_dat_lenh_cho(self):
        app = self.run_handle(SAMPLE, 3609.0, 3609.2)                    # SELL, giá đã dưới TP1 -> vẫn chờ ở vùng Entry
        self.assertEqual(app._send_mt5_order_with_retry.call_count, 2)

    def test_buy_tin_mau_2(self):
        txt = "Buy scalp\nEntry 3564 - 3566\nSL 3544\nTP 3578- 3590 - 3625"
        app = self.run_handle(txt, 3563.7, 3563.9)                      # giá đã dưới vùng -> vào ngay cả 2
        r = self.reqs(app)
        self.assertEqual([(x["action"], x["type"], x["tp"]) for x in r], [(1, 0, 3578.0), (1, 0, 3590.0)])
        app = self.run_handle(txt, 3570.0, 3570.2)                      # giá trên vùng -> 2 lệnh chờ Buy Limit
        self.assertEqual([(x["action"], x["type"], x["price"]) for x in self.reqs(app)], [(5, 2, 3566.0), (5, 2, 3564.0)])


class TestPendingStep(unittest.TestCase):
    def order(self, ticket, typ=3, price=3623.0, setup=0, comment="KRCP 3610.00"):
        return types.SimpleNamespace(ticket=ticket, type=typ, price_open=price, price_current=3615.0, sl=3633.0, tp=3566.0,
                                     comment=comment, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, volume_current=0.01,
                                     time_setup=setup, symbol="XAUUSDm")

    def run_step(self, orders, bid, ask, tick_time, positions=(), act=True, hours=2.0):
        app = make_app()
        app._positions_get_checked = mock.Mock(return_value=list(positions))
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        app._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, ""))
        tick = types.SimpleNamespace(bid=bid, ask=ask, time=tick_time)
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=list(orders)),
                                 symbol_info_tick=mock.Mock(return_value=tick), ORDER_TYPE_BUY_LIMIT=2, TRADE_ACTION_REMOVE=8):
            rows = app._sigcopy_pending_step(dict(app._sigcopy_snap, pending_hours=hours), act=act)
        return app, rows

    def test_cho_binh_thuong(self):
        app, rows = self.run_step([self.order(1, setup=1000)], 3615.0, 3615.2, 1000 + 600)
        app._send_mt5_order_with_retry.assert_not_called()
        self.assertIn("Chờ khớp", rows[0]["status"])

    def test_qua_gio_thi_huy(self):
        app, _ = self.run_step([self.order(1, setup=1000)], 3615.0, 3615.2, 1000 + 2 * 3600 + 1)
        self.assertEqual(app._send_mt5_order_with_retry.call_args[0][0], {"action": 8, "order": 1})

    def test_gia_toi_tp1_khong_huy(self):
        app, _ = self.run_step([self.order(1, setup=1000)], 3609.9, 3610.0, 1100)
        app._send_mt5_order_with_retry.assert_not_called()

    def test_dang_tat_khong_huy(self):
        app, _ = self.run_step([self.order(1, setup=1000)], 3609.9, 3610.0, 99999, act=False)
        app._send_mt5_order_with_retry.assert_not_called()

    def run_kill(self, orders, positions, bid, ask, on=True, app=None):
        app = app or make_app()
        app._positions_get_checked = mock.Mock(return_value=list(positions))
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        app._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, ""))
        tick = types.SimpleNamespace(bid=bid, ask=ask, time=1100)
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=list(orders)),
                                 symbol_info_tick=mock.Mock(return_value=tick), ORDER_TYPE_BUY_LIMIT=2,
                                 TRADE_ACTION_REMOVE=8, POSITION_TYPE_BUY=0):
            app._sigcopy_pending_step(dict(app._sigcopy_snap, cancel_on_tp1=on), act=True)
        return app

    def spos(self, ticket, sl=3633.0, comment="KRCP 3610.00"):  # lệnh 1 SELL của kèo đã khớp ở 3623
        return types.SimpleNamespace(ticket=ticket, type=1, price_open=3623.0, price_current=3615.0, sl=sl, tp=3610.0,
                                     comment=comment, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, symbol="XAUUSDm")

    def test_lenh_1_khop_gia_cham_tp1_huy_lenh_cho_con_lai(self):
        app = self.run_kill([self.order(2, price=3626.0, setup=1000)], [self.spos(1)], 3609.8, 3610.0)
        self.assertEqual(app._send_mt5_order_with_retry.call_args[0][0], {"action": 8, "order": 2})

    def test_lenh_1_dong_o_tp1_van_nho_kheo_da_khop(self):
        app = make_app()
        self.run_kill([self.order(2, price=3626.0, setup=1000)], [self.spos(1)], 3615.0, 3615.2, app=app)  # khớp, chưa TP1
        app = self.run_kill([self.order(2, price=3626.0, setup=1000)], [], 3609.8, 3610.0, app=app)       # lệnh 1 đã đóng ở TP1
        self.assertEqual(app._send_mt5_order_with_retry.call_args[0][0], {"action": 8, "order": 2})

    def test_lenh_1_da_be_huy_lenh_cho(self):
        app = self.run_kill([self.order(2, price=3626.0, setup=1000)], [self.spos(1, sl=3622.8)], 3615.0, 3615.2)
        self.assertEqual(app._send_mt5_order_with_retry.call_args[0][0], {"action": 8, "order": 2})

    def test_chua_khop_lenh_nao_gia_qua_tp1_van_cho(self):
        app = self.run_kill([self.order(1, setup=1000), self.order(2, price=3626.0, setup=1000)], [], 3609.0, 3609.2)
        app._send_mt5_order_with_retry.assert_not_called()

    def test_tat_o_thi_khong_huy(self):
        app = self.run_kill([self.order(2, price=3626.0, setup=1000)], [self.spos(1)], 3609.8, 3610.0, on=False)
        app._send_mt5_order_with_retry.assert_not_called()

    def test_keo_khac_khong_bi_huy(self):
        app = self.run_kill([self.order(2, price=3640.0, setup=1000, comment="KRCP 3620.00")], [self.spos(1)], 3609.8, 3610.0)
        app._send_mt5_order_with_retry.assert_not_called()

    def test_bao_khop(self):
        app = make_app()
        app.__dict__["_sigcopy_pend_known"] = {7: "SELL LIMIT 3623"}
        app._positions_get_checked = mock.Mock(return_value=[types.SimpleNamespace(ticket=7)])
        tick = types.SimpleNamespace(bid=3623.0, ask=3623.2, time=5)
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=[]),
                                 symbol_info_tick=mock.Mock(return_value=tick), ORDER_TYPE_BUY_LIMIT=2):
            app._sigcopy_pending_step(dict(app._sigcopy_snap), act=True)
            app._telegram_queue.put.assert_not_called()                  # gom 2 giây rồi mới báo (11/12/2026)
            app.__dict__["_sigcopy_gone_ts"] -= 3.0
            app._sigcopy_pending_step(dict(app._sigcopy_snap), act=True)
        self.assertIn("ĐÃ KHỚP", app._telegram_queue.put.call_args[0][0][0])

    def test_huy_nhieu_lenh_cho_bao_1_tin(self):
        # Người dùng yêu cầu 11/12/2026: hủy nhiều lệnh chờ chỉ báo 1 tin
        app = make_app()
        app.__dict__["_sigcopy_pend_known"] = {1: "BUY LIMIT 3639", 2: "BUY LIMIT 3638.35", 3: "BUY LIMIT 3637.7", 4: "BUY LIMIT 3646"}
        app.__dict__["_sigcopy_rm_why"] = {1: "bạn bấm Đóng hết", 2: "bạn bấm Đóng hết", 3: "bạn bấm Đóng hết"}
        app._positions_get_checked = mock.Mock(return_value=[])
        tick = types.SimpleNamespace(bid=3623.0, ask=3623.2, time=5)
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=[]),
                                 symbol_info_tick=mock.Mock(return_value=tick), ORDER_TYPE_BUY_LIMIT=2):
            app._sigcopy_pending_step(dict(app._sigcopy_snap), act=True)
            app.__dict__["_sigcopy_gone_ts"] -= 3.0
            app._sigcopy_pending_step(dict(app._sigcopy_snap), act=True)
        app._telegram_queue.put.assert_called_once()
        txt = app._telegram_queue.put.call_args[0][0][0]
        self.assertTrue(txt.startswith("Đã hủy 3 lệnh chờ (lý do: bạn bấm Đóng hết):"))
        self.assertIn("1 lệnh chờ không còn trên MT5", txt)
        self.assertIn("- #4 (BUY LIMIT 3646)", txt)
        app._sigcopy_eno = {4: 2}
        self.assertEqual(app._sigcopy_tk(4), "Entry 2 #4")


class TestRoute(unittest.TestCase):
    def msg(self, chat=GID, frm=777, text=SAMPLE, mid=5):
        return {"chat": {"id": int(chat), "type": "supergroup", "title": "Nhom keo"}, "from": {"id": frm, "first_name": "A"},
                "text": text, "message_id": mid, "date": int(time.time())}

    def test_tin_nhom_bat_keo_khong_tra_loi(self):
        app = make_app()
        with mock.patch.object(b.threading, "Thread") as th:
            self.assertTrue(app._sigcopy_route(self.msg(), GID, "777", "111", "T"))
            th.assert_called_once()
            self.assertTrue(app._sigcopy_route(self.msg(), GID, "777", "111", "T"))  # cùng tin -> không xử lý lại
            th.assert_called_once()
            self.assertTrue(app._sigcopy_route(self.msg(frm=999, mid=6), GID, "999", "111", "T"))  # không phải người bắn kèo
            th.assert_called_once()

    def test_tin_anh_co_chu(self):
        app = make_app()
        m = self.msg()
        m.pop("text")
        m["caption"] = SAMPLE
        with mock.patch.object(b.threading, "Thread") as th:
            self.assertTrue(app._sigcopy_route(m, GID, "777", "111", "T"))
            th.assert_called_once()

    def test_dang_tat_van_im_lang(self):
        app = make_app({"enabled": False})
        with mock.patch.object(b.threading, "Thread") as th:
            self.assertTrue(app._sigcopy_route(self.msg(), GID, "777", "111", "T"))
            th.assert_not_called()

    def test_nhom_khac_de_luong_cu_xu_ly(self):
        app = make_app()
        self.assertFalse(app._sigcopy_route(self.msg(chat="-555"), "-555", "777", "111", "T"))
        self.assertFalse(app._sigcopy_route(self.msg(chat="111"), "111", "111", "111", "T"))

    def test_trong_danh_sach_thi_lay_admin_nhom(self):
        app = make_app({"senders": []})
        app._telegram_api_call = mock.Mock(return_value={"ok": True, "result": [{"user": {"id": 777}}]})
        self.assertTrue(app._sigcopy_sender_ok(self.msg(), "777", GID, app._sigcopy_snap, "T"))
        self.assertFalse(app._sigcopy_sender_ok(self.msg(frm=999), "999", GID, app._sigcopy_snap, "T"))
        self.assertEqual(app._telegram_api_call.call_count, 1)  # nhớ danh sách admin
        anon = dict(self.msg(frm=1087968824), sender_chat={"id": int(GID)})
        self.assertTrue(app._sigcopy_sender_ok(anon, "1087968824", GID, app._sigcopy_snap, "T"))

    def pv(self, text=SAMPLE, frm=111, mid=9):
        return {"chat": {"id": frm, "type": "private"}, "from": {"id": frm, "first_name": "Chu"},
                "text": text, "message_id": mid, "date": int(time.time())}

    def test_keo_gui_rieng_vao_lenh(self):
        app = make_app({"group_id": ""})
        app._tg_admin_ids = mock.Mock(return_value={"111"})
        with mock.patch.object(b.threading, "Thread") as th:
            self.assertTrue(app._sigcopy_private(self.pv(), "111", "111", "111", "T"))
            th.assert_called_once()
            self.assertTrue(app._sigcopy_private(self.pv(), "111", "111", "111", "T"))  # cùng tin -> không vào lại
            th.assert_called_once()
            self.assertFalse(app._sigcopy_private(self.pv(text="/stats", mid=10), "111", "111", "111", "T"))
            self.assertFalse(app._sigcopy_private(self.pv(text="chào bot", mid=11), "111", "111", "111", "T"))
            self.assertFalse(app._sigcopy_private(self.pv(frm=222, mid=12), "222", "222", "111", "T"))  # không phải chủ bot
            th.assert_called_once()
            self.assertFalse(app._sigcopy_private(self.pv(text="SL BE", mid=13), "111", "111", "111", "T"))  # ô tin BE tắt
            app._sigcopy_snap["follow_be_msg"] = True
            self.assertTrue(app._sigcopy_private(self.pv(text="SL BE", mid=14), "111", "111", "111", "T"))   # chuyển tiếp tin BE
            self.assertEqual(th.call_count, 2)

    def test_keo_gui_rieng_khi_tat_bao_lai(self):
        app = make_app({"enabled": False})
        app._tg_admin_ids = mock.Mock(return_value={"111"})
        app._telegram_api_call = mock.Mock()
        with mock.patch.object(b.threading, "Thread") as th:
            self.assertTrue(app._sigcopy_private(self.pv(), "111", "111", "111", "T"))
            th.assert_not_called()
        self.assertEqual(app._telegram_api_call.call_args[0][2]["chat_id"], "111")

    def test_chot_cung_khong_gui_vao_nhom_bat_keo(self):
        app = make_app()
        with mock.patch.object(b.urllib.request, "urlopen") as uo:
            self.assertIsNone(app._telegram_api_call("T", "sendMessage", {"chat_id": GID, "text": "x"}))
            self.assertIsNone(app._telegram_send_photo("T", GID, b"png"))
            uo.assert_not_called()


class TestButtons(unittest.TestCase):
    def pos(self, ticket, typ=0, vol=0.04, open_=3600.0, cur=3605.0, sl=3590.0, profit=20.0, magic=None, tp=0.0):
        return types.SimpleNamespace(ticket=ticket, symbol="XAUUSDm", type=typ, volume=vol, price_open=open_,
                                     price_current=cur, sl=sl, tp=tp, profit=profit,
                                     magic=b.KronosDesktopApp.SIGCOPY_MAGIC if magic is None else magic)

    def app(self, positions):
        a = make_app()
        a._positions_get_checked = mock.Mock(return_value=positions)
        a._close_single_pos = mock.Mock(return_value=(True, "ok"))
        a._modify_position_sltp = mock.Mock(return_value=True)
        a._is_pos_at_be = mock.Mock(return_value=False)
        a._sigcopy_cancel_all = mock.Mock(return_value=1)
        return a

    def mt5(self):
        info = types.SimpleNamespace(digits=2, volume_step=0.01, volume_min=0.01)
        return mock.patch.multiple(b.mt5, create=True, symbol_info=mock.Mock(return_value=info), POSITION_TYPE_BUY=0)

    def test_ban_phim_co_nut_khi_bat(self):
        a = make_app()
        a.profile_ctx = {}
        datas = [x["callback_data"] for row in a._get_telegram_inline_keyboard()["inline_keyboard"] for x in row]
        self.assertIn("cp_be", datas)
        a._sigcopy_snap["enabled"] = False
        datas = [x["callback_data"] for row in a._get_telegram_inline_keyboard()["inline_keyboard"] for x in row]
        self.assertNotIn("cp_be", datas)

    def test_doi_be_chi_lenh_copy_dang_lai(self):
        a = self.app([self.pos(1), self.pos(2, cur=3600.1, profit=0.5), self.pos(3, magic=0)])
        with self.mt5():
            out = a._sigcopy_manual_action("cp_be")
        a._modify_position_sltp.assert_called_once()
        self.assertEqual(a._modify_position_sltp.call_args[0][0].ticket, 1)
        self.assertAlmostEqual(a._modify_position_sltp.call_args[0][1], 3600.2)
        # lệnh 2 quá sát Entry: vào danh sách chờ, bot tự làm tiếp
        self.assertIn("#1", out)
        self.assertIn("bot tự làm tiếp", out)
        self.assertEqual(a._sigcopy_be_watch, {2})

    def test_doi_be_lenh_dang_lo_doi_tp_ve_entry(self):
        # BUY vào 3600 đang 3595 (lỗ): không dời SL được -> dời TP về 3600.2, giữ SL cũ
        a = self.app([self.pos(1, cur=3595.0, profit=-5.0)])
        with self.mt5():
            out = a._sigcopy_manual_action("cp_be")
        args = a._modify_position_sltp.call_args[0]
        self.assertEqual((args[1], args[2]), (3590.0, 3600.2))
        self.assertIn("dời TP về Entry+0.2", out)
        self.assertEqual(a._sigcopy_be_tp, {1})

    def test_chot_50(self):
        # 15/12/2026: nhiều lệnh -> đóng ceil(N/2) lệnh Entry xấu nhất, giữ lệnh Entry đẹp gồng tự do (xóa TP, tắt trượt SL)
        # 5 lệnh BUY (3700 xấu nhất .. 3696 đẹp nhất) -> đóng 3 lệnh (1, 2, 3), giữ 2 lệnh đẹp (4, 5)
        ps = [self.pos(i + 1, typ=0, vol=0.2, open_=3700.0 - i, tp=3710.0) for i in range(5)]
        a = self.app(ps)
        with self.mt5():
            out = a._sigcopy_manual_action("cp_half")
        closed_tks = [c.args[0].ticket for c in a._close_single_pos.call_args_list]
        self.assertEqual(closed_tks, [1, 2, 3])
        self.assertEqual(a._sigcopy_free_run(), {4, 5})
        self.assertEqual(a._modify_position_sltp.call_count, 2)  # bỏ TP cứng của 2 lệnh giữ lại
        self.assertIn("Giữ gồng tự do", out)

        # 3 lệnh SELL (3700 xấu nhất, 3701, 3702 đẹp nhất) -> đóng 2 lệnh (11, 12), giữ 1 lệnh đẹp (13)
        ps_s = [self.pos(11 + i, typ=1, vol=0.2, open_=3700.0 + i, tp=3690.0) for i in range(3)]
        a2 = self.app(ps_s)
        with self.mt5():
            a2._sigcopy_manual_action("cp_half")
        self.assertEqual([c.args[0].ticket for c in a2._close_single_pos.call_args_list], [11, 12])
        self.assertEqual(a2._sigcopy_free_run(), {13})

        # Chỉ có 1 lệnh duy nhất -> cắt 50% khối lượng (0.05 -> 0.02); 1 lệnh 0.01 -> báo quá nhỏ
        a3 = self.app([self.pos(21, vol=0.05)])
        with self.mt5():
            a3._sigcopy_manual_action("cp_half")
        a3._close_single_pos.assert_called_once()
        self.assertEqual((a3._close_single_pos.call_args[0][0].ticket, a3._close_single_pos.call_args[0][0].volume), (21, 0.02))
        self.assertEqual(a3._close_single_pos.call_args[1]["reason"], "CPHALF")
        self.assertIn(21, a3._sigcopy_free_run())

        a4 = self.app([self.pos(22, vol=0.01)])
        with self.mt5():
            out4 = a4._sigcopy_manual_action("cp_half")
        a4._close_single_pos.assert_not_called()
        self.assertIn("quá nhỏ", out4)

    def test_dong_het(self):
        # Đóng hết (13/12/2026): mọi lệnh mọi mã (copy, tay, bot AI), hủy mọi lệnh chờ trước; chỉ chừa lệnh GIỮ
        a = self.app([self.pos(1), self.pos(3, magic=0), self.pos(4, magic=20260501)])
        a.profile_settings = {"XAUUSD": {"symbol": "XAUUSDm"}, "BTCUSD": {"symbol": "BTCUSDm"}}
        a._send_mt5_order_with_retry = mock.Mock(return_value=(True, None, None))
        a._sigcopy_remove_order = mock.Mock(return_value=True)
        ords = [types.SimpleNamespace(ticket=7, magic=0, type=2), types.SimpleNamespace(ticket=8, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, type=3)]
        og = mock.Mock(side_effect=lambda symbol=None: ords if symbol == "XAUUSDm" else [])
        with self.mt5(), mock.patch.multiple(b.mt5, create=True, orders_get=og, TRADE_ACTION_REMOVE=8):
            a._positions_get_checked = mock.Mock(side_effect=lambda symbol=None: [self.pos(1), self.pos(3, magic=0), self.pos(4, magic=20260501)] if symbol == "XAUUSDm" else [])
            out = a._sigcopy_manual_action("cp_close")
        self.assertEqual(sorted(c.args[0].ticket for c in a._close_single_pos.call_args_list), [1, 3, 4])
        self.assertEqual({c.kwargs["symbol"] for c in og.call_args_list}, {"XAUUSDm", "BTCUSDm", "USOILm"})
        a._sigcopy_remove_order.assert_called_once()                      # lệnh chờ copy hủy qua hàm copy
        self.assertEqual(a._send_mt5_order_with_retry.call_args[0][0]["order"], 7)
        self.assertIn("Đã đóng 3/3 lệnh", out)
        self.assertIn("Hủy 2 lệnh chờ", out)

    def test_dong_huy_theo_chieu(self):
        # Đóng/Hủy SELL (13/12/2026): chỉ lệnh copy SELL + lệnh chờ copy SELL; lệnh tay và kèo BUY không đụng
        a = self.app([self.pos(1, typ=0), self.pos(2, typ=1), self.pos(3, typ=1, magic=0), self.pos(4, typ=0, magic=0)])
        with self.mt5():
            out = a._sigcopy_manual_action("cp_close_sell", who="An (admin nhóm)")
        self.assertEqual(sorted(c.args[0].ticket for c in a._close_single_pos.call_args_list), [2])
        a._sigcopy_cancel_all.assert_called_once_with("An (admin nhóm) bấm Đóng/Hủy SELL trên Telegram",
                                                      include_manual=False, side=False)
        self.assertIn("lệnh chờ copy kèo SELL", out)
        self.assertIn("Lệnh tay không đụng", out)

    def test_huy_lenh_cho_theo_chieu(self):
        a = make_app()
        a._sigcopy_remove_order = mock.Mock(return_value=True)
        mg = b.KronosDesktopApp.SIGCOPY_MAGIC
        ords = [types.SimpleNamespace(ticket=1, magic=mg, type=2), types.SimpleNamespace(ticket=2, magic=mg, type=3),
                types.SimpleNamespace(ticket=3, magic=0, type=3)]
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=ords)):
            self.assertEqual(a._sigcopy_cancel_all("x", include_manual=True, side=False), 2)
        self.assertEqual(sorted(c.args[0].ticket for c in a._sigcopy_remove_order.call_args_list), [2, 3])

    def test_tin_bao_ghi_ten_nguoi_bam(self):
        a = make_app({"admin_buttons": True})
        a._tg_can_control = mock.Mock(return_value=False)
        a._sigcopy_button = mock.Mock()
        admins = {"ok": True, "result": [{"user": {"id": 555}}]}
        a._telegram_api_call = mock.Mock(side_effect=lambda tok, meth, data=None, **k: admins if meth == "getChatAdministrators" else None)
        a._handle_telegram_callback({"id": "w1", "data": "cp_close_buy", "from": {"id": 555, "first_name": "An"},
                                     "message": {}}, "-100777", "T")
        self.assertEqual(a._sigcopy_button.call_args[1]["who"], "An (Admin)")
        a._tg_can_control = mock.Mock(return_value=True)
        a._handle_telegram_callback({"id": "w2", "data": "cp_be", "from": {"id": 9, "first_name": "Chu"},
                                     "message": {}}, "-100777", "T")
        self.assertEqual(a._sigcopy_button.call_args[1]["who"], "")
        b2 = make_app()
        b2._sigcopy_manual_action = mock.Mock(return_value="Chốt 50%: xong.")
        b2._sigcopy_event = mock.Mock()
        b2._telegram_send_with_keyboard = mock.Mock()
        b2._sigcopy_button_run("cp_half", "-100777", "T", "An (admin nhóm)")
        self.assertTrue(b2._telegram_send_with_keyboard.call_args[0][2].startswith("An (admin nhóm) bấm nút Chốt 50%."))
        b2._sigcopy_button_run("cp_half", "-100777", "T", "")
        self.assertEqual(b2._telegram_send_with_keyboard.call_args[0][2], "Chốt 50%: xong.")

    def test_huy_lenh_cho_gom_lenh_tay(self):
        a = make_app()
        a._sigcopy_remove_order = mock.Mock(return_value=True)
        ords = [types.SimpleNamespace(ticket=1, magic=b.KronosDesktopApp.SIGCOPY_MAGIC), types.SimpleNamespace(ticket=2, magic=0),
                types.SimpleNamespace(ticket=3, magic=20260501)]
        with mock.patch.multiple(b.mt5, create=True, orders_get=mock.Mock(return_value=ords)):
            self.assertEqual(a._sigcopy_cancel_all("x"), 1)                       # /copy_cancel: chỉ lệnh chờ copy
            self.assertEqual(a._sigcopy_cancel_all("x", include_manual=True), 2)  # Đóng hết: cả lệnh chờ tay

    def test_dong_het_phai_xac_nhan_va_chi_chu_bot(self):
        a = make_app()
        a._telegram_api_call = mock.Mock()
        a._telegram_send_with_keyboard = mock.Mock()
        a._cp_all_symbols = mock.Mock(return_value=["XAUUSDm"])
        with mock.patch.object(b.threading, "Thread") as th:
            a._sigcopy_button("cp_close", "q1", "111", "T")
            th.assert_not_called()                                   # bấm Đóng hết: chỉ hỏi xác nhận
            kb = a._telegram_send_with_keyboard.call_args[1]["reply_markup"]["inline_keyboard"][0]
            self.assertEqual([x["callback_data"] for x in kb], ["cp_close_ok", "cp_close_no"])
            a._sigcopy_button("cp_close_no", "q2", "111", "T")
            a._sigcopy_button("cp_close_ok", "q3", "111", "T")
            th.assert_not_called()                                   # đã bấm Không -> xác nhận vô hiệu
            a._sigcopy_button("cp_close", "q4", "111", "T")
            a.__dict__["_cp_close_ask"] = time.time() - 61
            a._sigcopy_button("cp_close_ok", "q5", "111", "T")
            th.assert_not_called()                                   # quá 60 giây
            a._sigcopy_button("cp_close", "q6", "111", "T")
            a._sigcopy_button("cp_close_ok", "q7", "111", "T")
            th.assert_called_once()
            self.assertEqual(th.call_args[1]["args"][0], "cp_close")
        a._tg_can_control = mock.Mock(return_value=False)
        a._sigcopy_button = mock.Mock()
        a._handle_telegram_callback({"id": "q8", "data": "cp_close_ok", "from": {"id": 999}, "message": {}}, "111", "T")
        a._sigcopy_button.assert_not_called()

    def test_admin_nhom_bam_duoc_3_nut_copy(self):
        a = make_app({"admin_buttons": False})
        a._tg_can_control = mock.Mock(return_value=False)
        a._sigcopy_button = mock.Mock()
        admins = {"ok": True, "result": [{"user": {"id": 555}}]}
        a._telegram_api_call = mock.Mock(side_effect=lambda tok, meth, data=None, **k: admins if meth == "getChatAdministrators" else None)
        a._handle_telegram_callback({"id": "q3b", "data": "cp_half", "from": {"id": 555}, "message": {}}, "-100777", "T")
        a._sigcopy_button.assert_not_called()                    # ô 'Cho admin nhóm bấm nút' TẮT -> không
        a._sigcopy_snap["admin_buttons"] = True
        a._handle_telegram_callback({"id": "q4", "data": "cp_half", "from": {"id": 555}, "message": {}}, "-100777", "T")
        a._sigcopy_button.assert_called_once()
        a._handle_telegram_callback({"id": "q5", "data": "cp_half", "from": {"id": 666}, "message": {}}, "-100777", "T")
        a._sigcopy_button.assert_called_once()                   # không phải admin nhóm -> không
        a._handle_telegram_callback({"id": "q6", "data": "tg_stop_all", "from": {"id": 555}, "message": {}}, "-100777", "T")
        deny = [c for c in a._telegram_api_call.call_args_list
                if c.args[1] == "answerCallbackQuery" and c.args[2].get("callback_query_id") == "q6"]
        self.assertTrue(deny and deny[0].args[2].get("show_alert"))  # admin nhóm KHÔNG được tắt/bật bot

    def test_moi_thanh_vien_nhom_bam_duoc_3_nut_copy(self):
        a = make_app({"all_buttons": False})
        a._tg_can_control = mock.Mock(return_value=False)
        a._sigcopy_button = mock.Mock()
        a._telegram_api_call = mock.Mock(return_value={"ok": True, "result": []})
        grp = {"chat": {"id": -100777}}
        a._handle_telegram_callback({"id": "m1", "data": "cp_be", "from": {"id": 888}, "message": grp}, "-100777", "T")
        a._sigcopy_button.assert_not_called()                    # ô TẮT -> thành viên thường không bấm được
        a._sigcopy_snap["all_buttons"] = True
        a._handle_telegram_callback({"id": "m2", "data": "cp_be", "from": {"id": 888}, "message": grp}, "-100777", "T")
        a._sigcopy_button.assert_called_once()
        a._handle_telegram_callback({"id": "m3", "data": "cp_be", "from": {"id": 888}, "message": {"chat": {"id": -100999}}},
                                    "-100777", "T")
        a._sigcopy_button.assert_called_once()                   # nút ở nhóm khác -> không
        a._handle_telegram_callback({"id": "m4", "data": "tg_stop_all", "from": {"id": 888}, "message": grp}, "-100777", "T")
        deny = [c for c in a._telegram_api_call.call_args_list
                if c.args[1] == "answerCallbackQuery" and c.args[2].get("callback_query_id") == "m4"]
        self.assertTrue(deny and deny[0].args[2].get("show_alert"))  # thành viên KHÔNG được tắt/bật bot


class TestRemoteToggle(unittest.TestCase):
    def app(self):
        a = make_app()
        a.root = types.SimpleNamespace(after=lambda ms, fn=None: None)
        a._ui_after = mock.Mock()
        a._telegram_api_call = mock.Mock()
        a.telegram_admin_ids_var = types.SimpleNamespace(get=lambda: "111")
        return a

    def test_chu_bot_bat_tat(self):
        for cmd, on in (("/copy_on", True), ("/copy_off", False), ("tắt copy", False), ("/copy_on@bot_x", True)):
            a = self.app()
            a._tg_bot_username = "bot_x"
            a._handle_telegram_command(cmd, "111", "T", from_id="111")
            a._ui_after.assert_called_once_with(0, a._sigcopy_set_enabled, on)
            self.assertIn("COPY KÈO", a._telegram_api_call.call_args[0][2]["text"])

    def test_nguoi_la_khong_bat_duoc(self):
        a = self.app()
        a._handle_telegram_command("/copy_on", "-5282444977", "T", from_id="222", in_group=True)
        a._ui_after.assert_not_called()

    def test_xem_trang_thai(self):
        a = self.app()
        a._handle_telegram_command("/copy", "111", "T", from_id="111")
        a._ui_after.assert_not_called()
        self.assertIn("đang BẬT", a._telegram_api_call.call_args[0][2]["text"])


class TestBeStep(unittest.TestCase):
    def pos(self, ticket, typ, open_p, cur, sl, tp, comment="KRCP 3610.00"):
        return types.SimpleNamespace(ticket=ticket, type=typ, price_open=open_p, price_current=cur, sl=sl, tp=tp,
                                     comment=comment, magic=b.KronosDesktopApp.SIGCOPY_MAGIC, volume=0.01, profit=1.0,
                                     time=0, symbol="XAUUSDm")

    def run_step(self, positions, act=True, be_mode="tp1"):
        app = make_app()
        app._positions_get_checked = mock.Mock(return_value=positions)
        app._modify_position_sltp = mock.Mock(return_value=True)
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        with mock.patch.multiple(b.mt5, create=True, symbol_info=mock.Mock(return_value=types.SimpleNamespace(digits=2)),
                                 POSITION_TYPE_BUY=0):
            rows = app._sigcopy_be_step(dict(app._sigcopy_snap, be_mode=be_mode), act=act)
        return app, rows

    def test_cham_tp1_doi_sl(self):
        app, rows = self.run_step([self.pos(1, 1, 3622.0, 3609.9, 3633.0, 3566.0)])  # SELL, giá đã chạm TP1 3610
        app._modify_position_sltp.assert_called_once()
        self.assertAlmostEqual(app._modify_position_sltp.call_args[0][1], 3621.8)
        app, _ = self.run_step([self.pos(1, 1, 3622.0, 3615.0, 3633.0, 3566.0)])     # chưa chạm
        app._modify_position_sltp.assert_not_called()

    def test_tat_hoac_khong_phai_lenh_copy(self):
        app, _ = self.run_step([self.pos(1, 1, 3622.0, 3609.0, 3633.0, 3566.0)], act=False)
        app._modify_position_sltp.assert_not_called()
        p = self.pos(2, 1, 3622.0, 3609.0, 3633.0, 3566.0)
        p.magic = 0
        app, rows = self.run_step([p])
        self.assertEqual(rows, [])
        app._modify_position_sltp.assert_not_called()

    def test_lai_1r(self):
        app, _ = self.run_step([self.pos(1, 0, 3600.0, 3610.5, 3590.0, 3650.0, comment="")], be_mode="1r")  # BUY lãi 1.05R
        self.assertAlmostEqual(app._modify_position_sltp.call_args[0][1], 3600.2)

    def test_lai_du_so_gia_doi_rieng_tung_lenh(self):
        # BUY vào 3619 đang 3624.1 (lãi 5.1 giá) -> dời riêng lệnh này; SELL vào 3630 đang 3627 (lãi 3 giá) -> chờ
        p1 = self.pos(1, 0, 3619.0, 3624.1, 3507.0, 3630.0, comment="KRCP 3630.00")
        p2 = self.pos(2, 1, 3630.0, 3627.0, 3640.0, 3600.0, comment="KRCP 3610.00")
        app = make_app()
        app._positions_get_checked = mock.Mock(return_value=[p1, p2])
        app._modify_position_sltp = mock.Mock(return_value=True)
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        with mock.patch.multiple(b.mt5, create=True, symbol_info=mock.Mock(return_value=types.SimpleNamespace(digits=2)),
                                 POSITION_TYPE_BUY=0):
            rows = app._sigcopy_be_step(dict(app._sigcopy_snap, be_mode="price", be_price=5.0), act=True)
        app._modify_position_sltp.assert_called_once()
        self.assertIs(app._modify_position_sltp.call_args[0][0], p1)
        self.assertAlmostEqual(app._modify_position_sltp.call_args[0][1], 3619.2)
        self.assertAlmostEqual(app._modify_position_sltp.call_args[0][2], 3630.0)  # giữ TP1 của lệnh
        self.assertIn("Chờ lãi 5 giá", rows[1]["status"])

    def test_danh_sach_cho_be_thu_lai(self):
        p = self.pos(5, 0, 3600.0, 3603.0, 3590.0, 3630.0, comment="KRCP 3630.00")  # nay đã lãi đủ xa
        app = make_app()
        app._sigcopy_be_watch = {5}
        app._positions_get_checked = mock.Mock(return_value=[p])
        app._modify_position_sltp = mock.Mock(return_value=True)
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        with mock.patch.multiple(b.mt5, create=True, symbol_info=mock.Mock(return_value=types.SimpleNamespace(digits=2)),
                                 POSITION_TYPE_BUY=0):
            app._sigcopy_be_step(dict(app._sigcopy_snap, be_mode="off"), act=True)
        self.assertAlmostEqual(app._modify_position_sltp.call_args[0][1], 3600.2)
        self.assertEqual(app._sigcopy_be_watch, set())

    def run_trail(self, positions, trail=2.0, be_mode="off"):
        app = make_app()
        app._positions_get_checked = mock.Mock(return_value=positions)
        app._modify_position_sltp = mock.Mock(return_value=True)
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        with mock.patch.multiple(b.mt5, create=True, symbol_info=mock.Mock(return_value=types.SimpleNamespace(digits=2)),
                                 POSITION_TYPE_BUY=0):
            rows = app._sigcopy_be_step(dict(app._sigcopy_snap, be_mode=be_mode, trail_price=trail), act=True)
        return app, rows

    def test_truot_sl_sau_tp(self):
        # BUY vào 3600, mốc TP 3610 (cách 10), bước 2: đi 12 -> SL 3610; đi 14 -> SL 3612; đi 11.5 -> chưa
        cm = "KRCP 3610.00 3610.00"
        app, _ = self.run_trail([self.pos(1, 0, 3600.0, 3612.0, 3590.0, 0.0, comment=cm)])
        self.assertEqual(app._modify_position_sltp.call_args[0][1:], (3610.0, 0.0))
        app, _ = self.run_trail([self.pos(1, 0, 3600.0, 3614.1, 3610.0, 0.0, comment=cm)])
        self.assertEqual(app._modify_position_sltp.call_args[0][1:], (3612.0, 0.0))
        app, rows = self.run_trail([self.pos(1, 0, 3600.0, 3611.5, 3590.0, 0.0, comment=cm)])
        app._modify_position_sltp.assert_not_called()
        self.assertIn("Trượt SL mỗi 2 giá sau TP 3610", rows[0]["status"])
        # Tắt (0) thì không trượt
        app, _ = self.run_trail([self.pos(1, 0, 3600.0, 3620.0, 3590.0, 0.0, comment=cm)], trail=0.0)
        app._modify_position_sltp.assert_not_called()

    def test_truot_moc_tp_rieng_tung_lenh(self):
        # Lệnh 2 SELL mốc TP2 3566: giá đã qua TP1 3610 nhưng chưa qua TP2 -> chưa trượt
        p = self.pos(2, 1, 3622.0, 3605.0, 3633.0, 0.0, comment="KRCP 3610.00 3566.00")
        app, _ = self.run_trail([p])
        app._modify_position_sltp.assert_not_called()
        p = self.pos(2, 1, 3622.0, 3563.9, 3633.0, 0.0, comment="KRCP 3610.00 3566.00")
        app, _ = self.run_trail([p])
        self.assertEqual(app._modify_position_sltp.call_args[0][1:], (3566.0, 0.0))

    def test_lenh_cu_bo_tp_tren_san(self):
        # Lệnh mở trước khi bật trượt, TP 3610 trên sàn -> bỏ TP, nhớ làm mốc
        p = self.pos(1, 0, 3600.0, 3605.0, 3590.0, 3610.0, comment="KRCP 3610.00")
        app, _ = self.run_trail([p])
        self.assertEqual(app._modify_position_sltp.call_args[0][1:], (3590.0, 0.0))
        self.assertEqual(app._sigcopy_anchor, {1: 3610.0})
        # TP về Entry + BE+ (lệnh lỗ, nút Dời BE) gần hơn TP1 -> giữ nguyên
        p = self.pos(1, 0, 3600.0, 3597.0, 3590.0, 3600.2, comment="KRCP 3610.00")
        app, _ = self.run_trail([p])
        app._modify_position_sltp.assert_not_called()

    def test_khong_co_tp_truot_tu_entry(self):
        app, _ = self.run_trail([self.pos(1, 0, 3600.0, 3602.5, 3590.0, 0.0, comment="")])
        self.assertEqual(app._modify_position_sltp.call_args[0][1:], (3600.2, 0.0))

    def test_dat_lenh_khong_tp_khi_truot(self):
        app = TestHandle().run_handle(SAMPLE, 3622.0, 3622.2, snap={"trail_price": 2.0})
        reqs = [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]
        self.assertEqual([r["tp"] for r in reqs], [0.0, 0.0])
        self.assertEqual([r["comment"] for r in reqs], ["KRCP 3610.00 3610.00", "KRCP 3610.00 3566.00"])
        self.assertEqual(b.KronosDesktopApp.SIGCOPY_DEFAULTS["trail_price"], "0")  # mặc định tắt

    def test_o_so_gia_doc_va_luu(self):
        self.assertEqual(b.KronosDesktopApp.SIGCOPY_BE_MODES["Khi lãi đạt số giá"], "price")
        self.assertEqual(b.KronosDesktopApp.SIGCOPY_DEFAULTS["be_price"], "5")
        self.assertEqual(b.KronosDesktopApp.SIGCOPY_DEFAULTS["be_mode"], "Khi giá chạm TP1")  # mặc định không đổi


class TestHalfTp1(unittest.TestCase):
    """15/12/2026: Chế độ TP 'Chốt 50% tại TP1, còn lại gồng lãi' (half_tp1)."""
    def pos(self, ticket, typ, op, cur, sl, tp=0.0, vol=0.2, comment="KRCP 3610.00", profit=20.0):
        return types.SimpleNamespace(
            ticket=ticket, symbol="XAUUSDm", type=typ, volume=vol, price_open=op,
            price_current=cur, sl=sl, tp=tp, profit=profit, time=1000,
            magic=b.KronosDesktopApp.SIGCOPY_MAGIC, comment=comment
        )

    def _run(self, app, positions, cfg_over=None, deals=()):
        app._positions_get_checked = mock.Mock(return_value=positions)
        if not hasattr(app, "_modify_position_sltp") or not isinstance(app._modify_position_sltp, mock.Mock):
            app._modify_position_sltp = mock.Mock(return_value=True)
        if not hasattr(app, "_close_single_pos") or not isinstance(app._close_single_pos, mock.Mock):
            app._close_single_pos = mock.Mock(return_value=(True, "ok"))
        app._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *a, **k: fn(*a))
        info = types.SimpleNamespace(digits=2, volume_step=0.01, volume_min=0.01)
        cfg = dict(app._sigcopy_snap, tp_mode="half_tp1", be_mode="off", trail_price=0.0)
        cfg.update(cfg_over or {})
        with mock.patch.multiple(b.mt5, create=True, symbol_info=mock.Mock(return_value=info),
                                 POSITION_TYPE_BUY=0, history_deals_get=mock.Mock(return_value=deals)), \
                mock.patch.object(b, "MT5_AVAILABLE", True):
            return app._sigcopy_be_step(cfg, act=True)

    def test_pick_tp_va_dat_lenh_half_tp1(self):
        self.assertEqual(b.KronosDesktopApp.SIGCOPY_TP_MODES["Chốt 50% tại TP1, còn lại gồng lãi"], "half_tp1")
        self.assertEqual(pick_tp([3610.0, 3566.0], 0, "half_tp1"), 0.0)
        app = TestHandle().run_handle(SAMPLE, 3622.0, 3622.2, snap={"tp_mode": "half_tp1", "lot": 0.2})
        reqs = [c[0][0] for c in app._send_mt5_order_with_retry.call_args_list]
        self.assertEqual([r["tp"] for r in reqs], [0.0, 0.0])
        self.assertEqual([r["comment"] for r in reqs], ["KRCP 3610.00", "KRCP 3610.00"])

    def test_chot_50_tai_tp1_khong_chot_dup(self):
        app = make_app()
        # Chưa chạm TP1 3610 (SELL vào 3622, hiện 3615) -> chưa chốt
        p = self.pos(101, 1, 3622.0, 3615.0, 3633.0, 0.0, vol=0.2)
        rows = self._run(app, [p])
        app._close_single_pos.assert_not_called()
        self.assertIn("Chờ TP1 3610 chốt 50%", rows[0]["status"])
        # Chạm TP1 3610 -> chốt đúng 0.1 lot (50%), reason CPTP1H
        p.price_current = 3609.8
        rows = self._run(app, [p])
        app._close_single_pos.assert_called_once()
        closed_part = app._close_single_pos.call_args[0][0]
        self.assertAlmostEqual(closed_part.volume, 0.1)
        self.assertEqual(app._close_single_pos.call_args[1]["reason"], "CPTP1H")
        # Tick kế tiếp: còn 0.1 lot đang gồng tự do -> KHÔNG chốt tiếp 50% nữa
        p.volume = 0.1
        p.price_current = 3605.0
        rows = self._run(app, [p])
        app._close_single_pos.assert_called_once()
        self.assertIn("gồng tự do (không trượt SL, không TP)", rows[0]["status"])

    def test_chong_chot_dup_khi_mo_lai_app(self):
        # Sau khi mở lại app, _sigcopy_tp1_half_done trống nhưng MT5 đã có deal OUT -> không chốt lại
        app = make_app()
        p = self.pos(202, 0, 3600.0, 3612.0, 3600.2, 0.0, vol=0.1, comment="KRCP 3610.00")
        prev_deals = [types.SimpleNamespace(entry=0), types.SimpleNamespace(entry=1)]
        self._run(app, [p], deals=prev_deals)
        app._close_single_pos.assert_not_called()
        self.assertIn(202, app._sigcopy_tp1_half_done)
        self.assertIn(202, app._sigcopy_free_run())

    def test_5_lenh_dong_3_entry_xau_giu_2_entry_dep(self):
        # 5 lệnh BUY (Entry 3604 xấu nhất .. 3600 đẹp nhất) chạm TP1 3610 -> đóng 3 lệnh (301, 302, 303), giữ 2 lệnh đẹp (304, 305)
        app = make_app()
        ps = [self.pos(301 + i, 0, 3604.0 - i, 3610.5, 3590.0, 0.0, vol=0.2, comment="KRCP 3610.00") for i in range(5)]
        self._run(app, ps)
        closed_tickets = [c[0][0].ticket for c in app._close_single_pos.call_args_list]
        self.assertEqual(closed_tickets, [301, 302, 303])
        self.assertEqual(app._sigcopy_free_run(), {304, 305})

    def test_bo_qua_lenh_giu_va_tat_truot_sl_sau_chot_50(self):
        # Lệnh /giu -> không chốt 50%
        app = make_app()
        app._cm_protected = mock.Mock(return_value={401})
        p_giu = self.pos(401, 0, 3600.0, 3615.0, 3590.0, 0.0, vol=0.2, comment="KRCP 3610.00")
        self._run(app, [p_giu])
        app._close_single_pos.assert_not_called()
        # Sau khi chốt 50% (trong free_run): kể cả ô trail_price=1.5 đang bật, bot KHÔNG trượt SL nữa và bỏ TP nếu có
        app2 = make_app()
        app2._sigcopy_free_run_set = {402}
        p_run = self.pos(402, 0, 3600.0, 3615.0, 3600.2, 0.0, vol=0.1, comment="KRCP 3610.00")
        rows = self._run(app2, [p_run], cfg_over={"tp_mode": "each", "trail_price": 1.5})
        app2._modify_position_sltp.assert_not_called()
        self.assertIn("không trượt SL, không TP", rows[0]["status"])


class TestPartial50ByPrice(unittest.TestCase):
    """15/12/2026: Lệnh Telegram '<ID> chot 50 <mức giá>' áp dụng cho MỌI lệnh (lệnh tay, copy kèo, bot)."""
    def _mk(self, tmp_path=None):
        a = make_app()
        if tmp_path:
            a.__dict__["_p50_path"] = tmp_path
        a._close_single_pos = mock.Mock(return_value=(True, "ok"))
        a._modify_position_sltp = mock.Mock(return_value=True)
        a._dispatch_pos_action_async = mock.Mock(side_effect=lambda key, fn, *args, **kw: fn(*args))
        return a

    def test_lenh_tay_va_copy_chot_50_theo_gia(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            pfile = os.path.join(td, "p50.json")
            a = self._mk(pfile)
            # Lệnh tay BUY BTCUSDc #999001 (magic=0), 0.2 lot, hiện 46000 -> hẹn chốt 50% tại 47000
            p_man = types.SimpleNamespace(
                ticket=999001, symbol="BTCUSDc", type=0, volume=0.2, price_open=45500.0,
                price_current=46000.0, sl=45000.0, tp=0.0, profit=10.0, magic=0
            )
            # Lệnh copy SELL XAUUSDc #999002, 0.4 lot, hiện 3720 -> hẹn chốt 50% tại 3710
            p_cp = types.SimpleNamespace(
                ticket=999002, symbol="XAUUSDc", type=1, volume=0.4, price_open=3725.0,
                price_current=3720.0, sl=3735.0, tp=3705.0, profit=20.0, magic=b.KronosDesktopApp.SIGCOPY_MAGIC
            )
            a._positions_get_checked = mock.Mock(return_value=[p_man, p_cp])
            info = types.SimpleNamespace(digits=2, volume_step=0.01, volume_min=0.01, point=0.01)
            tick_btc = types.SimpleNamespace(bid=46000.0, ask=46010.0)
            tick_xau = types.SimpleNamespace(bid=3719.8, ask=3720.0)
            with mock.patch.multiple(
                b.mt5, create=True, POSITION_TYPE_BUY=0,
                symbol_info=mock.Mock(return_value=info),
                symbol_info_tick=mock.Mock(side_effect=lambda s: tick_btc if "BTC" in s else tick_xau),
            ), mock.patch.object(b, "MT5_AVAILABLE", True):
                r1 = a._p50_command("999001 chot 50 47000")
                r2 = a._p50_command("#999002 chốt 50% 3710")
                self.assertIn("lệnh tay", r1)
                self.assertIn("≥ 47000.00", r1)
                self.assertIn("copy kèo", r2)
                self.assertIn("≤ 3710.00", r2)
                self.assertIn("999001", a._p50_command("chot 50"))
                # Kiểm tra lưu file sống sót qua khởi động lại app
                a_reload = self._mk(pfile)
                self.assertEqual(set(a_reload._p50_targets().keys()), {999001, 999002})
                # Giá chưa chạm -> chưa đóng
                a._p50_tick()
                a._close_single_pos.assert_not_called()
                # BTC chạm 47005, XAU chạm 3709.5 -> chốt 50% cả 2 lệnh (0.1 và 0.2 lot)
                p_man.price_current = 47005.0
                p_cp.price_current = 3709.5
                a._p50_tick()
                closed = [(c.args[0].ticket, c.args[0].volume, c.kwargs["reason"]) for c in a._close_single_pos.call_args_list]
                self.assertEqual(closed, [(999001, 0.1, "P50PX"), (999002, 0.2, "P50PX")])
                self.assertEqual(a._p50_targets(), {})  # đã xóa sau khi chốt
                self.assertIn(999002, a._sigcopy_free_run())  # lệnh copy chuyển gồng tự do

    def test_huy_va_kiem_tra_quyen_router(self):
        a = self._mk()
        a.__dict__["_p50_map"] = {888001: {"ticket": 888001, "symbol": "XAUUSDc", "side": "BUY", "target": 3750.0, "dir": ">=", "digits": 2}}
        self.assertIn("Đã HỦY", a._p50_command("888001 huy chot 50"))
        self.assertEqual(a._p50_targets(), {})
        # Kiểm tra router Telegram: người lạ bị từ chối
        a._tg_can_control = mock.Mock(return_value=False)
        a._tg_deny_control_text = mock.Mock(return_value="DENY")
        a._telegram_api_call = mock.Mock()
        a._handle_telegram_command("888001 chot 50 3750", "-1001", "TOK", from_id="999", in_group=True)
        a._telegram_api_call.assert_called_once()
        self.assertEqual(a._telegram_api_call.call_args[0][2]["text"], "DENY")


if __name__ == "__main__":
    unittest.main()
