//+------------------------------------------------------------------+
//| F2_Parity.mq5                                                    |
//| EXECUTION-PARITY check for F2, the London-hour intraday momentum |
//| (F2_SPEC_DRAFT v0.4, F2_IMPLEMENTATION_VALIDATION_PLAN section 3)|
//| Not a profitability test: no profit or performance figure is     |
//| computed or printed. The EA only writes a decision log that must |
//| equal the engine-free Python reference (f2_reference.py).        |
//|                                                                  |
//| Strategy Tester only (refuses to run anywhere else). Hedging     |
//| account. The tester symbol carries no cost; costs (SS-50) live   |
//| in the private ledger (VxCosts.mqh).                             |
//|                                                                  |
//| Day table (TQ-1): InpWindowsFile (common folder) holds one line  |
//| per London trading day                                           |
//| "day_key,t0_ms,t1_ms,exit_ms,dst_min,rollover_ms" produced by    |
//| vektorix.backtest.f2_windows. The EA computes no DST (the 17:00  |
//| New York rollover of each day is a column). All instants are on  |
//| the tick clock (UTC ms).                                         |
//|                                                                  |
//| v0.4 (F2_SPEC_DRAFT section 12):                                 |
//|  A-1 an exit tick at or after the day's rollover_ms is logged   |
//|      DATA_DEFECT / SL_DATA_DEFECT (v0.5 names; v0.4 LATE_EXIT /  |
//|      SL_LATE: time exit / server stop); the exit                 |
//|      rule itself is unchanged.                                   |
//|  A-2 the gap test spans [t0 - late, ts(entry tick)] (without an  |
//|      entry tick in time: [t0 - late, t1 + late]).                |
//|  A-3 the signal (B(t0), B(t1), window min/max, M20) reads the RAW|
//|      bid, execution the stressed quotes. The tester symbol holds |
//|      the stressed ticks only, so the EA recovers the raw bid of  |
//|      every tick: floor(m*s+0.5) is strictly increasing for m>=1, |
//|      hence the raw spread s of a stressed spread s' is unique and|
//|      rawBid = bid' + floor((s'-s)/2) (InpSpreadMult = m).        |
//|  A-4 a day counts (history, signal) only if its window ticks     |
//|      fall on >= InpMinMinutes distinct UTC minutes; else the day |
//|      is NO_SIGNAL / THIN_WINDOW.                                 |
//|                                                                  |
//| Online form of the reference rules, per day (all on ticks as     |
//| seen by OnTick, in order):                                       |
//|  * B(t0): when the first tick with time > t0 arrives, the tick   |
//|    BEFORE it is the last tick with time <= t0; same for B(t1).   |
//|  * window ticks: t0 <= time < t1, min/max of the BID, count.     |
//|  * the first tick with time > t1 is the entry candidate: the     |
//|    day is decided on it (days row, SKIP or ENTRY).               |
//|  * entry: market order, server-side stop attached; stop distance |
//|    D = M20 points from the raw fill; no take-profit.             |
//|  * exit: the server stop (position vanished, EXIT SL), else the  |
//|    first tick with time >= exit_ms closes at market (TIME_EXIT), |
//|    else the last tick of the test (END_OF_TEST).                 |
//|  * the last tick is the InpEndTicks-th tick received (ticks may  |
//|    share the last time_msc); after it the days that were never  |
//|    decided are finished as if no tick came after the last one.   |
//|  * risk monitor: on every tick with an open position (entry tick|
//|    to exit tick) margin level 100*equity/margin <= 100 writes a  |
//|    RISK_ALERT event (should never happen).                       |
//|                                                                  |
//| Arithmetic contract (same operation order as the reference):     |
//| integer prices in points, M20 integer median ((a+b+1)/2 for an   |
//| even count), exact k test |r|*den >= num*M20 in integers, lot   |
//| steps floor(risk*balance/(D*step_value)+1e-9), private balance.  |
//|                                                                  |
//| Data policy (SS-35): InpPolicyFile = refused ticks "time_msc,    |
//| ordinal,code"; the EA counts the ordinal itself and refuses only |
//| the entry tick (SKIPPED_BLOCKED:P<code>). A listed tick the EA   |
//| never saw writes ERROR POLICY_TICK_MISSED.                       |
//|                                                                  |
//| Output (common folder, subfolder f2\):                           |
//|   <InpName>.days.csv   day_key,ts_b0,ts_b1,b0,b1,wmin,wmax,nwin, |
//|                        m20,r,decision,reason                     |
//|   <InpName>.events.csv time_msc,kind,side,price,stop,steps,reason|
//|   <InpName>.costs.csv  time_msc,entry_slip,exit_slip,swap_weight,|
//|                        swap_usd,commission_usd                   |
//|   <InpName>.meta.csv   key,value (ticks seen, end flag, errors)  |
//+------------------------------------------------------------------+
#property strict

input string InpName          = "f2";       // output file prefix
input int    InpDigits        = 5;          // price digits of the symbol
input double InpContract      = 100000.0;   // contract size (units per lot)
input double InpLotStep       = 0.01;
input double InpLotMin        = 0.01;
input double InpLotMax        = 200.0;
input double InpLeverage      = 100.0;
input double InpStartBalance  = 10000.0;
input double InpRisk          = 0.01;
input int    InpSMed          = 7;          // frozen London-session median spread, points (L3)
input int    InpCostMult      = 15;         // L3: skip when D < InpCostMult * InpSMed
input long   InpLateMs        = 300000;     // 5 minutes: staleness, latest entry tick, gap look-around
input int    InpM20Days       = 20;         // length of the range history
input int    InpMinMinutes    = 50;         // v0.4 A-4: distinct UTC minutes with a window tick for a day to count
input double InpSpreadMult    = 1.0;        // v0.4 A-3: spread multiplier of the stressed ticks (1.0: the ticks are raw)
input int    InpKNum          = 1;          // k = InpKNum / InpKDen (1/2, 1, 3/2)
input int    InpKDen          = 1;
input long   InpTradeFromMsc  = 0;          // no entry on ticks stamped earlier (WARMUP_DATA)
input long   InpEndMsc        = 0;          // time_msc of the last tick of the test (0 = never ends)
input long   InpEndTicks      = 0;          // number of ticks of the test: the tick with this ordinal is the last one (0 = use InpEndMsc)
input string InpWindowsFile   = "";         // CSV day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms in the common folder
input string InpGapsFile      = "";         // CSV start_msc,end_msc in the common folder (may be empty)
input string InpPolicyFile    = "";         // CSV time_msc,ordinal,code of refused ticks (empty = P0)
input bool   InpCommon        = true;       // FILE_COMMON

#include "VxCosts.mqh"

const long   MAGIC = 20261117;

//--- derived constants
double g_scale      = 1.0;      // 10^digits
double g_step_value = 0.0;      // contract_size * lot_step / 10^digits

//--- files and counters
int    g_hDays = INVALID_HANDLE;
int    g_hEv   = INVALID_HANDLE;
int    g_hCost = INVALID_HANDLE;
int    g_nDayRows = 0;
int    g_nEv   = 0;
int    g_nErr  = 0;
long   g_ticksSeen = 0;
long   g_firstMsc  = 0;
long   g_lastMsc   = 0;
bool   g_halt  = false;         // an ERROR was written: no further trading
bool   g_done  = false;         // the last tick has been processed

//--- day table
string g_key[];
long   g_t0[];
long   g_t1[];
long   g_ex[];
long   g_rl[];                  // rollover_ms of the day (17:00 New York)
int    g_nDays = 0;
int    g_di    = 0;             // index of the day being processed

//--- state of the day being processed
bool   g_gotB0  = false;        // the first tick after t0 has been seen
bool   g_haveB0 = false;
long   g_b0ts   = 0;
long   g_b0     = 0;
long   g_nWin   = 0;
long   g_wMin   = 0;
long   g_wMax   = 0;
long   g_nMin   = 0;            // distinct UTC minutes with a window tick (A-4)
long   g_lastMin = -1;

//--- history of window ranges
long   g_hist[];
int    g_nh = 0;

//--- gap records
long   g_gapS[];
long   g_gapE[];

//--- data policy
long   g_polMsc[];
long   g_polOrd[];
int    g_polCode[];
int    g_polCur   = 0;
bool   g_ordHave  = false;
long   g_ordMsc   = 0;
long   g_ord      = 0;
int    g_blockedNow = 0;

//--- private ledger and position
double g_balance = 0.0;
int    g_pos     = 0;           // +1 long, -1 short, 0 flat
long   g_entryPx = 0;
long   g_stop    = 0;
long   g_steps   = 0;
ulong  g_ticket  = 0;
long   g_entryBooked = 0;
long   g_openMsc     = 0;
long   g_posExit     = 0;       // exit_ms of the day that opened the position
long   g_posRoll     = 0;       // rollover_ms of the day that opened the position (A-1)
double g_posMargin   = 0.0;

//--- previous tick seen by the EA
bool   g_havePrev = false;
long   g_prevMsc  = 0;
long   g_prevBid  = 0;          // stressed quote (execution)
long   g_prevAsk  = 0;
long   g_prevRaw  = 0;          // raw bid (signal)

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

//--- floor(x / 2) for any sign (MQL5 integer division truncates)
long FloorHalf(const long x)
  {
   return x >= 0 ? x / 2 : -((-x + 1) / 2);
  }

//--- A-3: the raw bid behind a stressed tick; false = the stressed spread is not the image of exactly one raw spread
bool UnstressBid(const long bidS, const long askS, long &raw)
  {
   raw = bidS;
   if(InpSpreadMult == 1.0)
      return true;
   const long sp = askS - bidS;
   const long baseS = (long)MathFloor((double)sp / InpSpreadMult);
   int found = 0;
   long s = 0;
   for(long c = baseS - 2; c <= baseS + 2; c++)
      if(MathFloor(InpSpreadMult * (double)c + 0.5) == (double)sp)
        {
         s = c;
         found++;
        }
   if(found != 1)
      return false;
   raw = bidS + FloorHalf(sp - s);
   return true;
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
      Print("F2|ERROR|", row);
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
   string name = "f2\\" + InpName + "." + suffix + ".csv";
   int handle = FileOpen(name, flags);
   if(handle == INVALID_HANDLE)
      PrintFormat("F2|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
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

//--- day table: lines "day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms" (a first line without numbers is the header)
bool LoadWindows()
  {
   ArrayResize(g_key, 0);
   ArrayResize(g_t0, 0);
   ArrayResize(g_t1, 0);
   ArrayResize(g_ex, 0);
   ArrayResize(g_rl, 0);
   g_nDays = 0;
   if(InpWindowsFile == "")
     {
      Print("F2|ERROR|InpWindowsFile is empty");
      return false;
     }
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpWindowsFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("F2|ERROR|cannot open windows file '%s', error %d", InpWindowsFile, GetLastError());
      return false;
     }
   int lineNo = 0;
   bool ok = true;
   long prevExit = -1;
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
      bool good = (n == 6);
      if(good)
        {
         for(int j = 1; j < 6; j++)
           {
            StringTrimLeft(f[j]);
            StringTrimRight(f[j]);
            if(!IsDigits(f[j]))
               good = false;
           }
        }
      if(!good)
        {
         if(lineNo == 1)
            continue;                                      // header
         PrintFormat("F2|ERROR|bad windows line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      const long t0 = StringToInteger(f[1]);
      const long t1 = StringToInteger(f[2]);
      const long ex = StringToInteger(f[3]);
      const long rl = StringToInteger(f[5]);
      if(!(t0 < t1 && t1 + InpLateMs < ex && prevExit < t0))
        {
         PrintFormat("F2|ERROR|windows line %d: need t0 < t1, t1 + late < exit and the previous exit before t0", lineNo);
         ok = false;
         break;
        }
      prevExit = ex;
      ArrayResize(g_key, g_nDays + 1, 256);
      ArrayResize(g_t0, g_nDays + 1, 256);
      ArrayResize(g_t1, g_nDays + 1, 256);
      ArrayResize(g_ex, g_nDays + 1, 256);
      ArrayResize(g_rl, g_nDays + 1, 256);
      StringTrimLeft(f[0]);
      StringTrimRight(f[0]);
      g_key[g_nDays] = f[0];
      g_t0[g_nDays]  = t0;
      g_t1[g_nDays]  = t1;
      g_ex[g_nDays]  = ex;
      g_rl[g_nDays]  = rl;
      g_nDays++;
     }
   FileClose(h);
   if(ok && g_nDays == 0)
     {
      Print("F2|ERROR|the windows file has no day");
      return false;
     }
   return ok;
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
      PrintFormat("F2|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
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
         PrintFormat("F2|ERROR|bad gaps line %d: '%s'", lineNo, line);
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
      PrintFormat("F2|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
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
         PrintFormat("F2|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_polMsc);
      const long msc = StringToInteger(f[0]);
      const long ord = StringToInteger(f[1]);
      if(k > 0 && (msc < g_polMsc[k - 1] || (msc == g_polMsc[k - 1] && ord <= g_polOrd[k - 1])))
        {
         PrintFormat("F2|ERROR|policy line %d is not sorted/unique: '%s'", lineNo, line);
         ok = false;
         break;
        }
      ArrayResize(g_polMsc, k + 1, 4096);
      ArrayResize(g_polOrd, k + 1, 4096);
      ArrayResize(g_polCode, k + 1, 4096);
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

//--- risk invariant monitor: equity (private balance + open result at the exit-side raw quote) against the margin
void Monitor(const long tmsc, const long quote)
  {
   if(g_pos == 0)
      return;
   const double equity = g_balance + (((double)g_pos * ((double)quote - (double)g_entryPx)) * (double)g_steps) * g_step_value;
   if(equity <= g_posMargin)
      Ev(tmsc, "RISK_ALERT", g_pos > 0 ? "L" : "S", quote, g_stop, g_steps, "MARGIN_LEVEL");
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
//| position management on every tick: server stop, time exit, end   |
//+------------------------------------------------------------------+
void ManagePosition(const MqlTick &t, const long now, const bool lastTick)
  {
   if(g_pos == 0 || g_halt)
      return;
   const string side = g_pos > 0 ? "L" : "S";
   if(!PositionSelectByTicket(g_ticket))
     {
      //--- the server closed the position: it must have been the stop-loss
      if(!HistorySelectByPosition(g_ticket))
        {
         Fail(now, side, "NO_CLOSE_DEAL");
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
         Fail(now, side, "NO_CLOSE_DEAL");
         return;
        }
      long reason = HistoryDealGetInteger(d, DEAL_REASON);
      if(reason != DEAL_REASON_SL)
        {
         Fail(now, side, "UNEXPECTED_CLOSE_REASON:" + IntegerToString(reason));
         return;
        }
      const long dmsc = HistoryDealGetInteger(d, DEAL_TIME_MSC);
      const long dpx  = Pts(HistoryDealGetDouble(d, DEAL_PRICE));
      Monitor(dmsc, dpx);
      LogExit(dmsc, dpx, SpreadPts(t), dmsc >= g_posRoll ? "SL_DATA_DEFECT" : "SL");   // A-1: a label only
      return;
     }
   const long quote = g_pos > 0 ? Pts(t.bid) : Pts(t.ask);
   Monitor(now, quote);
   if(now >= g_posExit)
      CloseByMarket(t, now >= g_posRoll ? "DATA_DEFECT" : "TIME_EXIT");   // A-1: a label only
   else
      if(lastTick)
         CloseByMarket(t, "END_OF_TEST");
  }

//--- median of the last InpM20Days window ranges; an even count rounds half up in integers (TQ-3)
long Median20()
  {
   const int n = InpM20Days;
   long tmp[];
   ArrayResize(tmp, n);
   for(int i = 0; i < n; i++)
      tmp[i] = g_hist[g_nh - n + i];
   ArraySort(tmp);
   if(n % 2 != 0)
      return tmp[n / 2];
   return (tmp[n / 2 - 1] + tmp[n / 2] + 1) / 2;
  }

string FloatCell(const double v, const bool have)
  {
   return have ? DoubleToString(v, 6) : "nan";
  }

//+------------------------------------------------------------------+
//| decide the day on the entry candidate (eExists) or, when no tick |
//| came after t1, on the end of the data                            |
//+------------------------------------------------------------------+
void Decide(const MqlTick &t, const long now, const bool eExists, const bool lastTick)
  {
   const int d = g_di;
   const long t0 = g_t0[d];
   const long t1 = g_t1[d];
   const long late = InpLateMs;
   const bool haveB1 = g_havePrev;
   const long b1ts = haveB1 ? g_prevMsc : -1;
   const long b1   = haveB1 ? g_prevRaw : 0;                     // the signal reads the raw bid (A-3)
   const bool haveB0 = g_haveB0;
   const long b0ts = haveB0 ? g_b0ts : -1;
   const long b0   = haveB0 ? g_b0 : 0;
   const long r = (haveB0 && haveB1) ? b1 - b0 : 0;
   const bool stale0 = !haveB0 || (t0 - b0ts > late);
   const bool stale1 = !haveB1 || (t1 - b1ts > late);
   const long wMin = g_nWin > 0 ? g_wMin : 0;
   const long wMax = g_nWin > 0 ? g_wMax : 0;
   const bool haveM = (g_nh >= InpM20Days);
   const bool thin = (g_nMin < (long)InpMinMinutes);                // A-4
   long m20 = 0;
   string decision = "NO_SIGNAL";
   string reason = "";
   if(haveM)
      m20 = Median20();
   if(thin)
      reason = "THIN_WINDOW";
   else
      if(!haveM)
         reason = "WARMUP_M20";
      else
     {
      if(!haveB0 || !haveB1)
         reason = "NO_B";
      else
         if(r == 0)
            reason = "R_ZERO";
         else
            if(LAbs(r) * (long)InpKDen < (long)InpKNum * m20)
               reason = "BELOW_K";
            else
               decision = "SIGNAL";
     }
   if(decision == "SIGNAL")
     {
      const bool isLong = r > 0;
      const string side = isLong ? "L" : "S";
      const long evMsc = eExists ? now : g_prevMsc;
      const long evBid = eExists ? Pts(t.bid) : g_prevBid;
      const long evAsk = eExists ? Pts(t.ask) : g_prevAsk;
      const long fill  = isLong ? evAsk : evBid;
      const long dist  = m20;
      const long sl    = isLong ? fill - dist : fill + dist;
      long steps = 0;
      string skip = "";
      long skipStop = 0;
      if(evMsc < InpTradeFromMsc)
         skip = "WARMUP_DATA";
      else
         if(!eExists || lastTick)
            skip = "LAST_TICK";
         else
            if(InGap(t0 - late - 1, (now - t1 <= late) ? now : t1 + late))   // A-2: span ends at the entry tick
               skip = "SKIPPED_BLOCKED:gap";
            else
               if(stale0 || stale1 || (now - t1 > late))
                  skip = "SKIPPED_BLOCKED:late";
               else
                  if(g_blockedNow != 0)                                  // data policy (SS-35): the signal is dropped
                     skip = "SKIPPED_BLOCKED:P" + IntegerToString(g_blockedNow);
                  else
                    {
                     skipStop = sl;
                     if(dist < (long)InpCostMult * (long)InpSMed)
                        skip = "SKIPPED_COST";
                     else
                        if(dist <= 0 || (isLong ? evBid <= sl : evAsk >= sl))   // SS-34 / SS-49
                           skip = "SKIPPED_BEYOND_LEVEL";
                        else
                          {
                           const long maxSteps = RoundHalfUp(InpLotMax / InpLotStep);
                           const long minSteps = RoundHalfUp(InpLotMin / InpLotStep);
                           double raw = InpRisk * g_balance / ((double)dist * g_step_value) + 1e-9;
                           double fl = MathFloor(raw);
                           if(fl > (double)maxSteps)
                              steps = maxSteps;
                           else
                              if(fl < -1.0e15)
                                 steps = -1000000000000000;
                              else
                                 steps = (long)fl;
                           double margin = (double)steps * InpLotStep * InpContract * (double)fill / g_scale / InpLeverage;
                           if(steps < minSteps)
                              skip = "SKIPPED_SIZE";
                           else
                              if(margin > g_balance)
                                 skip = "SKIPPED_MARGIN";
                          }
                    }
      if(skip != "")
        {
         const bool showSteps = (skip == "SKIPPED_SIZE" || skip == "SKIPPED_MARGIN");
         Ev(evMsc, "SKIP", side, fill, skipStop, showSteps ? steps : 0, skip);
         decision = "SKIP";
         reason = skip;
        }
      else
        {
         if(g_pos != 0)
           {
            Fail(now, side, "POSITION_OPEN_AT_DECISION");
            return;
           }
         MqlTradeRequest req;
         MqlTradeResult  res;
         ZeroMemory(req);
         ZeroMemory(res);
         req.action       = TRADE_ACTION_DEAL;
         req.symbol       = _Symbol;
         req.volume       = NormalizeDouble((double)steps * InpLotStep, 2);
         req.type         = isLong ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
         req.price        = isLong ? t.ask : t.bid;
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
         g_pos     = isLong ? 1 : -1;
         g_entryPx = px;
         g_stop    = sl;
         g_steps   = steps;
         g_ticket  = pid;
         g_entryBooked = VxExecPrice(px, isLong, SpreadPts(t));
         g_openMsc     = now;
         g_posExit     = g_ex[d];
         g_posRoll     = g_rl[d];
         g_posMargin   = (double)steps * InpLotStep * InpContract * (double)px / g_scale / InpLeverage;
         Ev(now, "ENTRY", side, px, sl, steps, "SIGNAL");
         decision = "ENTRY";
         reason = "SIGNAL";
         Monitor(now, isLong ? evBid : evAsk);                           // the entry tick is part of the monitored span
        }
     }
   Put(g_hDays, g_key[d] + "," + IntegerToString(b0ts) + "," + IntegerToString(b1ts) + "," + IntegerToString(b0) + "," +
        IntegerToString(b1) + "," + IntegerToString(wMin) + "," + IntegerToString(wMax) + "," + IntegerToString(g_nWin) + "," +
        FloatCell((double)m20, haveM) + "," + IntegerToString(r) + "," + decision + "," + reason);
   g_nDayRows++;
   if(!thin)
     {
      ArrayResize(g_hist, g_nh + 1, 256);
      g_hist[g_nh] = wMax - wMin;
      g_nh++;
     }
  }

void ResetDay()
  {
   g_gotB0  = false;
   g_haveB0 = false;
   g_b0ts   = 0;
   g_b0     = 0;
   g_nWin   = 0;
   g_wMin   = 0;
   g_wMax   = 0;
   g_nMin   = 0;
   g_lastMin = -1;
  }

//--- the tick (or the end of the data, eExists = false) moves the day pointer; a tick may finish several days
void DayStep(const MqlTick &t, const long now, const long bid, const bool eExists, const bool lastTick)
  {
   while(g_di < g_nDays && !g_halt)
     {
      const long t0 = g_t0[g_di];
      const long t1 = g_t1[g_di];
      if(!g_gotB0 && now > t0)
        {
         g_gotB0 = true;
         if(g_havePrev)
           {
            g_haveB0 = true;
            g_b0ts   = g_prevMsc;
            g_b0     = g_prevRaw;
           }
        }
      if(eExists && now >= t0 && now < t1)
        {
         if(g_nWin == 0)
           {
            g_wMin = bid;
            g_wMax = bid;
           }
         else
           {
            if(bid < g_wMin)
               g_wMin = bid;
            if(bid > g_wMax)
               g_wMax = bid;
           }
         const long minute = now / 60000;
         if(g_nWin == 0 || minute != g_lastMin)                     // time never goes backwards: a new value is a new minute
           {
            g_nMin++;
            g_lastMin = minute;
           }
         g_nWin++;
        }
      if(now > t1)
        {
         Decide(t, now, eExists, lastTick);
         g_di++;
         ResetDay();
         continue;
        }
      break;
     }
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("F2|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpContract <= 0.0 || InpLotStep <= 0.0 || InpLotMin <= 0.0 ||
      InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0 || InpKNum <= 0 || InpKDen <= 0 ||
      InpM20Days <= 0 || InpLateMs <= 0 || InpCostMult < 0 || InpSMed < 0)
     {
      Print("F2|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("F2|ERROR|a hedging account is required (closing by position ticket)");
      return INIT_FAILED;
     }
   g_scale = 1.0;
   for(int i = 0; i < InpDigits; i++)
      g_scale *= 10.0;                                       // exact for 10^0..10^10
   g_step_value = InpContract * InpLotStep / g_scale;
   g_balance    = InpStartBalance;
   if(!LoadWindows())
      return INIT_FAILED;
   if(!LoadGaps())
      return INIT_FAILED;
   if(!LoadPolicy())
      return INIT_FAILED;
   if(!VxCostsInit(InpCommon))
      return INIT_FAILED;
   g_hDays = OpenOut("days");
   g_hEv   = OpenOut("events");
   g_hCost = OpenOut("costs");
   if(g_hDays == INVALID_HANDLE || g_hEv == INVALID_HANDLE || g_hCost == INVALID_HANDLE)
     {
      if(g_hDays != INVALID_HANDLE)
         FileClose(g_hDays);
      if(g_hEv != INVALID_HANDLE)
         FileClose(g_hEv);
      if(g_hCost != INVALID_HANDLE)
         FileClose(g_hCost);
      g_hDays = INVALID_HANDLE;
      g_hEv   = INVALID_HANDLE;
      g_hCost = INVALID_HANDLE;
      return INIT_FAILED;
     }
   Put(g_hDays, "day_key,ts_b0,ts_b1,b0,b1,wmin,wmax,nwin,m20,r,decision,reason");
   Put(g_hEv, "time_msc,kind,side,price,stop,steps,reason");
   Put(g_hCost, "time_msc,entry_slip,exit_slip,swap_weight,swap_usd,commission_usd");
   ResetDay();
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
   if(g_ticksSeen == 0)
      g_firstMsc = now;
   g_lastMsc = now;
   g_ticksSeen++;
   if(!PolicyAdvance(now))
     {
      Fail(now, "-", "POLICY_TICK_MISSED");
      return;
     }
   //--- several ticks may share the last time_msc: the last tick is the one with the ordinal InpEndTicks (the reference's
   //--- ``last`` index); the tick count delivered is checked against the expected one outside the EA
   const bool lastTick = (InpEndTicks > 0) ? (g_ticksSeen >= InpEndTicks) : (InpEndMsc > 0 && now >= InpEndMsc);
   const long bid = Pts(t.bid);                                // stressed quote (execution)
   long rawBid = bid;                                          // raw bid (signal), A-3
   if(!UnstressBid(bid, Pts(t.ask), rawBid))
     {
      Fail(now, "-", "UNSTRESS_FAILED");
      return;
     }
   ManagePosition(t, now, lastTick);                           // server stop, time exit, end of test
   if(!g_halt)
      DayStep(t, now, rawBid, true, lastTick);                 // windows, decisions, entries
   g_havePrev = true;
   g_prevMsc  = now;
   g_prevBid  = bid;
   g_prevAsk  = Pts(t.ask);
   g_prevRaw  = rawBid;
   if(!g_halt && lastTick)
     {
      DayStep(t, LONG_MAX, 0, false, true);                    // days with no tick after the last one
      g_done = true;                                           // everything after the last tick is ignored
     }
  }

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if(!g_done && !g_halt)
      Ev(g_lastMsc, "ERROR", "-", 0, 0, 0, "NO_END_TICK");
   if(g_hDays != INVALID_HANDLE)
     {
      FileFlush(g_hDays);
      FileClose(g_hDays);
      g_hDays = INVALID_HANDLE;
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
   int flags = FILE_WRITE | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int hm = FileOpen("f2\\" + InpName + ".meta.csv", flags);
   if(hm != INVALID_HANDLE)
     {
      FileWriteString(hm, "key,value\n");
      FileWriteString(hm, "ticks_seen," + IntegerToString(g_ticksSeen) + "\n");
      FileWriteString(hm, "first_msc," + IntegerToString(g_firstMsc) + "\n");
      FileWriteString(hm, "last_msc," + IntegerToString(g_lastMsc) + "\n");
      FileWriteString(hm, "end_reached," + (g_done ? "1" : "0") + "\n");
      FileWriteString(hm, "day_rows," + IntegerToString(g_nDayRows) + "\n");
      FileWriteString(hm, "errors," + IntegerToString(g_nErr) + "\n");
      FileClose(hm);
     }
   PrintFormat("F2|SUMMARY|ticks=%I64d|days=%d|events=%d|errors=%d", g_ticksSeen, g_nDayRows, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
