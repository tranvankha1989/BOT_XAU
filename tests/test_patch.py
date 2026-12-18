import os
import sys, threading, unittest
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mt5_scalping_bot as b

class TestModify(unittest.TestCase):
    def mk(self, ok):
        s = SimpleNamespace(_mt5_lock=threading.RLock(), _modify_fail_until={}, _modify_fail_log_ts={},
                            log=mock.Mock(), _send_mt5_order_with_retry=mock.Mock(return_value=(ok, None, "err")),
                            _positions_get_checked=lambda **k: [self.pos()])
        return s
    def pos(self): return SimpleNamespace(ticket=7, symbol="XAUUSD", sl=1.0, tp=2.0, type=0)
    def run_(self, s, now):
        with mock.patch.object(b, "mt5") as m, mock.patch.object(b.time, "monotonic", return_value=now):
            m.symbol_info.return_value = SimpleNamespace(digits=2); m.POSITION_TYPE_BUY = 0
            return b.KronosDesktopApp._modify_position_sltp(s, self.pos(), 1.5, 2.5)
    def test_fail_backoff_and_log_limit(self):
        s = self.mk(False)
        self.assertFalse(self.run_(s, 100.0))
        self.assertEqual(s._modify_fail_until[7], 115.0)
        self.assertEqual(s._send_mt5_order_with_retry.call_count, 1)
        self.assertFalse(self.run_(s, 105.0))            # trong thời gian chờ -> không gửi
        self.assertEqual(s._send_mt5_order_with_retry.call_count, 1)
        self.assertEqual(s.log.call_count, 1)
        self.assertFalse(self.run_(s, 116.0))            # hết chờ -> gửi lại, log lại (>=15s)
        self.assertEqual(s._send_mt5_order_with_retry.call_count, 2)
        self.assertEqual(s.log.call_count, 2)
    def test_success_clears(self):
        s = self.mk(True); s._modify_fail_until[7] = 50.0
        self.assertTrue(self.run_(s, 100.0))
        self.assertNotIn(7, s._modify_fail_until)

if __name__ == "__main__":
    unittest.main(verbosity=2)
