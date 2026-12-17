//+------------------------------------------------------------------+
//| KronosSieuScalp.mq5                                              |
//| Sieu Scalp 2 dau (16/12/2026):                                   |
//| - Luon kep 1 BUY STOP (Ask + khoang cach) + 1 SELL STOP           |
//|   (Bid - khoang cach) quanh gia.                                 |
//| - Keo lenh cho 1 chieu bam gia: gia giam keo BUY STOP xuong,      |
//|   gia tang keo SELL STOP len (hoac chi khi nen M1 dong: do keo    |
//|   BUY, xanh keo SELL).                                           |
//| - 1 ben khop -> huy ngay ben kia. SL sat, truot SL bam gia        |
//|   tung tick. Dong lenh xong nghi vai giay roi dat cap moi.        |
//| Chi dung lenh co dung Magic Number + dung ma cua bieu do.         |
//| InpReverse = true (16/12/2026): danh DAO CHIEU, SELL LIMIT tren   |
//|   (Bid + khoang cach) + BUY LIMIT duoi (Ask - khoang cach);       |
//|   SL lenh = InpTP, TP lenh = InpSL (2 o doi vai); khong truot SL, |
//|   lenh am tu InpTrail -> truot TP cach InpTrail de giam lo.       |
//| v1.16 (17/12/2026, kieu thuan): InpTrailFromTP = chi truot SL sau |
//|   khi gia cham moc TP (TP khong dat len san, moc ghi o comment);  |
//|   InpLossTP > 0 = lenh am tu muc nay thi truot TP de giam lo.     |
//| v1.17 (17/12/2026): InpWaitBar = dong lenh xong cho het nen M1    |
//|   moi dat cap moi; InpSlipGuard = lenh khop truot xau hon gia     |
//|   lenh cho qua InpSlipMax -> SL tinh lai tu gia khop, gia da qua  |
//|   muc do thi cat ngay, co lai thi SL ve gia khop roi truot thuong.|
//| v1.18 (17/12/2026): sua SL bi tu choi vi gia vua chay qua -> gui  |
//|   lai sau 50ms theo gia moi (toi da 5 lan lien), timer 50ms.      |
//+------------------------------------------------------------------+
#property copyright "Kronos"
#property version   "1.18"
#property description "Sieu Scalp 2 dau: BUY STOP + SELL STOP (hoac dao chieu SELL LIMIT + BUY LIMIT) bam gia, truot SL tung tick."

#include <Trade\Trade.mqh>

input long   InpMagic         = 20261216; // Magic Number (khac 0 va khac Magic cua app Kronos)
input double InpLot           = 0.01;     // Lot moi lenh
input double InpDist          = 1.5;      // Khoang cach lenh cho tu gia (gia)
input double InpPendStep      = 0.0;      // Buoc keo lenh cho (gia, 0 = keo theo tung tick)
input double InpSL            = 0.55;     // SL ban dau tinh tu gia khop (gia); dao chieu = TP (0 = khong TP)
input double InpTrail         = 0.35;     // Truot SL bam gia (gia, 0 = tat); dao chieu = truot TP khi lenh am tu muc nay
input bool   InpReverse       = false;    // Danh dao chieu: SELL LIMIT tren + BUY LIMIT duoi (SL = InpTP, TP = InpSL)
input bool   InpTrailBESpread = false;    // Chi truot SL khi SL moi da qua Entry + spread
input bool   InpTrailFromTP   = false;    // Kieu thuan: chi truot SL sau khi gia cham moc TP (TP khong dat len san)
input double InpLossTP        = 0.0;      // Kieu thuan: lenh am tu muc nay thi truot TP cach muc nay de giam lo (gia, 0 = tat)
input bool   InpBarReset      = false;    // Moi nen M1 dong ma cap cho chua khop: huy ca cap va dat lai quanh gia hien tai
input bool   InpRecover       = false;    // Go von: so lo trong ngay con lo thi cap moi dat TP = InpRecoverPct % TP cai dat
input double InpRecoverPct    = 50.0;     // TP khi dang go von (% TP cai dat, 1-99)
input bool   InpWaitBar       = false;    // Dong lenh xong cho het nen M1 dang chay moi dat cap moi
input bool   InpSlipGuard     = false;    // Lenh khop truot gia: SL tinh lai tu gia khop, co lai thi SL ve gia khop
input double InpSlipMax       = 0.5;      // Truot Entry toi da (gia) truoc khi xu ly lenh truot (Vang 0.5 = 5 pip)
input bool   InpPendByCandle  = false;    // Keo lenh cho theo mau nen M1 (do keo lenh tren xuong, xanh keo lenh duoi len)
input double InpTP            = 15.0;     // TP an toan dat san (gia, 0 = khong dat); dao chieu = SL (phai > 0)
input int    InpCooldownSec   = 3;        // Nghi sau khi dong lenh (giay)
input double InpMaxSpread     = 0.5;      // Spread toi da de dat cap moi (gia, 0 = khong loc)
input bool   InpAvoidRollover = true;     // Khong dat cap moi trong 2 giay quanh luc doi nen M1
input int    InpDeviation     = 30;       // Do truot gia cho phep khi dong lenh (point)

CTrade   trade;
bool     g_had_pos       = false;
ulong    g_last_close_ms = 0;
ulong    g_place_retry_ms = 0;
ulong    g_mod_block_ms  = 0;
datetime g_last_bar      = 0;
string   g_status        = "";
ulong    g_halt_ms       = 0;        // san tat giao dich tu dong -> ngung gui lenh toi moc nay
ulong    g_del_block_ms  = 0;        // huy lenh cho bi tu choi -> cho moc nay moi huy lai
ulong    g_pmod_block_ms = 0;
int      g_quick_fail    = 0;        // so lan lien sua SL bi tu choi vi gia vua chay qua (v1.18)
datetime g_wait_until    = 0;        // InpWaitBar: chua dat cap moi truoc moc nay (gio san)
ulong    g_slip_t        = 0;        // InpSlipGuard: lenh da tra gia lenh cho
double   g_slip_pend     = 0.0;
datetime g_pair_bar      = 0;        // nen M1 da dong luc thay cap cho (cho InpBarReset)        // keo lenh cho bi tu choi -> cho moc nay moi keo lai

// Sau moi lan gui lenh bi tu choi: san tat giao dich tu dong / qua nhieu yeu cau -> nghi 60 giay
void NoteFail()
  {
   uint rc = trade.ResultRetcode();
   if(rc == TRADE_RETCODE_SERVER_DISABLES_AT || rc == TRADE_RETCODE_CLIENT_DISABLES_AT || rc == TRADE_RETCODE_TOO_MANY_REQUESTS)
     {
      if(GetTickCount64() >= g_halt_ms)
         Print("San tu choi lenh (", rc, " ", trade.ResultRetcodeDescription(), "): tam ngung gui lenh 60 giay");
      g_halt_ms = GetTickCount64() + 60000;
     }
  }

//--- tien ich gia -----------------------------------------------------
double Pt()
  {
   return SymbolInfoDouble(_Symbol, SYMBOL_POINT);
  }

double TickSz()
  {
   double t = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   return (t > 0.0) ? t : Pt();
  }

double Norm(double p)
  {
   double ts = TickSz();
   return NormalizeDouble(MathRound(p / ts) * ts, _Digits);
  }

double StopGap()
  {
   long st = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL);
   long fz = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_FREEZE_LEVEL);
   return MathMax((double)MathMax(st, fz) * Pt(), Pt());
  }

double NormLot(double lot)
  {
   double mn = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double mx = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double st = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(st <= 0.0)
      st = 0.01;
   lot = MathFloor(lot / st + 1e-9) * st;
   return MathMax(mn, MathMin(mx, NormalizeDouble(lot, 2)));
  }

double SlDist()
  {
   return InpReverse ? InpTP : InpSL;
  }

double TpDist()
  {
   return InpReverse ? InpSL : InpTP;
  }

// Chi truot SL sau khi gia cham moc TP (v1.16): chi kieu thuan, can InpTrail > 0 va InpTP > 0
bool TpMarkOn()
  {
   return (!InpReverse && InpTrailFromTP && InpTrail > 0.0 && InpTP > 0.0);
  }

// Moc TP cua lenh: doc tu comment "KR_EA_SS T<gia>" (TP da ha khi go von), khong co thi dung InpTP
double TpMarkOf()
  {
   string c = PositionGetString(POSITION_COMMENT);
   int k = StringFind(c, " T");
   if(k >= 0)
     {
      double v = StringToDouble(StringSubstr(c, k + 2));
      if(v > 0.0)
         return v;
     }
   return InpTP;
  }

// Gia lenh cho da khop thanh lenh nay (lenh mo = ticket lenh cho, POSITION_IDENTIFIER); 0 = khong doc duoc
double PendPxOf(ulong t)
  {
   if(t == g_slip_t)
      return g_slip_pend;
   ulong oid = (ulong)PositionGetInteger(POSITION_IDENTIFIER);
   double px = 0.0;
   if(oid > 0 && HistoryOrderSelect(oid))
      px = HistoryOrderGetDouble(oid, ORDER_PRICE_OPEN);
   g_slip_t = t;
   g_slip_pend = px;
   return px;
  }

// Gio san cua lan dong lenh EA gan nhat tren ma nay trong 1 gio qua (0 = khong co)
datetime LastCloseTime()
  {
   datetime now = TimeCurrent();
   if(!HistorySelect(now - 3600, now + 60))
      return 0;
   int total = HistoryDealsTotal();
   ulong mine[];
   int nm = 0;
   for(int i = 0; i < total; i++)
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0 || HistoryDealGetInteger(d, DEAL_ENTRY) != DEAL_ENTRY_IN)
         continue;
      if(HistoryDealGetInteger(d, DEAL_MAGIC) != InpMagic || HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol)
         continue;
      ArrayResize(mine, nm + 1);
      mine[nm++] = (ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID);
     }
   datetime last = 0;
   for(int i = 0; i < total; i++)
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0 || HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol)
         continue;
      long en = HistoryDealGetInteger(d, DEAL_ENTRY);
      if(en != DEAL_ENTRY_OUT && en != DEAL_ENTRY_OUT_BY && en != DEAL_ENTRY_INOUT)
         continue;
      bool own = (HistoryDealGetInteger(d, DEAL_MAGIC) == InpMagic);
      ulong pid = (ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID);
      for(int k = 0; k < nm && !own; k++)
         if(mine[k] == pid)
            own = true;
      if(!own)
         continue;
      datetime tm = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
      if(tm > last)
         last = tm;
     }
   return last;
  }

bool IsMine()
  {
   return (PositionGetString(POSITION_SYMBOL) == _Symbol && PositionGetInteger(POSITION_MAGIC) == InpMagic);
  }

//--- lenh cho cua EA ----------------------------------------------------
int GetPend(ulong &buyT, double &buyPx, ulong &sellT, double &sellPx)
  {
   int n = 0;
   buyT = 0; sellT = 0; buyPx = 0.0; sellPx = 0.0;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong t = OrderGetTicket(i);
      if(t == 0)
         continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol || OrderGetInteger(ORDER_MAGIC) != InpMagic)
         continue;
      n++;
      ENUM_ORDER_TYPE ty = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      if(ty == (InpReverse ? ORDER_TYPE_BUY_LIMIT : ORDER_TYPE_BUY_STOP))
        {
         buyT = t;
         buyPx = OrderGetDouble(ORDER_PRICE_OPEN);
        }
      else if(ty == (InpReverse ? ORDER_TYPE_SELL_LIMIT : ORDER_TYPE_SELL_STOP))
        {
         sellT = t;
         sellPx = OrderGetDouble(ORDER_PRICE_OPEN);
        }
     }
   return n;
  }

void DeleteAllPend(bool force = false)
  {
   if(!force && GetTickCount64() < g_del_block_ms)
      return;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong t = OrderGetTicket(i);
      if(t == 0)
         continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol || OrderGetInteger(ORDER_MAGIC) != InpMagic)
         continue;
      // lenh dang khop / dang xu ly thi chua huy duoc (san tra 'invalid request') -> bo qua, vong sau xet lai
      ENUM_ORDER_STATE st = (ENUM_ORDER_STATE)OrderGetInteger(ORDER_STATE);
      if(st != ORDER_STATE_PLACED && st != ORDER_STATE_PARTIAL)
         continue;
      if(!trade.OrderDelete(t))
        {
         g_del_block_ms = GetTickCount64() + 1000;   // bi tu choi -> 1 giay sau moi huy lai (truoc day huy lai moi tick)
         NoteFail();
         if(!force)
            return;
        }
     }
  }

//--- quan ly lenh dang mo ---------------------------------------------
void ManagePos(ulong t)
  {
   if(!PositionSelectByTicket(t))
      return;
   bool   isBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
   double open  = PositionGetDouble(POSITION_PRICE_OPEN);
   double sl    = PositionGetDouble(POSITION_SL);
   double tp    = PositionGetDouble(POSITION_TP);
   double bid   = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask   = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   if(bid <= 0.0 || ask <= 0.0)
      return;
   double px  = isBuy ? bid : ask;   // gia dong lenh
   double gap = StopGap();
   double newSL = sl;
   double newTP = tp;

   // Chua co SL (lenh cho dat khong kip SL, hoac nguoi dung xoa): gan SL ban dau; gia da vuot qua -> cat lo ngay
   double slD = SlDist();
   if(sl <= 0.0 && slD > 0.0)
     {
      double init = Norm(isBuy ? open - slD : open + slD);
      if(isBuy ? (px <= init) : (px >= init))
        {
         if(trade.PositionClose(t, InpDeviation))
            Print("Gia giat qua SL ban dau -> cat lo ngay #", t);
         return;
        }
      newSL = init;
     }

   // Danh dao chieu: KHONG truot SL khi lenh duong; lenh am tu InpTrail tro len -> TRUOT TP bam gia cach InpTrail
   // (BUY: TP = Ask + InpTrail chi ha xuong; SELL: TP = Bid - InpTrail chi nang len) de gia hoi la thoat, giam lo.
   // Do muc am theo gia phia mo lenh (BUY Ask, SELL Bid) = da tru spread: spread gian luc khop khong tu kich hoat (v1.14)
   // Kieu thuan (v1.16): InpLossTP > 0 dung dung luat nay voi khoang InpLossTP
   double tpTrail = InpReverse ? InpTrail : InpLossTP;
   if(tpTrail > 0.0 && newSL > 0.0)
     {
      double pxRef = isBuy ? ask : bid;
      double mvT = isBuy ? (pxRef - open) : (open - pxRef);
      if(mvT <= -tpTrail + Pt() * 0.5)
        {
         double candT = Norm(isBuy ? pxRef + tpTrail : pxRef - tpTrail);
         if(isBuy && candT < px + gap)
            candT = Norm(px + gap);
         if(!isBuy && candT > px - gap)
            candT = Norm(px - gap);
         bool betterT = (newTP <= 0.0) || (isBuy ? (candT <= newTP - Pt() * 0.5) : (candT >= newTP + Pt() * 0.5));
         if(betterT)
            newTP = candT;
        }
     }

   // Truot SL bam gia tung tick khi gia da di thuan qua Entry (chi kieu thuan)
   if(InpTrail > 0.0 && !InpReverse)
     {
      double mv = isBuy ? (px - open) : (open - px);
      double mark = TpMarkOn() ? TpMarkOf() : 0.0;   // v1.16: chua toi moc TP thi giu SL
      if(mv > 0.0 && (mark <= 0.0 || mv >= mark - Pt() * 0.5))
        {
         double cand = Norm(isBuy ? px - InpTrail : px + InpTrail);
         bool ok = true;
         if(InpTrailBESpread)
           {
            double lock = isBuy ? (cand - open) : (open - cand);
            if(lock < (ask - bid))
               ok = false;
           }
         if(ok)
           {
            if(isBuy && cand > px - gap)
               cand = Norm(px - gap);
            if(!isBuy && cand < px + gap)
               cand = Norm(px + gap);
            bool better = (newSL <= 0.0) || (isBuy ? (cand >= newSL + Pt() * 0.5) : (cand <= newSL - Pt() * 0.5));
            if(better)
               newSL = cand;
           }
        }
     }

   // v1.17: lenh khop truot xau hon gia lenh cho qua InpSlipMax -> SL = gia khop -/+ SL ban dau (chi siet); gia da qua muc do
   // thi cat ngay; gia di thuan du xa (san cho dat) thi SL ve dung gia khop (cham SL khong lo); truot SL thuong van chay khi tot hon
   if(InpSlipGuard && InpSlipMax > 0.0 && slD > 0.0 && newSL > 0.0)
     {
      double pend = PendPxOf(t);
      double slip = (pend > 0.0) ? (isBuy ? open - pend : pend - open) : 0.0;
      if(slip > InpSlipMax + Pt() * 0.5)
        {
         static ulong s_logged = 0;
         if(s_logged != t)
           {
            s_logged = t;
            Print("Lenh #", t, " khop truot ", DoubleToString(slip, _Digits), " gia so voi lenh cho -> SL tinh lai tu gia khop");
           }
         double base = Norm(isBuy ? open - slD : open + slD);
         double mvS = isBuy ? (px - open) : (open - px);
         if(mvS > 0.0 && (isBuy ? (Norm(open) <= px - gap) : (Norm(open) >= px + gap)))
            base = Norm(open);
         bool tighter = isBuy ? (base >= newSL + Pt() * 0.5) : (base <= newSL - Pt() * 0.5);
         if(tighter)
           {
            if(isBuy ? (px <= base) : (px >= base))
              {
               if(trade.PositionClose(t, InpDeviation))
                  Print("Lenh khop truot gia, gia da qua SL tinh tu gia khop -> cat lo ngay #", t);
               return;
              }
            if(isBuy ? (base <= px - gap) : (base >= px + gap))
               newSL = base;
           }
        }
     }

   bool chgSL = (newSL > 0.0 && MathAbs(newSL - sl) >= Pt() * 0.5);
   bool chgTP = (MathAbs(newTP - tp) >= Pt() * 0.5);
   if(chgSL || chgTP)
     {
      if(GetTickCount64() < g_mod_block_ms)
         return;
      if(!trade.PositionModify(t, (newSL > 0.0) ? newSL : sl, newTP))
        {
         // v1.18: tu choi vi gia vua chay qua muc SL/TP -> thu lai sau 50ms theo gia moi (toi da 5 lan lien), loi khac nghi 0.3 giay
         uint rc = trade.ResultRetcode();
         bool quick = (rc == TRADE_RETCODE_INVALID_STOPS || rc == TRADE_RETCODE_FROZEN || rc == TRADE_RETCODE_ERROR
                       || rc == TRADE_RETCODE_INVALID_PRICE || rc == TRADE_RETCODE_PRICE_CHANGED || rc == TRADE_RETCODE_PRICE_OFF
                       || rc == TRADE_RETCODE_REQUOTE);
         if(quick && g_quick_fail < 5)
           {
            g_quick_fail++;
            g_mod_block_ms = GetTickCount64() + 50;
           }
         else
           {
            g_quick_fail = 0;
            g_mod_block_ms = GetTickCount64() + 300;
           }
         NoteFail();
        }
      else
         g_quick_fail = 0;
     }
   double lockNow = (newSL > 0.0) ? (isBuy ? newSL - open : open - newSL) : 0.0;
   g_status = StringFormat("Dang co lenh %s #%I64u | SL %s (%+.2f gia so voi Entry) | TP %s",
                           isBuy ? "BUY" : "SELL", t, DoubleToString(newSL, _Digits), lockNow, DoubleToString(newTP, _Digits));
  }

//--- keo lenh cho bam gia 1 chieu --------------------------------------
// TP moi khi keo lenh cho: giu khoang cach TP dang co (TP da ha khi go von khong bi tra ve TP cai dat)
double KeepTP(ulong t, double oldPx, double newPx, double dflt)
  {
   if(OrderSelect(t))
     {
      double otp = OrderGetDouble(ORDER_TP);
      if(otp > 0.0)
         return Norm(otp + (newPx - oldPx));
     }
   return dflt;
  }

void PendModify(ulong t, double px, double sl, double tp, ENUM_ORDER_TYPE_TIME tt, datetime exp)
  {
   if(GetTickCount64() < g_pmod_block_ms)
      return;
   if(!trade.OrderModify(t, px, sl, tp, tt, exp))
     {
      g_pmod_block_ms = GetTickCount64() + 1000;   // bi tu choi -> 1 giay sau moi keo lai
      NoteFail();
     }
  }
void TrailPend(ulong bT, double bPx, ulong sT, double sPx)
  {
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   if(bid <= 0.0 || ask <= 0.0)
      return;
   double gap  = StopGap();
   double step = (InpPendStep > 0.0) ? InpPendStep : Pt() * 0.5;
   bool allowBuy = true, allowSell = true;
   if(InpPendByCandle)
     {
      datetime bt = iTime(_Symbol, PERIOD_M1, 1);
      if(bt == 0 || bt == g_last_bar)
         return;
      g_last_bar = bt;
      double o = iOpen(_Symbol, PERIOD_M1, 1), c = iClose(_Symbol, PERIOD_M1, 1);
      // nen xanh -> chi keo lenh duoi len; nen do -> chi keo lenh tren xuong
      // (thuan: tren = BUY STOP, duoi = SELL STOP; dao chieu: tren = SELL LIMIT, duoi = BUY LIMIT)
      if(c > o)
        {
         if(InpReverse) allowSell = false; else allowBuy = false;
        }
      else if(c < o)
        {
         if(InpReverse) allowBuy = false; else allowSell = false;
        }
      else
         return;
     }
   double slD = SlDist(), tpD = TpDist();
   if(InpReverse)
     {
      if(allowBuy && bT > 0)
        {
         double tgt = Norm(ask - InpDist);   // BUY LIMIT duoi: chi keo LEN
         if(tgt - bPx >= step && tgt < ask - gap)
            PendModify(bT, tgt, (slD > 0.0) ? Norm(tgt - slD) : 0.0, KeepTP(bT, bPx, tgt, (tpD > 0.0) ? Norm(tgt + tpD) : 0.0), ORDER_TIME_GTC, 0);
        }
      if(allowSell && sT > 0)
        {
         double tgt = Norm(bid + InpDist);   // SELL LIMIT tren: chi keo XUONG
         if(sPx - tgt >= step && tgt > bid + gap)
            PendModify(sT, tgt, (slD > 0.0) ? Norm(tgt + slD) : 0.0, KeepTP(sT, sPx, tgt, (tpD > 0.0) ? Norm(tgt - tpD) : 0.0), ORDER_TIME_GTC, 0);
        }
      g_status = StringFormat("Dang cho: SELL LIMIT %s | BUY LIMIT %s", DoubleToString(sPx, _Digits), DoubleToString(bPx, _Digits));
      return;
     }
   if(allowBuy && bT > 0)
     {
      double tgt = Norm(ask + InpDist);
      if(bPx - tgt >= step && tgt > ask + gap)
         PendModify(bT, tgt, Norm(tgt - InpSL), KeepTP(bT, bPx, tgt, (InpTP > 0.0 && !TpMarkOn()) ? Norm(tgt + InpTP) : 0.0), ORDER_TIME_GTC, 0);
     }
   if(allowSell && sT > 0)
     {
      double tgt = Norm(bid - InpDist);
      if(tgt - sPx >= step && tgt < bid - gap)
         PendModify(sT, tgt, Norm(tgt + InpSL), KeepTP(sT, sPx, tgt, (InpTP > 0.0 && !TpMarkOn()) ? Norm(tgt - InpTP) : 0.0), ORDER_TIME_GTC, 0);
     }
   g_status = StringFormat("Dang cho: BUY STOP %s | SELL STOP %s", DoubleToString(bPx, _Digits), DoubleToString(sPx, _Digits));
  }

//--- go von: so lo hom nay (ngay theo gio may tinh) cua lenh EA ---------
double RecoverDebt()
  {
   datetime lt = TimeLocal();
   MqlDateTime m;
   TimeToStruct(lt, m);
   m.hour = 0; m.min = 0; m.sec = 0;
   datetime day0 = TimeCurrent() - (lt - StructToTime(m));   // dau ngay (gio may) doi sang gio san
   if(!HistorySelect(day0 - 86400, TimeCurrent() + 86400))
      return 0.0;
   int total = HistoryDealsTotal();
   ulong mine[];
   int nm = 0;
   for(int i = 0; i < total; i++)
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0 || HistoryDealGetInteger(d, DEAL_ENTRY) != DEAL_ENTRY_IN)
         continue;
      if(HistoryDealGetInteger(d, DEAL_MAGIC) != InpMagic || HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol)
         continue;
      ArrayResize(mine, nm + 1);
      mine[nm++] = (ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID);
     }
   double debt = 0.0;
   for(int i = 0; i < total; i++)   // lich su da theo thu tu thoi gian
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0)
         continue;
      long en = HistoryDealGetInteger(d, DEAL_ENTRY);
      if(en != DEAL_ENTRY_OUT && en != DEAL_ENTRY_OUT_BY && en != DEAL_ENTRY_INOUT)
         continue;
      if((datetime)HistoryDealGetInteger(d, DEAL_TIME) < day0)
         continue;
      ulong pid = (ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID);
      bool own = false;
      for(int k = 0; k < nm; k++)
         if(mine[k] == pid) { own = true; break; }
      if(!own)
         continue;
      double pnl = HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_COMMISSION)
                   + HistoryDealGetDouble(d, DEAL_FEE);
      debt = MathMax(0.0, debt - pnl);   // thua cong vao so, thang tru ra, so khong duoi 0
     }
   return debt;
  }

//--- dat cap moi --------------------------------------------------------
void PlacePair()
  {
   ulong now = GetTickCount64();
   if(now < g_place_retry_ms)
      return;
   if(now - g_last_close_ms < (ulong)MathMax(InpCooldownSec, 0) * 1000)
     {
      g_status = "Nghi sau khi dong lenh";
      return;
     }
   if(InpWaitBar)
     {
      // v1.17: lenh vua dong trong nen M1 dang chay -> cho nen do dong moi dat cap moi
      datetime nowS = TimeCurrent();
      if(nowS < g_wait_until)
        {
         g_status = "Cho het nen M1 sau khi dong lenh";
         return;
        }
      datetime curBar = iTime(_Symbol, PERIOD_M1, 0);
      datetime lc = LastCloseTime();
      if(curBar > 0 && lc >= curBar)
        {
         g_wait_until = curBar + 60;
         g_status = "Cho het nen M1 sau khi dong lenh";
         return;
        }
     }
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   if(bid <= 0.0 || ask <= 0.0)
      return;
   if(InpMaxSpread > 0.0 && ask - bid > InpMaxSpread)
     {
      g_status = StringFormat("Spread %.3f > %.3f: chua dat cap", ask - bid, InpMaxSpread);
      return;
     }
   if(InpAvoidRollover)
     {
      MqlDateTime dt;
      TimeToStruct(TimeCurrent(), dt);
      if(dt.sec >= 58 || dt.sec < 2)
         return;
     }
   double gap = StopGap();
   double bp = InpReverse ? Norm(ask - InpDist) : Norm(ask + InpDist);
   double sp = InpReverse ? Norm(bid + InpDist) : Norm(bid - InpDist);
   bool tooClose = InpReverse ? (bp >= ask - gap || sp <= bid + gap) : (bp <= ask + gap || sp >= bid - gap);
   if(tooClose)
     {
      g_status = "Khoang cach nho hon muc toi thieu cua san";
      g_place_retry_ms = now + 5000;
      return;
     }
   double lot = NormLot(InpLot);
   double slD = SlDist(), tpD = TpDist();
   if(InpRecover && tpD > 0.0 && InpRecoverPct > 0.0 && InpRecoverPct < 100.0)
     {
      double debt = RecoverDebt();
      if(debt > 0.005)
         tpD = tpD * InpRecoverPct / 100.0;   // con lo trong ngay -> TP nho lai de go
      g_status = (debt > 0.005) ? StringFormat("Go von: so lo %.2f$ -> TP %.2f gia", debt, tpD) : g_status;
     }
   double btp = (tpD > 0.0) ? Norm(bp + tpD) : 0.0;
   double stp = (tpD > 0.0) ? Norm(sp - tpD) : 0.0;
   string cmt = "KR_EA_SS";
   if(TpMarkOn())
     {
      btp = 0.0;   // v1.16: TP khong dat len san, moc TP ghi vao comment
      stp = 0.0;
      cmt = "KR_EA_SS T" + DoubleToString(tpD, _Digits);
     }
   double bsl = (slD > 0.0) ? Norm(bp - slD) : 0.0;
   double ssl = (slD > 0.0) ? Norm(sp + slD) : 0.0;
   bool okB, okS;
   if(InpReverse)
     {
      okB = trade.BuyLimit(lot, bp, _Symbol, bsl, btp, ORDER_TIME_GTC, 0, "KR_EA_SS");
      okS = okB && trade.SellLimit(lot, sp, _Symbol, ssl, stp, ORDER_TIME_GTC, 0, "KR_EA_SS");
     }
   else
     {
      okB = trade.BuyStop(lot, bp, _Symbol, bsl, btp, ORDER_TIME_GTC, 0, cmt);
      okS = trade.SellStop(lot, sp, _Symbol, ssl, stp, ORDER_TIME_GTC, 0, cmt);
     }
   if(!(okB && okS))
     {
      NoteFail();
      DeleteAllPend();                 // chi 1 ben dat duoc -> huy, thu lai sau 1.5 giay
      g_place_retry_ms = now + 1500;
      Print("Dat cap lenh cho loi: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
      return;
     }
   g_last_bar = iTime(_Symbol, PERIOD_M1, 1);   // kieu theo mau nen: chi xet nen dong SAU luc dat cap
  }

//--- vong chinh ---------------------------------------------------------
void Run()
  {
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
     {
      Comment("KronosSieuScalp: chua bat Algo Trading");
      return;
     }
   if(GetTickCount64() < g_halt_ms)
     {
      Comment(StringFormat("KronosSieuScalp: san dang tat giao dich tu dong, tam ngung gui lenh (con %d giay). Lenh dang mo van giu SL/TP tren san.",
                           (int)((g_halt_ms - GetTickCount64()) / 1000)));
      return;
     }
   int nPos = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0 || !IsMine())
         continue;
      nPos++;
      ManagePos(t);
     }
   if(nPos > 0)
     {
      g_had_pos = true;
      ulong bT, sT;
      double bPx, sPx;
      if(GetPend(bT, bPx, sT, sPx) > 0)
         DeleteAllPend();              // 1 ben khop -> huy ben kia
      Comment("KronosSieuScalp | ", g_status);
      return;
     }
   if(g_had_pos)
     {
      g_had_pos = false;
      g_last_close_ms = GetTickCount64();
     }
   ulong bT, sT;
   double bPx, sPx;
   int n = GetPend(bT, bPx, sT, sPx);
   if(InpBarReset && n > 0)
     {
      datetime bar = iTime(_Symbol, PERIOD_M1, 1);
      if(g_pair_bar == 0)
         g_pair_bar = bar;
      else if(bar != 0 && bar != g_pair_bar)
        {
         DeleteAllPend();              // nen M1 moi dong, cap chua khop -> huy, vong sau dat cap moi
         if(GetPend(bT, bPx, sT, sPx) == 0)
            g_pair_bar = 0;
         Comment("KronosSieuScalp | Nen M1 dong: dat lai cap cho");
         return;
        }
     }
   else
      g_pair_bar = 0;
   if(n == 2 && bT > 0 && sT > 0)
      TrailPend(bT, bPx, sT, sPx);
   else if(n > 0)
      DeleteAllPend();                 // con le 1 lenh cho -> don roi dat cap moi
   else
      PlacePair();
   Comment("KronosSieuScalp | ", g_status);
  }

int OnInit()
  {
   if(InpMagic == 0)
     {
      Print("Magic Number phai khac 0 (Magic 0 la lenh tay, app Kronos se quan ly chen vao).");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(InpDist <= 0.0 || InpLot <= 0.0)
     {
      Print("Khoang cach va Lot phai > 0.");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(InpReverse && InpTP <= 0.0)
     {
      Print("Danh dao chieu: InpTP la SL cua lenh, phai > 0.");
      return INIT_PARAMETERS_INCORRECT;
     }
   trade.SetExpertMagicNumber((ulong)InpMagic);
   trade.SetDeviationInPoints(InpDeviation);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetAsyncMode(false);
   trade.LogLevel(LOG_LEVEL_ERRORS);
   EventSetMillisecondTimer(50);       // khong co tick van kiem tra (het thoi gian nghi, dat cap moi); v1.18: 250 -> 50ms
   Print("KronosSieuScalp chay tren ", _Symbol, " | Magic ", InpMagic, " | ",
         InpReverse ? "DAO CHIEU (SELL LIMIT tren, BUY LIMIT duoi)" : "THUAN (BUY STOP tren, SELL STOP duoi)",
         " | cach ", InpDist, " | SL ", SlDist(), " | truot ", InpTrail, " | TP ", TpDist());
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   DeleteAllPend(true);                    // EA dung thi khong de lenh cho khong ai quan ly
   Comment("");
  }

void OnTick()
  {
   Run();
  }

void OnTimer()
  {
   Run();
  }
//+------------------------------------------------------------------+
