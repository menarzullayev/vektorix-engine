//+------------------------------------------------------------------+
//| F3_Parity.mq5                                                    |
//| EXECUTION-PARITY check for F3, the session overreaction reversal |
//| (F1_F3_F4_SPEC_DRAFT v0.2, D-106).                               |
//| Not a profitability test: no profit or performance figure is     |
//| computed or printed. The EA only writes a decision log that must |
//| equal the engine-free Python reference (f3_reference.py).        |
//|                                                                  |
//| Strategy Tester only. Hedging account. Costs (SS-50) live in the|
//| private ledger (VxCosts.mqh). Day table: the F2 table            |
//| "day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms"; the EA |
//| uses t0 (session open), exit and rollover. Instants are UTC ms.  |
//|                                                                  |
//| Online form of the reference rules, per day:                     |
//|  * O = RAW bid of the last tick at or before t0 (the tick BEFORE |
//|    the first tick after t0); none or older than InpLateMs:       |
//|    NO_OPEN. Warm-up (< InpM20Days earlier session ranges):       |
//|    WARMUP_M20 (first);                                           |
//|  * session [t0, t0 + 6 h): range = max - min of the raw bid; it  |
//|    enters the history at the end of the session when the ticks   |
//|    fall on >= InpMinMinutes distinct UTC minutes; M20s = integer |
//|    median of the last InpM20Days ranges (previous days only);    |
//|  * trigger: the first session tick (after t0) with raw bid >=    |
//|    O + ceil(m * M20s) (short) or <= O - ceil(m * M20s) (long);   |
//|    m = InpMNum / InpMDen. The day is decided on that very tick;  |
//|  * D = (num * M20s + den) / (2 * den); stop = fill -+ D; target  |
//|    O as a server take profit, booked AT O (limit, no slippage and|
//|    no price improvement: a better tester fill is only counted);  |
//|  * exit: server stop (SL) / target (TP), else the first tick at  |
//|    or after exit_ms (TIME_EXIT), else the last tick (END_OF_TEST);|
//|    an exit at or after the day's rollover is relabelled          |
//|    *DATA_DEFECT. The day row is written at the end of the        |
//|    session (it carries the whole session statistics);            |
//|  * ticks stamped exactly t0 count in the session statistics but|
//|    never trigger (O is the last of them): the scan is ts > t0.   |
//|                                                                  |
//| Output (common folder, subfolder f3\):                           |
//|   <InpName>.days.csv  day_key,ts_open,o,nsession,nmin,smin,smax, |
//|                       m20,trig_ts,decision,reason                 |
//|   <InpName>.events.csv / .costs.csv / .meta.csv as F2_Parity.    |
//+------------------------------------------------------------------+
#property strict


input string InpName          = "f3";       // output file prefix
input int    InpDigits        = 5;          // price digits of the symbol
input double InpContract      = 100000.0;   // contract size (units per lot)
input double InpLotStep       = 0.01;
input double InpLotMin        = 0.01;
input double InpLotMax        = 200.0;
input double InpLeverage      = 100.0;
input double InpStartBalance  = 10000.0;
input double InpRisk          = 0.01;
input int    InpSMed          = 7;          // frozen London-session median spread, points: the buffer b and the L3 unit
input int    InpCostMult      = 15;         // L3: skip when D < InpCostMult * InpSMed
input long   InpLateMs        = 300000;     // 5 minutes: gap look-around before a0
input int    InpMinMinutes    = 300;        // distinct UTC minutes with a session tick for the day to count
input double InpSpreadMult    = 1.0;        // spread multiplier of the stressed ticks (1.0: the ticks are raw)
input int    InpMNum          = 1;          // m = InpMNum / InpMDen in {1, 3/2, 2}
input int    InpMDen          = 1;
input int    InpM20Days       = 20;         // length of the session-range history
input long   InpTradeFromMsc  = 0;          // no entry on ticks stamped earlier (WARMUP_DATA)
input long   InpEndMsc        = 0;          // time_msc of the last tick of the test (0 = never ends)
input long   InpEndTicks      = 0;          // number of ticks of the test: the tick with this ordinal is the last one (0 = use InpEndMsc)
input string InpWindowsFile   = "";         // CSV day_key,a0_ms,a1_ms,e1_ms,exit_ms,dst_offset_min,rollover_ms in the common folder
input string InpGapsFile      = "";         // CSV start_msc,end_msc in the common folder (may be empty)
input string InpPolicyFile    = "";         // CSV time_msc,ordinal,code of refused ticks (empty = P0)
input bool   InpCommon        = true;       // FILE_COMMON

#include "VxCosts.mqh"

const long   MAGIC = 20261119;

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
int    g_nTpImproved = 0;       // target fills the tester gave at a better price than the target (booked at the target)
long   g_ticksSeen = 0;
long   g_firstMsc  = 0;
long   g_lastMsc   = 0;
bool   g_halt  = false;         // an ERROR was written: no further trading
bool   g_done  = false;         // the last tick has been processed

const long   SESSION_MS = 21600000;   // 6 hours

//--- day table
string g_key[];
long   g_t0[];
long   g_ex[];
long   g_rl[];                  // rollover_ms of the day (17:00 New York)
int    g_nDays = 0;
int    g_di    = 0;             // index of the day being processed

//--- history of session ranges (days with >= InpMinMinutes distinct minutes only)
long   g_hist[];
int    g_nh = 0;

//--- previous tick seen by the EA
bool   g_havePrev = false;
long   g_prevMsc  = 0;
long   g_prevRaw  = 0;          // raw bid (signal)

//--- state of the day being processed
long   g_nSess   = 0;           // ticks with t0 <= time < t0 + 6 h
long   g_nMin    = 0;           // distinct UTC minutes with a session tick
long   g_lastMin = -1;
long   g_sMin    = 0;
long   g_sMax    = 0;
bool   g_resolved = false;      // O has been looked up (first tick after t0, or the end of the data)
bool   g_haveO   = false;
long   g_oTs     = -1;
long   g_o       = 0;
bool   g_warm    = true;
long   g_m20     = 0;
long   g_thr     = 0;           // ceil(m * M20s): the trigger distance from O
bool   g_eligible = false;      // warm-up over and a fresh open tick: the trigger scan is on
bool   g_decided = false;       // trigger found (SKIP or ENTRY written)
string g_dec     = "NO_SIGNAL";
string g_rsn     = "";
long   g_trigTs  = -1;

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
long   g_target  = 0;
long   g_steps   = 0;
ulong  g_ticket  = 0;
long   g_entryBooked = 0;
long   g_openMsc     = 0;
long   g_posExit     = 0;       // exit_ms of the day that opened the position
long   g_posRoll     = 0;       // rollover_ms of the day that opened the position
double g_posMargin   = 0.0;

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
      Print("F3|ERROR|", row);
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
   string name = "f3\\" + InpName + "." + suffix + ".csv";
   int handle = FileOpen(name, flags);
   if(handle == INVALID_HANDLE)
      PrintFormat("F3|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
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
   ArrayResize(g_ex, 0);
   ArrayResize(g_rl, 0);
   g_nDays = 0;
   if(InpWindowsFile == "")
     {
      Print("F3|ERROR|InpWindowsFile is empty");
      return false;
     }
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpWindowsFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("F3|ERROR|cannot open windows file '%s', error %d", InpWindowsFile, GetLastError());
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
         PrintFormat("F3|ERROR|bad windows line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      const long t0 = StringToInteger(f[1]);
      const long ex = StringToInteger(f[3]);
      const long rl = StringToInteger(f[5]);
      if(!(t0 + SESSION_MS <= ex && prevExit < t0))
        {
         PrintFormat("F3|ERROR|windows line %d: need t0 + 6 h <= exit and the previous exit before t0", lineNo);
         ok = false;
         break;
        }
      prevExit = ex;
      ArrayResize(g_key, g_nDays + 1, 256);
      ArrayResize(g_t0, g_nDays + 1, 256);
      ArrayResize(g_ex, g_nDays + 1, 256);
      ArrayResize(g_rl, g_nDays + 1, 256);
      StringTrimLeft(f[0]);
      StringTrimRight(f[0]);
      g_key[g_nDays] = f[0];
      g_t0[g_nDays]  = t0;
      g_ex[g_nDays]  = ex;
      g_rl[g_nDays]  = rl;
      g_nDays++;
     }
   FileClose(h);
   if(ok && g_nDays == 0)
     {
      Print("F3|ERROR|the windows file has no day");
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
      PrintFormat("F3|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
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
         PrintFormat("F3|ERROR|bad gaps line %d: '%s'", lineNo, line);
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
      PrintFormat("F3|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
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
         PrintFormat("F3|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_polMsc);
      const long msc = StringToInteger(f[0]);
      const long ord = StringToInteger(f[1]);
      if(k > 0 && (msc < g_polMsc[k - 1] || (msc == g_polMsc[k - 1] && ord <= g_polOrd[k - 1])))
        {
         PrintFormat("F3|ERROR|policy line %d is not sorted/unique: '%s'", lineNo, line);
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
//--- balance += gross + swap - commission. ``limitFill``: a target fill is booked AT its price, no slippage (D-106).
void BookExit(const long tmsc, const long exitPx, const long spread, const bool limitFill)
  {
   const long exitBooked = limitFill ? exitPx : VxExecPrice(exitPx, g_pos < 0, spread);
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

void LogExit(const long tmsc, const long exitPx, const long spread, const string reason, const bool limitFill)
  {
   BookExit(tmsc, exitPx, spread, limitFill);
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
   LogExit(t.time_msc, px, SpreadPts(t), reason, false);
   return true;
  }

//+------------------------------------------------------------------+
//| position management on every tick: server stop / target, time    |
//| exit, end of the test                                            |
//+------------------------------------------------------------------+
void ManagePosition(const MqlTick &t, const long now, const bool lastTick)
  {
   if(g_pos == 0 || g_halt)
      return;
   const string side = g_pos > 0 ? "L" : "S";
   if(!PositionSelectByTicket(g_ticket))
     {
      //--- the server closed the position: it must have been the stop-loss or the take-profit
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
      const long reason = HistoryDealGetInteger(d, DEAL_REASON);
      if(reason != DEAL_REASON_SL && reason != DEAL_REASON_TP)
        {
         Fail(now, side, "UNEXPECTED_CLOSE_REASON:" + IntegerToString(reason));
         return;
        }
      const long dmsc = HistoryDealGetInteger(d, DEAL_TIME_MSC);
      const long dpx  = Pts(HistoryDealGetDouble(d, DEAL_PRICE));
      const bool late = dmsc >= g_posRoll;                                    // a label only
      if(reason == DEAL_REASON_TP)
        {
         //--- D-106: the target is a limit order, BOOKED at its price with no slippage and no price improvement. The tester
         //--- fills a take profit at the tick price when the tick jumped over the target (better for the trader): that deal
         //--- price may only be at or beyond the target, never worse, and the ledger books the target.
         if((g_pos > 0 && dpx < g_target) || (g_pos < 0 && dpx > g_target))
           {
            Fail(dmsc, side, "TP_FILL_WORSE_THAN_TARGET:" + IntegerToString(dpx));
            return;
           }
         if(dpx != g_target)
            g_nTpImproved++;
         Monitor(dmsc, g_pos > 0 ? Pts(t.bid) : Pts(t.ask));                  // the monitor reads the exit-side tick, not the limit
         LogExit(dmsc, g_target, SpreadPts(t), late ? "TP_DATA_DEFECT" : "TP", true);
        }
      else
        {
         Monitor(dmsc, dpx);
         LogExit(dmsc, dpx, SpreadPts(t), late ? "SL_DATA_DEFECT" : "SL", false);
        }
      return;
     }
   const long quote = g_pos > 0 ? Pts(t.bid) : Pts(t.ask);
   Monitor(now, quote);
   if(now >= g_posExit)
      CloseByMarket(t, now >= g_posRoll ? "DATA_DEFECT" : "TIME_EXIT");   // a label only
   else
      if(lastTick)
         CloseByMarket(t, "END_OF_TEST");
  }
//--- median of the last InpM20Days session ranges; an even count rounds half up in integers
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

//--- the day pointer has just moved (or the test starts): everything the trigger needs is fixed from the PREVIOUS days
void BeginDay()
  {
   g_nSess = 0;
   g_nMin = 0;
   g_lastMin = -1;
   g_sMin = 0;
   g_sMax = 0;
   g_resolved = false;
   g_haveO = false;
   g_oTs = -1;
   g_o = 0;
   g_eligible = false;
   g_decided = false;
   g_dec = "NO_SIGNAL";
   g_rsn = "";
   g_trigTs = -1;
   g_warm = (g_nh < InpM20Days);
   g_m20 = g_warm ? 0 : Median20();
   // ceil(num * M20s / den) in integers
   g_thr = ((long)InpMNum * g_m20 + (long)InpMDen - 1) / (long)InpMDen;
  }

//--- O = the last tick at or before t0 = the tick BEFORE the first tick after t0 (or the last tick of the test)
void ResolveOpen()
  {
   g_resolved = true;
   if(g_havePrev)
     {
      g_haveO = true;
      g_oTs = g_prevMsc;
      g_o = g_prevRaw;
     }
   if(g_warm)
      g_rsn = "WARMUP_M20";
   else
      if(!g_haveO || g_t0[g_di] - g_oTs > InpLateMs)
         g_rsn = "NO_OPEN";
      else
         g_eligible = true;
  }

//--- the day is over (first tick at or after t0 + 6 h, or the end of the data): its row, its range into the history
void FinishDay()
  {
   if(!g_decided && g_eligible)
      g_rsn = "NO_TRIGGER";
   Put(g_hDays, g_key[g_di] + "," + IntegerToString(g_oTs) + "," + IntegerToString(g_o) + "," + IntegerToString(g_nSess) + "," +
        IntegerToString(g_nMin) + "," + IntegerToString(g_sMin) + "," + IntegerToString(g_sMax) + "," +
        (g_warm ? "nan" : DoubleToString((double)g_m20, 6)) + "," + IntegerToString(g_trigTs) + "," + g_dec + "," + g_rsn);
   g_nDayRows++;
   if(g_nMin >= (long)InpMinMinutes)
     {
      ArrayResize(g_hist, g_nh + 1, 256);
      g_hist[g_nh] = g_sMax - g_sMin;
      g_nh++;
     }
   g_di++;
   if(g_di < g_nDays)
      BeginDay();
  }

//+------------------------------------------------------------------+
//| the trigger tick of the day: skip chain of the reference, entry  |
//+------------------------------------------------------------------+
void OnTrigger(const MqlTick &t, const long now, const bool isLong, const bool lastTick)
  {
   const int d = g_di;
   const string side = isLong ? "L" : "S";
   const long evBid = Pts(t.bid);
   const long evAsk = Pts(t.ask);
   const long fill  = isLong ? evAsk : evBid;
   const long dist  = ((long)InpMNum * g_m20 + (long)InpMDen) / (2 * (long)InpMDen);
   const long stop  = isLong ? fill - dist : fill + dist;
   const long target = g_o;
   long steps = 0;
   string skip = "";
   long skipStop = 0;
   if(now < InpTradeFromMsc)
      skip = "WARMUP_DATA";
   else
      if(lastTick)
         skip = "LAST_TICK";
      else
         if(InGap(g_t0[d] - InpLateMs - 1, now))
            skip = "SKIPPED_BLOCKED:gap";
         else
            if(g_blockedNow != 0)                                  // data policy (SS-35): the signal is dropped
               skip = "SKIPPED_BLOCKED:P" + IntegerToString(g_blockedNow);
            else
              {
               skipStop = stop;
               if(dist < (long)InpCostMult * (long)InpSMed)
                  skip = "SKIPPED_COST";
               else
                  if(dist <= 0 || (isLong ? (evBid <= stop || evBid >= target) : (evAsk >= stop || evAsk <= target)))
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
   g_decided = true;
   g_trigTs = now;
   if(skip != "")
     {
      const bool showSteps = (skip == "SKIPPED_SIZE" || skip == "SKIPPED_MARGIN");
      Ev(now, "SKIP", side, fill, skipStop, showSteps ? steps : 0, skip);
      g_dec = "SKIP";
      g_rsn = skip;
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
      req.sl           = PtsToPrice(stop);
      req.tp           = PtsToPrice(target);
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
      g_stop    = stop;
      g_target  = target;
      g_steps   = steps;
      g_ticket  = pid;
      g_entryBooked = VxExecPrice(px, isLong, SpreadPts(t));
      g_openMsc     = now;
      g_posExit     = g_ex[d];
      g_posRoll     = g_rl[d];
      g_posMargin   = (double)steps * InpLotStep * InpContract * (double)px / g_scale / InpLeverage;
      Ev(now, "ENTRY", side, px, stop, steps, "SIGNAL");
      g_dec = "ENTRY";
      g_rsn = "SIGNAL";
      Monitor(now, isLong ? evBid : evAsk);                           // the entry tick is part of the monitored span
     }
  }

//--- the tick (or the end of the data, eExists = false) moves the day pointer; a tick may finish several days
void DayStep(const MqlTick &t, const long now, const long raw, const bool eExists, const bool lastTick)
  {
   while(g_di < g_nDays && !g_halt)
     {
      const long t0 = g_t0[g_di];
      const long sEnd = t0 + SESSION_MS;
      if(eExists && now < t0)
         break;
      if(!g_resolved && (!eExists || now > t0))
        {
         ResolveOpen();
         //--- ticks stamped exactly t0 never trigger (the open tick is the last of them): the scan starts after t0 (D-109, L-6)
        }
      if(eExists && now >= t0 && now < sEnd)
        {
         if(g_nSess == 0)
           {
            g_sMin = raw;
            g_sMax = raw;
           }
         else
           {
            if(raw < g_sMin)
               g_sMin = raw;
            if(raw > g_sMax)
               g_sMax = raw;
           }
         const long minute = now / 60000;
         if(g_nSess == 0 || minute != g_lastMin)                   // time never goes backwards: a new value is a new minute
           {
            g_nMin++;
            g_lastMin = minute;
           }
         g_nSess++;
         if(now > t0 && g_eligible && !g_decided && (raw >= g_o + g_thr || raw <= g_o - g_thr))   // ticks at t0 never trigger (L-6)
              {
               OnTrigger(t, now, raw <= g_o - g_thr, lastTick);
               if(g_halt)
                  return;
              }
        }
      if(!eExists || now >= sEnd)
        {
         FinishDay();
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
      Print("F3|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpContract <= 0.0 || InpLotStep <= 0.0 || InpLotMin <= 0.0 ||
      InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0 || InpMNum <= 0 || InpMDen <= 0 || InpM20Days <= 0 ||
      InpLateMs <= 0 || InpCostMult < 0 || InpSMed < 0 || InpMinMinutes < 0)
     {
      Print("F3|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("F3|ERROR|a hedging account is required (closing by position ticket)");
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
   BeginDay();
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
   Put(g_hDays, "day_key,ts_open,o,nsession,nmin,smin,smax,m20,trig_ts,decision,reason");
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
   long rawBid = bid;                                          // raw bid (signal)
   if(!UnstressBid(bid, Pts(t.ask), rawBid))
     {
      Fail(now, "-", "UNSTRESS_FAILED");
      return;
     }
   ManagePosition(t, now, lastTick);                           // server stop / target, time exit, end of test
   if(!g_halt)
      DayStep(t, now, rawBid, true, lastTick);                 // open, session, trigger, entries
   g_havePrev = true;
   g_prevMsc  = now;
   g_prevRaw  = rawBid;
   if(!g_halt && lastTick)
     {
      DayStep(t, LONG_MAX, 0, false, true);                    // days with no tick after the last one (O may be this tick)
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
   int hm = FileOpen("f3\\" + InpName + ".meta.csv", flags);
   if(hm != INVALID_HANDLE)
     {
      FileWriteString(hm, "key,value\n");
      FileWriteString(hm, "ticks_seen," + IntegerToString(g_ticksSeen) + "\n");
      FileWriteString(hm, "first_msc," + IntegerToString(g_firstMsc) + "\n");
      FileWriteString(hm, "last_msc," + IntegerToString(g_lastMsc) + "\n");
      FileWriteString(hm, "end_reached," + (g_done ? "1" : "0") + "\n");
      FileWriteString(hm, "day_rows," + IntegerToString(g_nDayRows) + "\n");
      FileWriteString(hm, "errors," + IntegerToString(g_nErr) + "\n");
      FileWriteString(hm, "tp_price_improved," + IntegerToString(g_nTpImproved) + "\n");
      FileClose(hm);
     }
   PrintFormat("F3|SUMMARY|ticks=%I64d|days=%d|events=%d|errors=%d", g_ticksSeen, g_nDayRows, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
