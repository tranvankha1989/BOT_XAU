"""Test hồi quy cho các sửa của Giai đoạn 1 (không gọi MT5 thật, toàn bộ dùng mock)."""
import os
import sys
import threading
import types
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b

PK = "XAUUSD"
SYM = "XAUUSDm"
MAGIC = 777


def fake_mt5():
    """mt5 giả với hằng số thật để getattr(mt5, 'X', default) trả đúng giá trị."""
    return types.SimpleNamespace(
        TRADE_ACTION_DEAL=1, TRADE_ACTION_SLTP=2,
        TRADE_RETCODE_REQUOTE=10004, TRADE_RETCODE_BUSY=10007, TRADE_RETCODE_PRICE_CHANGED=10020,
        TRADE_RETCODE_PRICE_OFF=10021, TRADE_RETCODE_TIMEOUT=10012, TRADE_RETCODE_CONNECTION=10031,
        TRADE_RETCODE_INVALID_FILL=10030, TRADE_RETCODE_DONE=10009, TRADE_RETCODE_DONE_PARTIAL=10010,
        TRADE_RETCODE_PLACED=10008, TRADE_RETCODE_NO_CHANGES=10025, TRADE_RETCODE_MARKET_CLOSED=10017,
        ORDER_FILLING_FOK=0, ORDER_FILLING_IOC=1, ORDER_FILLING_RETURN=2,
        ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1, ORDER_TIME_GTC=0,
        POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1, DEAL_ENTRY_IN=0,
        positions_get=mock.Mock(), last_error=mock.Mock(return_value=(1, "Success")),
        order_send=mock.Mock(), order_check=mock.Mock(return_value=SimpleNamespace(retcode=0, comment="")),
        symbol_info=mock.Mock(return_value=SimpleNamespace(
            digits=2, filling_mode=2, volume_min=0.01, volume_max=100.0, volume_step=0.01, point=0.01)),
        symbol_info_tick=mock.Mock(return_value=SimpleNamespace(ask=2000.3, bid=2000.0)),
        symbol_select=mock.Mock(return_value=True), initialize=mock.Mock(return_value=True),
        history_deals_get=mock.Mock(),
    )


def make_app(**over):
    """KronosDesktopApp không chạy __init__ (không cần Tk), gắn thuộc tính tối thiểu."""
    app = object.__new__(b.KronosDesktopApp)
    app._mt5_lock = threading.RLock()
    app._write_file_log = mock.Mock()
    app.log_error = mock.Mock()
    app.log = mock.Mock()
    app._last_mt5_order_mono = 0.0
    app.__dict__.update(over)
    return app


def pos(ticket, magic=MAGIC, ptype=0, volume=0.01):
    return SimpleNamespace(ticket=ticket, magic=magic, type=ptype, volume=volume, price_open=2000.0, sl=0.0, tp=0.0)


class Base(unittest.TestCase):
    def setUp(self):
        self.m = fake_mt5()
        for p in (mock.patch.object(b, "mt5", self.m), mock.patch.object(b, "MT5_AVAILABLE", True),
                  mock.patch.object(b.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)


# ---------------------------------------------------------------- 1
class TestPositionsGetChecked(Base):
    def test_returns_list_when_positions(self):
        self.m.positions_get.return_value = (pos(1), pos(2))
        r = make_app()._positions_get_checked(symbol=SYM)
        self.assertEqual([p.ticket for p in r], [1, 2])
        self.m.positions_get.assert_called_once_with(symbol=SYM)

    def test_none_with_success_error_is_empty_list(self):
        self.m.positions_get.return_value = None
        self.m.last_error.return_value = (1, "Success")
        self.assertEqual(make_app()._positions_get_checked(symbol=SYM), [])

    def test_none_with_real_error_is_none(self):
        self.m.positions_get.return_value = None
        self.m.last_error.return_value = (-1, "fail")
        app = make_app()
        self.assertIsNone(app._positions_get_checked(symbol=SYM))
        app._write_file_log.assert_called_once()

    def test_exception_is_none(self):
        self.m.positions_get.side_effect = RuntimeError("boom")
        app = make_app()
        self.assertIsNone(app._positions_get_checked(symbol=SYM))
        app._write_file_log.assert_called_once()


# ---------------------------------------------------------------- 2


# ---------------------------------------------------------------- 3


# ---------------------------------------------------------------- 4
class TestSendRetry(Base):
    TIMEOUT = 10012

    def app(self):
        return make_app()

    def new_req(self):
        return {"action": 1, "symbol": SYM, "volume": 0.01, "type": 0, "price": 2000.3, "magic": MAGIC}

    def timeout(self):
        return SimpleNamespace(retcode=self.TIMEOUT, comment="timeout", order=0)

    def test_a_timeout_with_new_position_is_success(self):
        self.m.positions_get.side_effect = [(), (pos(5),)]
        self.m.order_send.return_value = self.timeout()
        ok, res, err = self.app()._send_mt5_order_with_retry(self.new_req(), SYM, "OPEN")
        self.assertTrue(ok)
        self.assertEqual(res.order, 5)
        self.assertNotEqual(res.order, 0)
        self.assertEqual(self.m.order_send.call_count, 1)

    def test_b_timeout_without_new_position_fails_no_resend(self):
        self.m.positions_get.side_effect = [(), ()]
        self.m.order_send.return_value = self.timeout()
        ok, res, err = self.app()._send_mt5_order_with_retry(self.new_req(), SYM, "OPEN")
        self.assertFalse(ok)
        self.assertEqual(self.m.order_send.call_count, 1)

    def test_c_identical_old_position_not_mistaken(self):
        old = pos(7)  # cùng magic/type/volume nhưng đã tồn tại trước khi gửi
        self.m.positions_get.side_effect = [(old,), (pos(7),)]
        self.m.order_send.return_value = self.timeout()
        ok, res, err = self.app()._send_mt5_order_with_retry(self.new_req(), SYM, "OPEN")
        self.assertFalse(ok)
        self.assertEqual(self.m.order_send.call_count, 1)

    def test_d_snapshot_error_then_timeout_fails_no_resend(self):
        self.m.positions_get.side_effect = [None, (pos(5),)]  # snapshot lỗi; nếu có gọi lần 2 sẽ "thấy" lệnh mới
        self.m.last_error.return_value = (-1, "fail")
        self.m.order_send.return_value = self.timeout()
        ok, res, err = self.app()._send_mt5_order_with_retry(self.new_req(), SYM, "OPEN")
        self.assertFalse(ok)
        self.assertEqual(self.m.order_send.call_count, 1)
        self.assertEqual(self.m.positions_get.call_count, 1)  # không dùng kết quả không đáng tin sau timeout

    def close_req(self):
        return {"action": 1, "symbol": SYM, "position": 99, "volume": 0.01, "type": 1, "price": 2000.0, "magic": MAGIC}

    def test_e1_close_empty_list_means_already_closed_no_send(self):
        self.m.positions_get.return_value = ()
        ok, res, err = self.app()._send_mt5_order_with_retry(self.close_req(), SYM, "CLOSE")
        self.assertTrue(ok)
        self.m.order_send.assert_not_called()

    def test_e2_close_mt5_error_still_sends(self):
        self.m.positions_get.return_value = None
        self.m.last_error.return_value = (-1, "fail")
        self.m.order_send.return_value = SimpleNamespace(retcode=10009, comment="done", order=1)
        ok, res, err = self.app()._send_mt5_order_with_retry(self.close_req(), SYM, "CLOSE")
        self.assertTrue(ok)
        self.assertEqual(self.m.order_send.call_count, 1)


# ---------------------------------------------------------------- 5
class TestResolvePositionMagic(Base):
    def deal(self, magic):
        return SimpleNamespace(entry=0, magic=magic)

    def test_manual_magic_zero_is_cached(self):
        self.m.history_deals_get.return_value = [self.deal(0)]
        app = make_app()
        self.assertEqual(app._resolve_position_magic(5), 0)
        self.assertEqual(app._resolve_position_magic(5), 0)
        self.assertEqual(self.m.history_deals_get.call_count, 1)

    def test_mt5_error_returns_none_with_30s_backoff(self):
        self.m.history_deals_get.return_value = None
        app = make_app()
        with mock.patch.object(b.time, "monotonic", return_value=100.0):
            self.assertIsNone(app._resolve_position_magic(5))
        self.assertEqual(self.m.history_deals_get.call_count, 1)
        with mock.patch.object(b.time, "monotonic", return_value=129.0):  # còn trong backoff
            self.assertIsNone(app._resolve_position_magic(5))
        self.assertEqual(self.m.history_deals_get.call_count, 1)
        self.m.history_deals_get.return_value = [self.deal(MAGIC)]
        with mock.patch.object(b.time, "monotonic", return_value=131.0):  # hết backoff
            self.assertEqual(app._resolve_position_magic(5), MAGIC)
        self.assertEqual(self.m.history_deals_get.call_count, 2)

    def test_exception_returns_none_with_backoff(self):
        self.m.history_deals_get.side_effect = RuntimeError("boom")
        app = make_app()
        with mock.patch.object(b.time, "monotonic", return_value=100.0):
            self.assertIsNone(app._resolve_position_magic(5))
            self.assertIsNone(app._resolve_position_magic(5))
        self.assertEqual(self.m.history_deals_get.call_count, 1)

    def test_entry_by_pos_used_without_calling_mt5(self):
        app = make_app()
        self.assertEqual(app._resolve_position_magic(5, {5: self.deal(MAGIC)}), MAGIC)
        self.m.history_deals_get.assert_not_called()


# ---------------------------------------------------------------- 6


# ---------------------------------------------------------------- 7


if __name__ == "__main__":
    unittest.main(verbosity=2)
