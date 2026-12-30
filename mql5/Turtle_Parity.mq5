//+------------------------------------------------------------------+
//| Turtle_Parity.mq5                                                |
//| EXECUTION-PARITY check for the Turtle / Donchian 20/10 contract  |
//| (STRATEGY_SPECIFICATIONS section 1, variant V1). Not a           |
//| profitability test: no profit or performance figure is computed  |
//| or printed. The EA only writes a decision log that must equal    |
//| the engine-free Python reference (turtle_reference.py) and the   |
//| NautilusTrader implementation.                                   |
//|                                                                  |
//| Strategy Tester only (refuses to run anywhere else). The tester  |
//| symbol carries no cost; costs (SS-50) live in the private ledger |
//| (VxCosts.mqh) and default to zero. Hedging account.              |
//|                                                                  |
//| Bars are built here from BID ticks (SymbolInfoTick in OnTick),   |
//| bar id = time_msc / (InpFrameSec*1000). No CopyRates, iATR,      |
//| iHighest and no dependence on the chart period.                  |
//|                                                                  |
//| Order of events on a tick (SS-11):                               |
//|   1. a new bar starts -> the bar that just closed is evaluated   |
//|      and logged (position state is the one BEFORE this tick)     |
//|   2. server stop-loss detected (position vanished) -> EXIT SL    |
//|   3. channel exit (market deal closing the position by ticket)   |
//|   4. entry (market deal with a server stop-loss attached)        |
//| Step 2 runs on every tick, not only on bar-opening ticks.        |
//|                                                                  |
//| LIMITATION: ticks may share one time_msc and OnTick may run once |
//| for several of them. The EA processes what SymbolInfoTick gives; |
//| the comparison therefore works on time stamps, not tick indices. |
//| The gap rule uses the time_msc of the previous tick THE EA SAW.  |
//|                                                                  |
//| Arithmetic contract (identical operation order to the Python     |
//| reference): integer prices in points, ATR double in points,      |
//| round_half_up(x) = floor(x + 0.5), lot steps counted as          |
//| floor(risk*balance/(distance*step_value) + 1e-9), private        |
//| balance ledger, private margin check.                            |
//|                                                                  |
//| Data policy (7.6, SS-35): InpPolicyFile (common folder, empty =  |
//| P0) holds one line per REFUSED tick, "time_msc,ordinal,code",    |
//| sorted, code 1..3; ordinal is the 0-based position of the tick   |
//| among ticks sharing that time_msc. The EA counts the ordinal     |
//| itself from the ticks it receives and refuses only a NEW ENTRY   |
//| (SKIPPED_BLOCKED:P<code>), immediately after the gap check; the  |
//| signal is dropped. A listed tick the EA never saw (fewer ticks   |
//| per time_msc than the file assumes) writes ERROR POLICY_TICK_    |
//| MISSED instead of guessing.                                      |
//|                                                                  |
//| SS-49: if on the entry tick the stop level is already reached    |
//| (long bid <= stop, short ask >= stop) the order is not sent; the |
//| entry is logged as SKIP SKIPPED_BEYOND_LEVEL with the stop level |
//| and 0 steps.                                                     |
//|                                                                  |
//| Output (common folder, subfolder turtle\):                       |
//|   <InpName>.bars.csv    open_msc,o,h,l,c,dhe,dle,dhx,dlx,atr,sig |
//|   <InpName>.events.csv  time_msc,kind,side,price,stop,steps,     |
//|                         reason                                   |
//|   <InpName>.costs.csv   time_msc,entry_slip,exit_slip,           |
//|                         swap_weight,swap_usd,commission_usd      |
//|                         (one row per closed position)            |
//+------------------------------------------------------------------+
#property strict

input string InpName          = "turtle";   // output file prefix
input int    InpDigits        = 5;          // price digits of the symbol
input int    InpFrameSec      = 14400;      // 14400 = H4, 86400 = D1
input double InpContract      = 100000.0;   // contract size (units per lot)
input double InpLotStep       = 0.01;
input double InpLotMin        = 0.01;
input double InpLotMax        = 200.0;
input double InpLeverage      = 100.0;
input double InpStartBalance  = 10000.0;
input double InpRisk          = 0.01;
input long   InpTradeFromMsc  = 0;          // no entry on ticks stamped earlier (WARMUP_DATA)
input long   InpEndMsc        = 0;          // time_msc of the last tick of the test (0 = never ends)
input string InpGapsFile      = "";         // CSV start_msc,end_msc in the common folder (may be empty)
input string InpPolicyFile    = "";         // CSV time_msc,ordinal,code of refused ticks (empty = P0)
input bool   InpCommon        = true;       // FILE_COMMON

#include "VxCosts.mqh"

//--- contract constants (reference: ENTRY_LEN, EXIT_LEN, ATR_LEN, SL_ATR, WARM_UP_BARS)
const int    ENTRY_LEN   = 20;
const int    EXIT_LEN    = 10;
const int    ATR_LEN     = 20;
const double SL_ATR      = 2.0;
const int    WARM_UP     = 100;
const long   MAGIC       = 20261116;

//--- derived constants
double g_scale      = 1.0;      // 10^digits
double g_step_value = 0.0;      // contract_size * lot_step / 10^digits
long   g_frame_ms   = 0;

//--- files and counters
int    g_hBars = INVALID_HANDLE;
int    g_hEv   = INVALID_HANDLE;
int    g_hCost = INVALID_HANDLE;
int    g_nBars = 0;
int    g_nEv   = 0;
int    g_nErr  = 0;
bool   g_halt  = false;         // an ERROR was written: no further trading
bool   g_done  = false;         // the last tick has been processed

//--- gap records
long   g_gapS[];
long   g_gapE[];

//--- data policy: refused ticks (sorted by time_msc, ordinal) and the cursor over them
long   g_polMsc[];
long   g_polOrd[];
int    g_polCode[];
int    g_polCur   = 0;
bool   g_ordHave  = false;      // an ordinal counter exists
long   g_ordMsc   = 0;          // time_msc of the last tick seen by the ordinal counter
long   g_ord      = 0;          // 0-based ordinal of the current tick among ticks with the same time_msc
int    g_blockedNow = 0;        // policy code of the current tick (0 = allowed)

//--- closed bars
long   g_hi[];
long   g_lo[];
long   g_cls[];
int    g_nb = 0;

//--- current (forming) bar
bool   g_haveCur = false;
long   g_curOpen = 0;
long   g_curO = 0, g_curH = 0, g_curL = 0, g_curC = 0;

//--- ATR (Wilder RMA seeded with a simple mean)
double g_trSum   = 0.0;
double g_atr     = 0.0;
bool   g_haveAtr = false;

//--- private ledger and position
double g_balance = 0.0;
int    g_pos     = 0;           // +1 long, -1 short, 0 flat
long   g_entryPx = 0;
long   g_stop    = 0;
long   g_steps   = 0;
ulong  g_ticket  = 0;           // position ticket (hedging)
long   g_entryBooked = 0;       // ledger price of the entry (raw deal price moved by the slippage)
long   g_openMsc     = 0;       // time_msc of the entry row

//--- previous tick seen by the EA
bool   g_havePrev = false;
long   g_prevMsc  = 0;

//+------------------------------------------------------------------+
//| helpers                                                          |
//+------------------------------------------------------------------+
long RoundHalfUp(const double x)
  {
   return (long)MathFloor(x + 0.5);
  }

long Pts(const double price)
  {
   return RoundHalfUp(price * g_scale);
  }

double PtsToPrice(const long p)
  {
   return NormalizeDouble((double)p / g_scale, InpDigits);
  }

long LAbs(const long v)
  {
   return v < 0 ? -v : v;
  }

long LMax(const long a, const long b)
  {
   return a > b ? a : b;
  }

long LMin(const long a, const long b)
  {
   return a < b ? a : b;
  }

void Put(const int handle, const string row)
  {
   if(handle != INVALID_HANDLE)
      FileWriteString(handle, row + "\n");
  }

void Ev(const long tmsc, const string kind, const string side, const long price, const long stop, const long steps, const string reason)
  {
   string row = IntegerToString(tmsc) + "," + kind + "," + side + "," + IntegerToString(price) + "," +
                IntegerToString(stop) + "," + IntegerToString(steps) + "," + reason;
   g_nEv++;
   if(kind == "ERROR")
     {
      g_nErr++;
      Print("TURTLE|ERROR|", row);
     }
   Put(g_hEv, row);
   if(g_hEv != INVALID_HANDLE)
      FileFlush(g_hEv);
  }

//--- parity must fail loudly: write ERROR, stop trading, ask the tester to stop
void Fail(const long tmsc, const string side, const string code)
  {
   Ev(tmsc, "ERROR", side, 0, 0, 0, code);
   g_halt = true;
   ExpertRemove();
  }

int OpenOut(const string suffix)
  {
   int flags = FILE_WRITE | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   string name = "turtle\\" + InpName + "." + suffix + ".csv";
   int handle = FileOpen(name, flags);
   if(handle == INVALID_HANDLE)
      PrintFormat("TURTLE|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
   return handle;
  }

ENUM_ORDER_TYPE_FILLING Filling()
  {
   long modes = SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE);
   if((modes & SYMBOL_FILLING_FOK) != 0)
      return ORDER_FILLING_FOK;
   if((modes & SYMBOL_FILLING_IOC) != 0)
      return ORDER_FILLING_IOC;
   return ORDER_FILLING_RETURN;
  }

bool IsDigits(const string s)
  {
   int n = StringLen(s);
   if(n == 0)
      return false;
   for(int i = 0; i < n; i++)
     {
      ushort c = StringGetCharacter(s, i);
      if(c < '0' || c > '9')
         return false;
     }
   return true;
  }

//--- gaps file: lines "start_msc,end_msc" (a non-numeric first line is treated as a header)
bool LoadGaps()
  {
   ArrayResize(g_gapS, 0);
   ArrayResize(g_gapE, 0);
   if(InpGapsFile == "")
      return true;
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpGapsFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("TURTLE|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
      return false;
     }
   int lineNo = 0;
   bool ok = true;
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      lineNo++;
      StringTrimLeft(line);
      StringTrimRight(line);
      if(line == "")
         continue;
      string f[];
      int n = StringSplit(line, ',', f);
      if(n == 2)
        {
         StringTrimLeft(f[0]);
         StringTrimRight(f[0]);
         StringTrimLeft(f[1]);
         StringTrimRight(f[1]);
        }
      if(n != 2 || !IsDigits(f[0]) || !IsDigits(f[1]))
        {
         if(lineNo == 1)
            continue;                                      // header
         PrintFormat("TURTLE|ERROR|bad gaps line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_gapS);
      ArrayResize(g_gapS, k + 1);
      ArrayResize(g_gapE, k + 1);
      g_gapS[k] = StringToInteger(f[0]);
      g_gapE[k] = StringToInteger(f[1]);
     }
   FileClose(h);
   return ok;
  }

//--- policy file: lines "time_msc,ordinal,code" (a non-numeric first line is a header); strictly increasing keys
bool LoadPolicy()
  {
   ArrayResize(g_polMsc, 0);
   ArrayResize(g_polOrd, 0);
   ArrayResize(g_polCode, 0);
   g_polCur = 0;
   if(InpPolicyFile == "")
      return true;
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpPolicyFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("TURTLE|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
      return false;
     }
   int lineNo = 0;
   bool ok = true;
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      lineNo++;
      StringTrimLeft(line);
      StringTrimRight(line);
      if(line == "")
         continue;
      string f[];
      int n = StringSplit(line, ',', f);
      bool good = (n == 3);
      if(good)
        {
         for(int j = 0; j < 3; j++)
           {
            StringTrimLeft(f[j]);
            StringTrimRight(f[j]);
            if(!IsDigits(f[j]))
               good = false;
           }
        }
      if(good)
        {
         long code = StringToInteger(f[2]);
         if(code < 1 || code > 3)
            good = false;
        }
      if(!good)
        {
         if(lineNo == 1)
            continue;                                      // header
         PrintFormat("TURTLE|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_polMsc);
      const long msc = StringToInteger(f[0]);
      const long ord = StringToInteger(f[1]);
      if(k > 0 && (msc < g_polMsc[k - 1] || (msc == g_polMsc[k - 1] && ord <= g_polOrd[k - 1])))
        {
         PrintFormat("TURTLE|ERROR|policy line %d is not sorted/unique: '%s'", lineNo, line);
         ok = false;
         break;
        }
      ArrayResize(g_polMsc, k + 1);
      ArrayResize(g_polOrd, k + 1);
      ArrayResize(g_polCode, k + 1);
      g_polMsc[k]  = msc;
      g_polOrd[k]  = ord;
      g_polCode[k] = (int)StringToInteger(f[2]);
     }
   FileClose(h);
   return ok;
  }

//--- counts the ordinal of the tick just received and sets g_blockedNow; false = a listed tick was never seen
bool PolicyAdvance(const long now)
  {
   if(g_ordHave && now == g_ordMsc)
      g_ord++;
   else
     {
      g_ordMsc  = now;
      g_ord     = 0;
      g_ordHave = true;
     }
   g_blockedNow = 0;
   const int n = ArraySize(g_polMsc);
   if(g_polCur < n && (g_polMsc[g_polCur] < now || (g_polMsc[g_polCur] == now && g_polOrd[g_polCur] < g_ord)))
      return false;                                    // a refused tick the EA did not receive
   if(g_polCur < n && g_polMsc[g_polCur] == now && g_polOrd[g_polCur] == g_ord)
     {
      g_blockedNow = g_polCode[g_polCur];
      g_polCur++;
     }
   return true;
  }

//--- SS-35 / 7.6: some record with start < time(k) AND time(k-1) < end
bool InGap(const long prevMsc, const long curMsc)
  {
   int n = ArraySize(g_gapS);
   for(int i = 0; i < n; i++)
      if(g_gapS[i] < curMsc && prevMsc < g_gapE[i])
         return true;
   return false;
  }

//--- deal facts from an OrderSend result (res.deal, with a history scan as fallback)
bool DealOfResult(const MqlTradeResult &res, long &pricePts, ulong &posId, long &dealMsc)
  {
   ulong d = res.deal;
   if(d == 0 || !HistoryDealSelect(d))
     {
      if(!HistorySelect(0, TimeCurrent() + 86400))
         return false;
      d = 0;
      for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
        {
         ulong x = HistoryDealGetTicket(i);
         if(x == 0)
            continue;
         if((ulong)HistoryDealGetInteger(x, DEAL_ORDER) == res.order)
           {
            d = x;
            break;
           }
        }
      if(d == 0)
         return false;
     }
   pricePts = Pts(HistoryDealGetDouble(d, DEAL_PRICE));
   posId    = (ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID);
   dealMsc  = HistoryDealGetInteger(d, DEAL_TIME_MSC);
   return true;
  }

//--- spread of a tick in points
long SpreadPts(const MqlTick &t)
  {
   return Pts(t.ask) - Pts(t.bid);
  }

//--- realised ledger update, same operation order as the reference (SS-50):
//--- gross = (pos * (exit_booked - entry_booked) * steps) * step_value, the integer product is exact
//--- balance += gross + swap - commission
void BookExit(const long tmsc, const long exitPx, const long spread)
  {
   const long exitBooked = VxExecPrice(exitPx, g_pos < 0, spread);
   const int weight = VxSwapWeight(g_openMsc, tmsc);
   const double swap = VxSwapUsd(g_pos, weight, g_steps, g_step_value);
   const double commission = VxCommissionUsd(g_steps, InpLotStep);
   const long prod = (long)g_pos * (exitBooked - g_entryBooked) * g_steps;
   const double gross = (double)prod * g_step_value;
   g_balance += gross + swap - commission;
   Put(g_hCost, IntegerToString(tmsc) + "," + IntegerToString(LAbs(g_entryBooked - g_entryPx)) + "," +
        IntegerToString(LAbs(exitBooked - exitPx)) + "," + IntegerToString(weight) + "," + DoubleToString(swap, 6) + "," +
        DoubleToString(commission, 6));
  }

void LogExit(const long tmsc, const long exitPx, const long spread, const string reason)
  {
   BookExit(tmsc, exitPx, spread);
   Ev(tmsc, "EXIT", g_pos > 0 ? "L" : "S", exitPx, g_stop, g_steps, reason);
   g_pos = 0;
   g_ticket = 0;
  }

//--- close the open position by ticket with a market deal; false = ERROR written
bool CloseByMarket(const MqlTick &t, const string reason)
  {
   const bool isLong = g_pos > 0;
   MqlTradeRequest req;
   MqlTradeResult  res;
   ZeroMemory(req);
   ZeroMemory(res);
   req.action       = TRADE_ACTION_DEAL;
   req.symbol       = _Symbol;
   req.position     = g_ticket;
   req.volume       = NormalizeDouble((double)g_steps * InpLotStep, 2);
   req.type         = isLong ? ORDER_TYPE_SELL : ORDER_TYPE_BUY;
   req.price        = isLong ? t.bid : t.ask;
   req.deviation    = 0;
   req.magic        = MAGIC;
   req.type_filling = Filling();
   ResetLastError();
   bool sent = OrderSend(req, res);
   if(!sent || (res.retcode != (uint)TRADE_RETCODE_DONE && res.retcode != (uint)TRADE_RETCODE_PLACED))
     {
      Fail(t.time_msc, isLong ? "L" : "S", "RETCODE:" + IntegerToString((long)res.retcode));
      return false;
     }
   long px = 0, dmsc = 0;
   ulong pid = 0;
   if(!DealOfResult(res, px, pid, dmsc))
     {
      Fail(t.time_msc, isLong ? "L" : "S", "NO_CLOSE_DEAL");
      return false;
     }
   LogExit(t.time_msc, px, SpreadPts(t), reason);
   return true;
  }

//+------------------------------------------------------------------+
//| step 1: evaluate the bar that has just closed                     |
//+------------------------------------------------------------------+
void EvalBar(int &wantOpen, bool &wantClose, bool &frozenOk, double &frozenAtr)
  {
   const int n = g_nb;                        // bars closed BEFORE this one
   if(n >= 1)
     {
      const long pc = g_cls[n - 1];
      long tr = LMax(g_curH - g_curL, LMax(LAbs(g_curH - pc), LAbs(g_curL - pc)));
      if(n < ATR_LEN)
         g_trSum += (double)tr;
      else
         if(n == ATR_LEN)
           {
            g_trSum += (double)tr;
            g_atr = g_trSum / (double)ATR_LEN;
            g_haveAtr = true;
           }
         else
           {
            double p = g_atr * (double)(ATR_LEN - 1);      // kept as a separate statement: no fused multiply-add
            g_atr = (p + (double)tr) / (double)ATR_LEN;
           }
     }
   string sig = "";
   long dhe = 0, dle = 0, dhx = 0, dlx = 0;
   if(n >= ENTRY_LEN)
     {
      dhe = g_hi[n - 1];
      dle = g_lo[n - 1];
      for(int i = n - ENTRY_LEN; i < n; i++)
        {
         dhe = LMax(dhe, g_hi[i]);
         dle = LMin(dle, g_lo[i]);
        }
      dhx = g_hi[n - 1];
      dlx = g_lo[n - 1];
      for(int i = n - EXIT_LEN; i < n; i++)
        {
         dhx = LMax(dhx, g_hi[i]);
         dlx = LMin(dlx, g_lo[i]);
        }
      if(n >= WARM_UP)
        {
         if(g_curC > dhe)
           {
            wantOpen = 1;
            sig += "L";
           }
         else
            if(g_curC < dle)
              {
               wantOpen = -1;
               sig += "S";
              }
         if(g_pos > 0 && g_curC < dlx)
           {
            wantClose = true;
            sig += (sig == "" ? "" : "+") + "XL";
           }
         else
            if(g_pos < 0 && g_curC > dhx)
              {
               wantClose = true;
               sig += (sig == "" ? "" : "+") + "XS";
              }
        }
     }
   frozenOk  = g_haveAtr;
   frozenAtr = g_atr;
   string atrTxt = g_haveAtr ? DoubleToString(g_atr, 6) : "nan";
   Put(g_hBars, IntegerToString(g_curOpen) + "," + IntegerToString(g_curO) + "," + IntegerToString(g_curH) + "," +
        IntegerToString(g_curL) + "," + IntegerToString(g_curC) + "," + IntegerToString(dhe) + "," + IntegerToString(dle) + "," +
        IntegerToString(dhx) + "," + IntegerToString(dlx) + "," + atrTxt + "," + sig);
   g_nBars++;
   ArrayResize(g_hi, n + 1, 4096);
   ArrayResize(g_lo, n + 1, 4096);
   ArrayResize(g_cls, n + 1, 4096);
   g_hi[n]  = g_curH;
   g_lo[n]  = g_curL;
   g_cls[n] = g_curC;
   g_nb = n + 1;
  }

//+------------------------------------------------------------------+
//| step 2: server stop-loss detection (every tick)                   |
//+------------------------------------------------------------------+
void CheckStop(const MqlTick &t)
  {
   const long tickMsc = t.time_msc;
   if(g_pos == 0 || g_halt)
      return;
   if(PositionSelectByTicket(g_ticket))
      return;                                           // still open
   const string side = g_pos > 0 ? "L" : "S";
   if(!HistorySelectByPosition(g_ticket))
     {
      Fail(tickMsc, side, "NO_CLOSE_DEAL");
      return;
     }
   ulong d = 0;
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
     {
      ulong x = HistoryDealGetTicket(i);
      if(x == 0)
         continue;
      if((ulong)HistoryDealGetInteger(x, DEAL_POSITION_ID) != g_ticket)
         continue;
      long en = HistoryDealGetInteger(x, DEAL_ENTRY);
      if(en == DEAL_ENTRY_OUT || en == DEAL_ENTRY_OUT_BY || en == DEAL_ENTRY_INOUT)
        {
         d = x;
         break;
        }
     }
   if(d == 0)
     {
      Fail(tickMsc, side, "NO_CLOSE_DEAL");
      return;
     }
   long reason = HistoryDealGetInteger(d, DEAL_REASON);
   if(reason != DEAL_REASON_SL)
     {
      Fail(tickMsc, side, "UNEXPECTED_CLOSE_REASON:" + IntegerToString(reason));
      return;
     }
   LogExit(HistoryDealGetInteger(d, DEAL_TIME_MSC), Pts(HistoryDealGetDouble(d, DEAL_PRICE)), SpreadPts(t), "SL");
  }

//+------------------------------------------------------------------+
//| step 4: entry                                                     |
//+------------------------------------------------------------------+
void TryEntry(const MqlTick &t, const int dir, const bool frozenOk, const double frozenAtr, const bool lastTick)
  {
   const long now = t.time_msc;
   const string side = dir > 0 ? "L" : "S";
   const long fill = dir > 0 ? Pts(t.ask) : Pts(t.bid);
   long distance = 0;
   if(frozenOk)
      distance = RoundHalfUp(SL_ATR * frozenAtr);
   const long sl = dir > 0 ? fill - distance : fill + distance;
   long skipStop = 0;
   string reason = "";
   if(now < InpTradeFromMsc)
      reason = "WARMUP_DATA";
   else
      if(lastTick)
         reason = "LAST_TICK";
      else
         if(g_havePrev && InGap(g_prevMsc, now))
            reason = "SKIPPED_BLOCKED:gap";
         else
            if(g_blockedNow != 0)                                      // data policy (SS-35): the signal is dropped
               reason = "SKIPPED_BLOCKED:P" + IntegerToString(g_blockedNow);
            else
               if(distance <= 0)
                  reason = "SKIPPED_BEYOND_LEVEL";
               else
                  if(dir > 0 ? Pts(t.bid) <= sl : Pts(t.ask) >= sl)    // SS-49: the stop is already in the market
                    {
                     reason = "SKIPPED_BEYOND_LEVEL";
                     skipStop = sl;
                    }
   if(reason != "")
     {
      Ev(now, "SKIP", side, fill, skipStop, 0, reason);
      return;
     }
   //--- size: floor(risk * balance / (distance * step_value) + 1e-9), clamp to lot_max, then minimum
   double raw = InpRisk * g_balance / ((double)distance * g_step_value) + 1e-9;
   double fl = MathFloor(raw);
   const long maxSteps = RoundHalfUp(InpLotMax / InpLotStep);
   const long minSteps = RoundHalfUp(InpLotMin / InpLotStep);
   long steps = 0;
   if(fl > (double)maxSteps)
      steps = maxSteps;
   else
      if(fl < -1.0e15)
         steps = -1000000000000000;
      else
         steps = (long)fl;
   //--- margin: n * lot_step * contract * fill / scale / leverage, left to right
   double margin = (double)steps * InpLotStep * InpContract * (double)fill / g_scale / InpLeverage;
   if(steps < minSteps)
     {
      Ev(now, "SKIP", side, fill, sl, steps, "SKIPPED_SIZE");
      return;
     }
   if(margin > g_balance)
     {
      Ev(now, "SKIP", side, fill, sl, steps, "SKIPPED_MARGIN");
      return;
     }
   MqlTradeRequest req;
   MqlTradeResult  res;
   ZeroMemory(req);
   ZeroMemory(res);
   req.action       = TRADE_ACTION_DEAL;
   req.symbol       = _Symbol;
   req.volume       = NormalizeDouble((double)steps * InpLotStep, 2);
   req.type         = dir > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   req.price        = dir > 0 ? t.ask : t.bid;
   req.sl           = PtsToPrice(sl);
   req.tp           = 0.0;
   req.deviation    = 0;
   req.magic        = MAGIC;
   req.type_filling = Filling();
   ResetLastError();
   bool sent = OrderSend(req, res);
   if(!sent || (res.retcode != (uint)TRADE_RETCODE_DONE && res.retcode != (uint)TRADE_RETCODE_PLACED))
     {
      Fail(now, side, "RETCODE:" + IntegerToString((long)res.retcode));
      return;
     }
   long px = 0, dmsc = 0;
   ulong pid = 0;
   if(!DealOfResult(res, px, pid, dmsc))
     {
      Fail(now, side, "NO_ENTRY_DEAL");
      return;
     }
   g_pos     = dir;
   g_entryPx = px;
   g_stop    = sl;
   g_steps   = steps;
   g_ticket  = pid;
   g_entryBooked = VxExecPrice(px, dir > 0, SpreadPts(t));
   g_openMsc     = now;
   Ev(now, "ENTRY", side, px, sl, steps, "SIGNAL");
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("TURTLE|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpFrameSec <= 0 || InpContract <= 0.0 || InpLotStep <= 0.0 ||
      InpLotMin <= 0.0 || InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0)
     {
      Print("TURTLE|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("TURTLE|ERROR|a hedging account is required (closing by position ticket)");
      return INIT_FAILED;
     }
   g_scale = 1.0;
   for(int i = 0; i < InpDigits; i++)
      g_scale *= 10.0;                                       // exact for 10^0..10^10
   g_step_value = InpContract * InpLotStep / g_scale;
   g_frame_ms   = (long)InpFrameSec * 1000;
   g_balance    = InpStartBalance;
   if(!LoadGaps())
      return INIT_FAILED;
   if(!LoadPolicy())
      return INIT_FAILED;
   if(!VxCostsInit(InpCommon))
      return INIT_FAILED;
   g_hBars = OpenOut("bars");
   g_hEv   = OpenOut("events");
   g_hCost = OpenOut("costs");
   if(g_hBars == INVALID_HANDLE || g_hEv == INVALID_HANDLE || g_hCost == INVALID_HANDLE)
     {
      if(g_hBars != INVALID_HANDLE)
         FileClose(g_hBars);
      if(g_hEv != INVALID_HANDLE)
         FileClose(g_hEv);
      if(g_hCost != INVALID_HANDLE)
         FileClose(g_hCost);
      g_hBars = INVALID_HANDLE;
      g_hEv   = INVALID_HANDLE;
      g_hCost = INVALID_HANDLE;
      return INIT_FAILED;
     }
   Put(g_hBars, "open_msc,o,h,l,c,dhe,dle,dhx,dlx,atr,sig");
   Put(g_hEv, "time_msc,kind,side,price,stop,steps,reason");
   Put(g_hCost, "time_msc,entry_slip,exit_slip,swap_weight,swap_usd,commission_usd");
   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+
void OnTick()
  {
   if(g_halt || g_done)
      return;
   MqlTick t;
   if(!SymbolInfoTick(_Symbol, t))
      return;
   const long now = t.time_msc;
   if(!PolicyAdvance(now))
     {
      Fail(now, "-", "POLICY_TICK_MISSED");
      return;
     }
   const bool lastTick = (InpEndMsc > 0 && now >= InpEndMsc);
   const long bid = Pts(t.bid);
   const long openMs = now / g_frame_ms * g_frame_ms;
   int  wantOpen = 0;
   bool wantClose = false;
   bool frozenOk = false;
   double frozenAtr = 0.0;
   const bool newBar = (!g_haveCur || g_curOpen != openMs);
   if(newBar && g_haveCur)
      EvalBar(wantOpen, wantClose, frozenOk, frozenAtr);      // step 1
   if(wantOpen != 0 && g_pos != 0 && !wantClose)
      wantOpen = 0;                                           // SS-43: signal formed with a position open, no reversal
   if(newBar)
     {
      g_haveCur = true;
      g_curOpen = openMs;
      g_curO = bid;
      g_curH = bid;
      g_curL = bid;
      g_curC = bid;
     }
   else
     {
      g_curH = LMax(g_curH, bid);
      g_curL = LMin(g_curL, bid);
      g_curC = bid;
     }
   CheckStop(t);                                              // step 2, every tick
   if(!g_halt && wantClose && g_pos != 0)
      CloseByMarket(t, "CHANNEL");                            // step 3
   if(!g_halt && wantOpen != 0 && g_pos == 0)
      TryEntry(t, wantOpen, frozenOk, frozenAtr, lastTick);   // step 4
   if(!g_halt && lastTick)
     {
      if(g_pos != 0)
         CloseByMarket(t, "END_OF_TEST");
      g_done = true;                                          // everything after the last tick is ignored
     }
   g_havePrev = true;
   g_prevMsc  = now;
  }

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if(g_hBars != INVALID_HANDLE)
     {
      FileFlush(g_hBars);
      FileClose(g_hBars);
      g_hBars = INVALID_HANDLE;
     }
   if(g_hEv != INVALID_HANDLE)
     {
      FileFlush(g_hEv);
      FileClose(g_hEv);
      g_hEv = INVALID_HANDLE;
     }
   if(g_hCost != INVALID_HANDLE)
     {
      FileFlush(g_hCost);
      FileClose(g_hCost);
      g_hCost = INVALID_HANDLE;
     }
   PrintFormat("TURTLE|SUMMARY|bars=%d|events=%d|errors=%d", g_nBars, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
