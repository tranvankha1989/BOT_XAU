"""Chế độ LỆNH ẢO (người dùng yêu cầu 01/12/2026): bot AI vẫn phân tích và vào lệnh như thường, nhưng lệnh KHÔNG gửi lên MT5;
lệnh chạy trong phần mềm với giá thật của MT5 (SL/TP khớp theo tick thật, dời BE/trailing của bot vẫn chạy), lãi/lỗ và thống kê
tính như lệnh thật nhưng TÁCH RIÊNG (magic ảo riêng).

PaperBroker bọc module MetaTrader5 thật và được gắn thay biến `mt5` của mt5_scalping_bot (chỉ trong app thật, không trong replay):
- Lệnh MỞ có magic thuộc `paper_magics` -> lệnh ảo. Lệnh đóng / sửa SL-TP có `position` là ticket ảo -> xử lý ảo.
- MỌI lệnh khác (copy kèo, lệnh tay, bot khi tắt chế độ ảo) chuyển thẳng sang MT5 thật, không đổi gì.
- positions_get / history_deals_get / history_orders_get: kết quả MT5 thật + lệnh ảo.
- (08/12/2026) Lệnh CHỜ ảo: TRADE_ACTION_PENDING có magic thuộc `paper_magics` -> lệnh chờ ảo (BUY/SELL STOP, BUY/SELL LIMIT),
  orders_get = lệnh chờ thật + ảo, TRADE_ACTION_REMOVE với order là ticket ảo -> hủy ảo; process() khớp lệnh chờ theo tick thật,
  lệnh khớp thành lệnh ảo đang chạy có ticket = ticket lệnh chờ (như MT5).
- Mọi hàm khác (giá, nến, symbol_info, hằng số...) chuyển thẳng sang MT5 thật.
Ticket ảo >= TICKET_BASE (rất lớn, không trùng ticket thật). Lệnh ảo lưu ra file JSON để mở lại app vẫn còn.
Không gọi Tk; mọi trạng thái giữ bằng RLock riêng.
"""
import json
import os
import threading
import types

TICKET_BASE = 900_000_000_000


def is_paper_ticket(ticket) -> bool:
    try:
        return int(ticket) >= TICKET_BASE
    except (TypeError, ValueError):
        return False


def _ns(d: dict):
    return types.SimpleNamespace(**d)


class PaperBroker:
    DONE = 10009
    INVALID_STOPS = 10016
    POSITION_CLOSED = 10036
    MARKET_CLOSED = 10018
    INVALID_REQUEST = 10013
    INVALID_PRICE = 10015

    def __init__(self, real, store_path: str = None):
        self._real = real
        self._store = store_path
        self._lk = threading.RLock()
        self.paper_magics = set()
        self.positions = []
        self.deals = []
        self.orders = []
        self.pending = []
        self._next = TICKET_BASE
        self._last_ms = {}
        self._csize = {}
        self._load()

    # Mọi thứ không định nghĩa ở đây -> MT5 thật (hằng số, giá, nến, account_info, orders_get...)
    def __getattr__(self, name):
        return getattr(self.__dict__["_real"], name)

    # ── lưu / nạp ──
    def _load(self):
        p = self._store
        if not p or not os.path.exists(p):
            return
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.positions[:] = [_ns(x) for x in data.get("positions", [])]
            self.deals[:] = [_ns(x) for x in data.get("deals", [])]
            self.orders[:] = [_ns(x) for x in data.get("orders", [])]
            self.pending[:] = [_ns(x) for x in data.get("pending", [])]
            self.__dict__["_next"] = max(int(data.get("next", TICKET_BASE)), TICKET_BASE)
        except Exception:
            pass

    def _save(self):
        p = self._store
        if not p:
            return
        try:
            data = {"next": self._next, "positions": [vars(x) for x in self.positions],
                    "deals": [vars(x) for x in self.deals[-5000:]], "orders": [vars(x) for x in self.orders[-5000:]],
                    "pending": [vars(x) for x in self.pending]}
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, p)
        except Exception:
            pass

    # ── tiện ích ──
    def _new_id(self) -> int:
        self.__dict__["_next"] = int(self._next) + 1
        return int(self._next)

    def _c(self, name, default):
        return getattr(self._real, name, default)

    def _contract(self, symbol: str) -> float:
        cs = self._csize.get(symbol)
        if cs:
            return cs
        try:
            info = self._real.symbol_info(symbol)
            cs = float(getattr(info, "trade_contract_size", 0.0) or 0.0)
        except Exception:
            cs = 0.0
        if cs <= 0:
            cs = 1.0 if "BTC" in str(symbol).upper() else 100.0
        else:
            self._csize[symbol] = cs
        return cs

    def _profit(self, ptype: int, vol: float, p_open: float, p_close: float, symbol: str) -> float:
        buy = (ptype == self._c("POSITION_TYPE_BUY", 0))
        d = (p_close - p_open) if buy else (p_open - p_close)
        return round(d * float(vol) * self._contract(symbol), 2)

    def _tick(self, symbol: str):
        try:
            t = self._real.symbol_info_tick(symbol)
            if t is not None and float(t.bid) > 0 and float(t.ask) > 0:
                return t
        except Exception:
            pass
        return None

    def _result(self, retcode, comment, req=None, **kw):
        return types.SimpleNamespace(retcode=retcode, comment=comment, order=kw.get("order", 0), deal=kw.get("deal", 0),
                                     price=kw.get("price", 0.0), volume=kw.get("volume", 0.0), bid=kw.get("bid", 0.0),
                                     ask=kw.get("ask", 0.0), request_id=0, retcode_external=0, request=req)

    def is_virtual_request(self, req: dict) -> bool:
        if not isinstance(req, dict):
            return False
        pos = req.get("position")
        if pos:
            return is_paper_ticket(pos)
        try:
            if req.get("action") in (self._c("TRADE_ACTION_REMOVE", 8), self._c("TRADE_ACTION_MODIFY", 7)):
                return is_paper_ticket(req.get("order"))
            return (req.get("action") in (self._c("TRADE_ACTION_DEAL", 1), self._c("TRADE_ACTION_PENDING", 5))
                    and int(req.get("magic", 0) or 0) in self.paper_magics)
        except (TypeError, ValueError):
            return False

    def has_open(self) -> bool:
        return bool(self.positions or self.pending)

    # ── API MT5 ──
    def order_check(self, request):
        if self.is_virtual_request(request):
            return types.SimpleNamespace(retcode=0, comment="Done (lệnh ảo)", balance=0.0, equity=0.0, profit=0.0,
                                         margin=0.0, margin_free=0.0, margin_level=0.0, request=request)
        return self._real.order_check(request)

    def order_send(self, req):
        if not self.is_virtual_request(req):
            return self._real.order_send(req)
        with self._lk:
            return self._virtual_send(dict(req))

    def _virtual_send(self, req: dict):
        act = req.get("action")
        if act == self._c("TRADE_ACTION_REMOVE", 8):
            o = next((x for x in self.pending if int(x.ticket) == int(req.get("order", 0) or 0)), None)
            if o is None:
                return self._result(self.INVALID_REQUEST, "Order doesn't exist (lệnh ảo)", req)
            t = self._tick(o.symbol)
            ms = int(getattr(t, "time_msc", 0) or int(t.time) * 1000) if t is not None else int(o.time_setup_msc)
            self.pending.remove(o)
            self.__dict__["_last_ms"].pop(o.ticket, None)
            o.state, o.time_done, o.time_done_msc = self._c("ORDER_STATE_CANCELED", 2), ms // 1000, ms
            self.orders.append(o)
            self._save()
            return self._result(self.DONE, "Request executed (lệnh ảo)", req, order=o.ticket)
        if act == self._c("TRADE_ACTION_MODIFY", 7):
            o = next((x for x in self.pending if int(x.ticket) == int(req.get("order", 0) or 0)), None)
            if o is None:
                return self._result(self.INVALID_REQUEST, "Order doesn't exist (lệnh ảo)", req)
            t = self._tick(o.symbol)
            if t is None:
                return self._result(self.MARKET_CLOSED, "Market closed (lệnh ảo: không có giá)", req)
            bid, ask = float(t.bid), float(t.ask)
            buy, is_stop = self._pend_kind(o.type) or (True, True)
            price = float(req.get("price", o.price_open) or 0.0)
            ok_side = (price > ask if is_stop else price < ask) if buy else (price < bid if is_stop else price > bid)
            if price <= 0 or not ok_side:
                return self._result(self.INVALID_PRICE, "Invalid price (lệnh ảo)", req)
            sl = float(req.get("sl", o.sl) or 0.0) if "sl" in req else float(o.sl or 0.0)
            tp = float(req.get("tp", o.tp) or 0.0) if "tp" in req else float(o.tp or 0.0)
            ptype = self._c("POSITION_TYPE_BUY", 0) if buy else self._c("POSITION_TYPE_SELL", 1)
            if not self._stops_ok(ptype, sl, tp, price, price):
                return self._result(self.INVALID_STOPS, "Invalid stops (lệnh ảo)", req)
            o.price_open, o.sl, o.tp = price, sl, tp
            self._save()
            return self._result(self.DONE, "Request executed (lệnh ảo)", req, order=o.ticket, price=price,
                                volume=float(o.volume_initial), bid=bid, ask=ask)
        if act == self._c("TRADE_ACTION_PENDING", 5):
            return self._virtual_pending(req)
        pos_t = req.get("position")
        if pos_t:
            pos = next((p for p in self.positions if int(p.ticket) == int(pos_t)), None)
            if pos is None:
                return self._result(self.POSITION_CLOSED, "Position doesn't exist (lệnh ảo)", req)
            tick = self._tick(pos.symbol)
            if tick is None:
                return self._result(self.MARKET_CLOSED, "Market closed (lệnh ảo: không có giá)", req)
            bid, ask = float(tick.bid), float(tick.ask)
            if act == self._c("TRADE_ACTION_SLTP", 6):
                sl, tp = float(req.get("sl", 0.0) or 0.0), float(req.get("tp", 0.0) or 0.0)
                if not self._stops_ok(pos.type, sl, tp, bid, ask):
                    return self._result(self.INVALID_STOPS, "Invalid stops (lệnh ảo)", req)
                pos.sl, pos.tp, pos.time_update = sl, tp, int(tick.time)
                self._save()
                return self._result(self.DONE, "Request executed (lệnh ảo)", req, order=self._new_id())
            if act != self._c("TRADE_ACTION_DEAL", 1):
                return self._result(self.INVALID_REQUEST, "Invalid request (lệnh ảo)", req)
            buy = (pos.type == self._c("POSITION_TYPE_BUY", 0))
            px = bid if buy else ask
            vol = min(float(req.get("volume", pos.volume) or pos.volume), float(pos.volume))
            deal = self._close(pos, px, int(getattr(tick, "time_msc", 0) or int(tick.time) * 1000), "bot", vol,
                               comment=req.get("comment"))
            self._save()
            return self._result(self.DONE, "Request executed (lệnh ảo)", req, order=deal.order, deal=deal.ticket,
                                price=px, volume=vol, bid=bid, ask=ask)
        symbol = str(req.get("symbol", ""))
        tick = self._tick(symbol)
        if tick is None:
            return self._result(self.MARKET_CLOSED, "Market closed (lệnh ảo: không có giá)", req)
        bid, ask = float(tick.bid), float(tick.ask)
        buy = (req.get("type") == self._c("ORDER_TYPE_BUY", 0))
        ptype = self._c("POSITION_TYPE_BUY", 0) if buy else self._c("POSITION_TYPE_SELL", 1)
        px = ask if buy else bid
        sl, tp = float(req.get("sl", 0.0) or 0.0), float(req.get("tp", 0.0) or 0.0)
        if not self._stops_ok(ptype, sl, tp, bid, ask):
            return self._result(self.INVALID_STOPS, "Invalid stops (lệnh ảo)", req)
        vol = float(req.get("volume", 0.0) or 0.0)
        ms = int(getattr(tick, "time_msc", 0) or int(tick.time) * 1000)
        oid = self._new_id()
        magic = int(req.get("magic", 0) or 0)
        comment = str(req.get("comment", "") or "")
        pos = types.SimpleNamespace(
            ticket=oid, identifier=oid, time=ms // 1000, time_msc=ms, time_update=ms // 1000, type=ptype, magic=magic,
            reason=self._c("DEAL_REASON_EXPERT", 3), volume=vol, price_open=px, sl=sl, tp=tp, price_current=px, swap=0.0,
            profit=0.0, symbol=symbol, comment=comment, external_id="paper")
        self.positions.append(pos)
        did = self._new_id()
        self.deals.append(self._deal(did, oid, ms, 0 if buy else 1, self._c("DEAL_ENTRY_IN", 0), magic, oid,
                                     self._c("DEAL_REASON_EXPERT", 3), vol, px, 0.0, symbol, comment))
        self.orders.append(self._order(oid, ms, req.get("type"), magic, oid, vol, px, sl, tp, symbol, comment))
        self.__dict__["_last_ms"][oid] = ms
        self._save()
        return self._result(self.DONE, "Request executed (lệnh ảo)", req, order=oid, deal=did, price=px, volume=vol,
                            bid=bid, ask=ask)

    def _pend_kind(self, otype):
        """(mua?, lệnh STOP?) theo kiểu lệnh chờ; None nếu không phải BUY/SELL STOP/LIMIT."""
        kinds = {self._c("ORDER_TYPE_BUY_LIMIT", 2): (True, False), self._c("ORDER_TYPE_SELL_LIMIT", 3): (False, False),
                 self._c("ORDER_TYPE_BUY_STOP", 4): (True, True), self._c("ORDER_TYPE_SELL_STOP", 5): (False, True)}
        return kinds.get(otype)

    def _virtual_pending(self, req: dict):
        symbol = str(req.get("symbol", ""))
        kind = self._pend_kind(req.get("type"))
        if kind is None:
            return self._result(self.INVALID_REQUEST, "Invalid order type (lệnh ảo)", req)
        tick = self._tick(symbol)
        if tick is None:
            return self._result(self.MARKET_CLOSED, "Market closed (lệnh ảo: không có giá)", req)
        bid, ask = float(tick.bid), float(tick.ask)
        buy, is_stop = kind
        price = float(req.get("price", 0.0) or 0.0)
        ok_side = (price > ask if is_stop else price < ask) if buy else (price < bid if is_stop else price > bid)
        if price <= 0 or not ok_side:
            return self._result(self.INVALID_PRICE, "Invalid price (lệnh ảo)", req)
        sl, tp = float(req.get("sl", 0.0) or 0.0), float(req.get("tp", 0.0) or 0.0)
        ptype = self._c("POSITION_TYPE_BUY", 0) if buy else self._c("POSITION_TYPE_SELL", 1)
        if not self._stops_ok(ptype, sl, tp, price, price):
            return self._result(self.INVALID_STOPS, "Invalid stops (lệnh ảo)", req)
        ms = int(getattr(tick, "time_msc", 0) or int(tick.time) * 1000)
        oid = self._new_id()
        vol = float(req.get("volume", 0.0) or 0.0)
        o = self._order(oid, ms, req.get("type"), int(req.get("magic", 0) or 0), 0, vol, price, sl, tp, symbol,
                        str(req.get("comment", "") or ""))
        o.state, o.time_done, o.time_done_msc, o.volume_current, o.price_current = self._c("ORDER_STATE_PLACED", 1), 0, 0, vol, bid
        self.pending.append(o)
        self.__dict__["_last_ms"][oid] = ms
        self._save()
        return self._result(self.DONE, "Request executed (lệnh ảo)", req, order=oid, price=price, volume=vol, bid=bid, ask=ask)

    def _fill_pending(self, o, ms: int, bid: float, ask: float) -> float:
        """Lệnh chờ ảo khớp: thành lệnh ảo đang chạy, ticket = ticket lệnh chờ. Lệnh STOP nhảy giá thì khớp giá xấu hơn."""
        buy, is_stop = self._pend_kind(o.type)
        price = float(o.price_open)
        px = (max(price, ask) if buy else min(price, bid)) if is_stop else price
        ptype = self._c("POSITION_TYPE_BUY", 0) if buy else self._c("POSITION_TYPE_SELL", 1)
        pos = types.SimpleNamespace(
            ticket=o.ticket, identifier=o.ticket, time=ms // 1000, time_msc=ms, time_update=ms // 1000, type=ptype,
            magic=o.magic, reason=self._c("DEAL_REASON_EXPERT", 3), volume=float(o.volume_initial), price_open=px,
            sl=float(o.sl or 0.0), tp=float(o.tp or 0.0), price_current=px, swap=0.0, profit=0.0, symbol=o.symbol,
            comment=o.comment, external_id="paper")
        self.positions.append(pos)
        self.deals.append(self._deal(self._new_id(), o.ticket, ms, 0 if buy else 1, self._c("DEAL_ENTRY_IN", 0), o.magic,
                                     o.ticket, self._c("DEAL_REASON_EXPERT", 3), pos.volume, px, 0.0, o.symbol, o.comment))
        self.pending.remove(o)
        o.state, o.time_done, o.time_done_msc = self._c("ORDER_STATE_FILLED", 4), ms // 1000, ms
        o.position_id, o.volume_current, o.price_current = o.ticket, 0.0, px
        self.orders.append(o)
        self.__dict__["_last_ms"][o.ticket] = ms
        return px

    def orders_get(self, *args, **kw):
        tk = kw.get("ticket")
        if tk is not None and is_paper_ticket(tk):
            with self._lk:
                return tuple(o for o in self.pending if int(o.ticket) == int(tk))
        real = self._real.orders_get(*args, **kw)
        with self._lk:
            if not self.pending or tk is not None or kw.get("group") is not None:
                return real
            if real is None:
                err = self._real.last_error()
                if not (isinstance(err, (tuple, list)) and err and err[0] == 1):
                    return None
                real = ()
            sym = kw.get("symbol")
            return tuple(real) + tuple(o for o in self.pending if sym is None or o.symbol == sym)

    def _stops_ok(self, ptype, sl, tp, bid, ask) -> bool:
        if ptype == self._c("POSITION_TYPE_BUY", 0):
            return (sl == 0 or sl < bid) and (tp == 0 or tp > bid)
        return (sl == 0 or sl > ask) and (tp == 0 or tp < ask)

    def _deal(self, did, oid, ms, dtype, entry, magic, pid, reason, vol, px, profit, sym, comment):
        return types.SimpleNamespace(ticket=did, order=oid, time=ms // 1000, time_msc=ms, type=dtype, entry=entry, magic=magic,
                                     position_id=pid, reason=reason, volume=vol, price=px, commission=0.0, swap=0.0,
                                     profit=profit, fee=0.0, symbol=sym, comment=comment, external_id="paper")

    def _order(self, oid, ms, otype, magic, pid, vol, px, sl, tp, sym, comment):
        return types.SimpleNamespace(ticket=oid, time_setup=ms // 1000, time_setup_msc=ms, time_done=ms // 1000,
                                     time_done_msc=ms, type=otype, state=4, magic=magic, position_id=pid,
                                     volume_initial=vol, volume_current=0.0, price_open=px, sl=sl, tp=tp,
                                     price_current=px, symbol=sym, comment=comment,
                                     reason=self._c("DEAL_REASON_EXPERT", 3), external_id="paper")

    def _close(self, pos, px, ms, how, vol, comment=None):
        buy = (pos.type == self._c("POSITION_TYPE_BUY", 0))
        profit = self._profit(pos.type, vol, pos.price_open, px, pos.symbol)
        oid, did = self._new_id(), self._new_id()
        if how == "sl":
            reason, d_cmt = self._c("DEAL_REASON_SL", 4), f"[sl {px:.2f}]"
        elif how == "tp":
            reason, d_cmt = self._c("DEAL_REASON_TP", 5), f"[tp {px:.2f}]"
        else:
            reason, d_cmt = self._c("DEAL_REASON_EXPERT", 3), (comment or pos.comment)
        deal = self._deal(did, oid, ms, 1 if buy else 0, self._c("DEAL_ENTRY_OUT", 1), pos.magic, pos.ticket, reason, vol,
                          px, profit, pos.symbol, d_cmt)
        self.deals.append(deal)
        self.orders.append(self._order(oid, ms, 1 if buy else 0, pos.magic, pos.ticket, vol, px, 0.0, 0.0, pos.symbol,
                                       pos.comment))
        if vol >= float(pos.volume) - 1e-9:
            self.positions.remove(pos)
            self.__dict__["_last_ms"].pop(pos.ticket, None)
        else:
            pos.volume = round(float(pos.volume) - vol, 8)
        return deal

    def _mark(self, pos):
        t = self._tick(pos.symbol)
        if t is None:
            return
        buy = (pos.type == self._c("POSITION_TYPE_BUY", 0))
        pos.price_current = float(t.bid) if buy else float(t.ask)
        pos.profit = self._profit(pos.type, pos.volume, pos.price_open, pos.price_current, pos.symbol)

    def positions_get(self, *args, **kw):
        ticket = kw.get("ticket")
        if ticket is not None and is_paper_ticket(ticket):
            with self._lk:
                res = [p for p in self.positions if int(p.ticket) == int(ticket)]
                for p in res:
                    self._mark(p)
                return tuple(res)
        real = self._real.positions_get(*args, **kw)
        with self._lk:
            if not self.positions or ticket is not None:
                return real
            if real is None:
                err = self._real.last_error()
                if not (isinstance(err, (tuple, list)) and err and err[0] == 1):
                    return None  # lỗi đọc MT5 thật: giữ nguyên ý nghĩa None như cũ
                real = ()
            sym = kw.get("symbol")
            mine = [p for p in self.positions if sym is None or p.symbol == sym]
            if kw.get("group") is not None:
                mine = []
            for p in mine:
                self._mark(p)
            return tuple(real) + tuple(mine)

    def _range_filter(self, items, args, tkey):
        if len(args) >= 2:
            try:
                t0 = _to_ts(args[0]) - 12 * 3600
                t1 = _to_ts(args[1]) + 12 * 3600
                return [x for x in items if t0 <= int(getattr(x, tkey, 0)) <= t1]
            except Exception:
                return list(items)
        return list(items)

    def history_deals_get(self, *args, **kw):
        pid = kw.get("position")
        if pid is not None and is_paper_ticket(pid):
            with self._lk:
                return tuple(d for d in self.deals if int(d.position_id) == int(pid))
        tk = kw.get("ticket")
        if tk is not None and is_paper_ticket(tk):
            with self._lk:
                return tuple(d for d in self.deals if int(d.ticket) == int(tk))
        real = self._real.history_deals_get(*args, **kw)
        if pid is not None or tk is not None or kw.get("group") is not None:
            return real
        with self._lk:
            mine = self._range_filter(self.deals, args, "time")
        if not mine:
            return real
        if real is None:
            err = self._real.last_error()
            if not (isinstance(err, (tuple, list)) and err and err[0] == 1):
                return None
            real = ()
        return tuple(real) + tuple(mine)

    def history_orders_get(self, *args, **kw):
        pid = kw.get("position")
        if pid is not None and is_paper_ticket(pid):
            with self._lk:
                return tuple(o for o in self.orders if int(o.position_id) == int(pid))
        tk = kw.get("ticket")
        if tk is not None and is_paper_ticket(tk):
            with self._lk:
                return tuple(o for o in self.orders if int(o.ticket) == int(tk))
        real = self._real.history_orders_get(*args, **kw)
        if pid is not None or tk is not None or kw.get("group") is not None:
            return real
        with self._lk:
            mine = self._range_filter(self.orders, args, "time_setup")
        if not mine:
            return real
        if real is None:
            err = self._real.last_error()
            if not (isinstance(err, (tuple, list)) and err and err[0] == 1):
                return None
            real = ()
        return tuple(real) + tuple(mine)

    # ── khớp SL/TP phía "sàn" (gọi mỗi giây từ vòng tick của app) ──
    def process(self) -> list:
        """Duyệt tick thật từ lần xét trước tới nay cho mọi lệnh ảo: chạm SL/TP thì đóng ở giá tick chạm
        (BUY xét Bid, SELL xét Ask). Trả danh sách (ticket, 'sl'/'tp', giá, lãi) vừa đóng."""
        closed = []
        with self._lk:
            # Lệnh chờ ảo (08/12/2026): duyệt tick thật, chạm giá thì khớp -> ('fill', giá khớp)
            for o in list(self.pending):
                last = int(self._last_ms.get(o.ticket, o.time_setup_msc))
                try:
                    ticks = self._real.copy_ticks_from(o.symbol, max(0, last // 1000), 20000, self._c("COPY_TICKS_ALL", -1))
                except Exception:
                    ticks = None
                seq = []
                try:
                    for tk in (ticks if ticks is not None else []):
                        ms = int(tk["time_msc"])
                        if ms > last and float(tk["bid"]) > 0 and float(tk["ask"]) > 0:
                            seq.append((ms, float(tk["bid"]), float(tk["ask"])))
                except Exception:
                    seq = []
                if not seq:
                    t = self._tick(o.symbol)
                    if t is not None:
                        ms = int(getattr(t, "time_msc", 0) or int(t.time) * 1000)
                        if ms > last:
                            seq = [(ms, float(t.bid), float(t.ask))]
                buy, is_stop = self._pend_kind(o.type) or (True, True)
                price = float(o.price_open)
                hit = None
                for ms, bid, ask in seq:
                    if (buy and ((ask >= price) if is_stop else (ask <= price))) or \
                            ((not buy) and ((bid <= price) if is_stop else (bid >= price))):
                        hit = (ms, bid, ask)
                        break
                if hit is not None:
                    px = self._fill_pending(o, *hit)
                    closed.append((int(o.ticket), "fill", px, 0.0))
                elif seq:
                    self.__dict__["_last_ms"][o.ticket] = seq[-1][0]
            if closed:
                self._save()
            if not self.positions:
                return closed
            for pos in list(self.positions):
                if not (float(pos.sl or 0) > 0 or float(pos.tp or 0) > 0):
                    self.__dict__["_last_ms"][pos.ticket] = self._now_ms(pos.symbol, pos)
                    continue
                last = int(self._last_ms.get(pos.ticket, pos.time_msc))
                ticks = None
                try:
                    ticks = self._real.copy_ticks_from(pos.symbol, max(0, last // 1000), 20000,
                                                       self._c("COPY_TICKS_ALL", -1))
                except Exception:
                    ticks = None
                seq = []
                if ticks is not None and len(ticks) > 0:
                    try:
                        for tk in ticks:
                            ms = int(tk["time_msc"])
                            if ms > last and float(tk["bid"]) > 0 and float(tk["ask"]) > 0:
                                seq.append((ms, float(tk["bid"]), float(tk["ask"])))
                    except Exception:
                        seq = []
                if not seq:
                    t = self._tick(pos.symbol)
                    if t is not None:
                        ms = int(getattr(t, "time_msc", 0) or int(t.time) * 1000)
                        if ms >= last:
                            seq = [(ms, float(t.bid), float(t.ask))]
                buy = (pos.type == self._c("POSITION_TYPE_BUY", 0))
                hit = None
                for ms, bid, ask in seq:
                    px = bid if buy else ask
                    sl, tp = float(pos.sl or 0.0), float(pos.tp or 0.0)
                    if sl > 0 and ((buy and px <= sl) or ((not buy) and px >= sl)):
                        hit = ("sl", px, ms)
                        break
                    if tp > 0 and ((buy and px >= tp) or ((not buy) and px <= tp)):
                        hit = ("tp", px, ms)
                        break
                if seq:
                    self.__dict__["_last_ms"][pos.ticket] = seq[-1][0]
                if hit is not None:
                    how, px, ms = hit
                    deal = self._close(pos, px, ms, how, float(pos.volume))
                    closed.append((int(pos.ticket), how, px, float(deal.profit)))
            if any(c[1] != "fill" for c in closed):
                self._save()
        return closed

    def _now_ms(self, symbol, pos):
        t = self._tick(symbol)
        if t is None:
            return int(self._last_ms.get(pos.ticket, pos.time_msc))
        return int(getattr(t, "time_msc", 0) or int(t.time) * 1000)


def _to_ts(x) -> float:
    if hasattr(x, "timestamp"):
        return float(x.timestamp())
    return float(x)
