//+------------------------------------------------------------------+
//| F4_Parity.mq5                                                    |
//| EXECUTION-PARITY check for F4, the in-week trend closed on       |
//| Friday (F1_F3_F4_SPEC_DRAFT v0.2, D-106).                        |
//| Not a profitability test: no profit or performance figure is     |
//| computed or printed. The EA only writes a decision log that must |
//| equal the engine-free Python reference (f4_reference.py).        |
//|                                                                  |
//| Strategy Tester only. Hedging account. Costs (SS-50) live in the|
//| private ledger (VxCosts.mqh); the swap is booked for every       |
//| rollover crossed. Day table (InpWindowsFile): the F2 table plus  |
//| reopen_ms, week_exit_ms, holiday_week, entry_day, all taken from |
//| f4_reference (calendar, ISO weeks and the gold reopen are not    |
//| recomputed here):                                                |
//| "day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms,         |
//|  reopen_ms,week_exit_ms,holiday_week,entry_day".                 |
//|                                                                  |
//| Online form of the reference rules:                              |
//|  * D1 bar of day i = ticks with rollover[i-1] < time <=          |
//|    rollover[i] (raw bid H, L, C); no tick: NO_BAR. It closes on  |
//|    the first tick after its rollover (or at the end of the data);|
//|  * TR from the second bar; ATR = Wilder(20) in fixed point 1e-6  |
//|    (long integers: (sum*1e6+10)/20, then (19*A+TR*1e6+10)/20);   |
//|    D = (2*A + 500000) / 1e6. R = C_d - C_(d-N), N = InpN;        |
//|    WARMUP_BARS until max(N,20)+1 closes;                         |
//|  * entry only after a Monday..Wednesday bar and when flat, on the|
//|    first tick at or after reopen_ms, within InpLateMs of it      |
//|    (else SKIPPED_BLOCKED:late). Market order with a server stop, |
//|    no target. The entry is executed on its own tick, after the   |
//|    bars that tick completes were judged;                         |
//|  * exit: server stop (SL), the opposite signal (SIGNAL_EXIT, at  |
//|    the first tick at or after the reopen of the bar that gave it |
//|    - judged with the position as it was at the rollover), the    |
//|    weekly time exit at week_exit_ms (TIME_EXIT), the last tick   |
//|    (END_OF_TEST). A time or signal exit more than InpLateMs after|
//|    its planned instant is DATA_DEFECT, whatever the catalogue    |
//|    says (D-109); a stop is never relabelled;                     |
//|  * the day row of an entry candidate is written when the entry   |
//|    is settled.                                                   |
//|                                                                  |
//| Output (common folder, subfolder f4\):                           |
//|   <InpName>.days.csv  day_key,n_bar,h,l,c,tr,atr_fp,r,decision, |
//|                       reason                                     |
//|   <InpName>.events.csv / .costs.csv / .meta.csv as F2_Parity.    |
//+------------------------------------------------------------------+
#property strict


input string InpName          = "f4";       // output file prefix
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
input long   InpLateMs        = 300000;     // 5 minutes: latest entry / exit tick after its planned instant, gap look-around
input double InpSpreadMult    = 1.0;        // spread multiplier of the stressed ticks (1.0: the ticks are raw)
input int    InpN             = 10;         // signal look-back in bars: 10, 20 or 60
input long   InpTradeFromMsc  = 0;          // no entry on ticks stamped earlier (WARMUP_DATA)
input long   InpEndMsc        = 0;          // time_msc of the last tick of the test (0 = never ends)
input long   InpEndTicks      = 0;          // number of ticks of the test: the tick with this ordinal is the last one (0 = use InpEndMsc)
input string InpWindowsFile   = "";         // CSV day_key,a0_ms,a1_ms,e1_ms,exit_ms,dst_offset_min,rollover_ms in the common folder
input string InpGapsFile      = "";         // CSV start_msc,end_msc in the common folder (may be empty)
input string InpPolicyFile    = "";         // CSV time_msc,ordinal,code of refused ticks (empty = P0)
input bool   InpCommon        = true;       // FILE_COMMON

#include "VxCosts.mqh"

const long   MAGIC = 20261120;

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

//--- day table (the F2 table plus reopen, weekly exit, holiday week and entry day, all computed by f4_reference)
string g_key[];
long   g_rl[];                  // rollover_ms: the close of the D1 bar of the day
long   g_reo[];                 // reopen_ms: the earliest entry tick of an entry made on the close of that bar
long   g_wex[];                 // week_exit_ms: exit of the last table day of the ISO week of the day
int    g_hol[];                 // 1 = SKIPPED_HOLIDAY_WEEK
int    g_eday[];                // 1 = Monday .. Wednesday
int    g_nDays = 0;
int    g_di    = 0;             // index of the bar being accumulated

//--- the D1 bar being accumulated (raw bid)
long   g_nBar = 0;
long   g_H    = 0;
long   g_L    = 0;
long   g_C    = 0;

//--- closes, true ranges, Wilder ATR in fixed point 1e-6
long   g_closes[];
int    g_nc    = 0;
int    g_nTr   = 0;
long   g_trSum = 0;
long   g_atr   = -1;

//--- the entry waiting for its tick (decided at a bar close, executed on the first tick at or after reopen)
bool   g_pend     = false;
int    g_pDay     = 0;
bool   g_pLong    = false;
long   g_pAtr     = 0;
string g_pRow     = "";         // the days row up to the reason: day_key .. r
//--- the signal exit waiting for its tick
bool   g_pexit    = false;
long   g_pexitReo = 0;

//--- previous tick seen by the EA (stressed quotes)
bool   g_havePrev = false;
long   g_prevMsc  = 0;
long   g_prevBid  = 0;
long   g_prevAsk  = 0;

const long ATR_DAYS = 20;
const long FPX      = 1000000;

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
      Print("F4|ERROR|", row);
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
   string name = "f4\\" + InpName + "." + suffix + ".csv";
   int handle = FileOpen(name, flags);
   if(handle == INVALID_HANDLE)
      PrintFormat("F4|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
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
//--- day table: "day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms,reopen_ms,week_exit_ms,holiday_week,entry_day"
bool LoadWindows()
  {
   ArrayResize(g_key, 0);
   ArrayResize(g_rl, 0);
   ArrayResize(g_reo, 0);
   ArrayResize(g_wex, 0);
   ArrayResize(g_hol, 0);
   ArrayResize(g_eday, 0);
   g_nDays = 0;
   if(InpWindowsFile == "")
     {
      Print("F4|ERROR|InpWindowsFile is empty");
      return false;
     }
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpWindowsFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("F4|ERROR|cannot open windows file '%s', error %d", InpWindowsFile, GetLastError());
      return false;
     }
   int lineNo = 0;
   bool ok = true;
   long prevRoll = -1;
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
      bool good = (n == 10);
      if(good)
        {
         for(int j = 1; j < 10; j++)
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
         PrintFormat("F4|ERROR|bad windows line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      const long rl = StringToInteger(f[5]);
      if(!(prevRoll < rl))
        {
         PrintFormat("F4|ERROR|windows line %d: rollovers must increase", lineNo);
         ok = false;
         break;
        }
      prevRoll = rl;
      ArrayResize(g_key, g_nDays + 1, 256);
      ArrayResize(g_rl, g_nDays + 1, 256);
      ArrayResize(g_reo, g_nDays + 1, 256);
      ArrayResize(g_wex, g_nDays + 1, 256);
      ArrayResize(g_hol, g_nDays + 1, 256);
      ArrayResize(g_eday, g_nDays + 1, 256);
      StringTrimLeft(f[0]);
      StringTrimRight(f[0]);
      g_key[g_nDays]  = f[0];
      g_rl[g_nDays]   = rl;
      g_reo[g_nDays]  = StringToInteger(f[6]);
      g_wex[g_nDays]  = StringToInteger(f[7]);
      g_hol[g_nDays]  = (int)StringToInteger(f[8]);
      g_eday[g_nDays] = (int)StringToInteger(f[9]);
      g_nDays++;
     }
   FileClose(h);
   if(ok && g_nDays == 0)
     {
      Print("F4|ERROR|the windows file has no day");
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
      PrintFormat("F4|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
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
         PrintFormat("F4|ERROR|bad gaps line %d: '%s'", lineNo, line);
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
      PrintFormat("F4|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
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
         PrintFormat("F4|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_polMsc);
      const long msc = StringToInteger(f[0]);
      const long ord = StringToInteger(f[1]);
      if(k > 0 && (msc < g_polMsc[k - 1] || (msc == g_polMsc[k - 1] && ord <= g_polOrd[k - 1])))
        {
         PrintFormat("F4|ERROR|policy line %d is not sorted/unique: '%s'", lineNo, line);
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
//| position management on every tick: server stop, signal exit,     |
//| weekly time exit. END_OF_TEST is EndOfTest (after the day logic) |
//+------------------------------------------------------------------+
void ManagePosition(const MqlTick &t, const long now)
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
      const long reason = HistoryDealGetInteger(d, DEAL_REASON);
      if(reason != DEAL_REASON_SL)
        {
         Fail(now, side, "UNEXPECTED_CLOSE_REASON:" + IntegerToString(reason));
         return;
        }
      const long dmsc = HistoryDealGetInteger(d, DEAL_TIME_MSC);
      const long dpx  = Pts(HistoryDealGetDouble(d, DEAL_PRICE));
      Monitor(dmsc, dpx);
      LogExit(dmsc, dpx, SpreadPts(t), "SL", false);                  // a stop is never relabelled (D-109, M-3)
      g_pexit = false;
      return;
     }
   const long quote = g_pos > 0 ? Pts(t.bid) : Pts(t.ask);
   Monitor(now, quote);
   if(g_pexit && now >= g_pexitReo)
     {
      const bool lateExit = (now - g_pexitReo > InpLateMs);
      if(CloseByMarket(t, lateExit ? "DATA_DEFECT" : "SIGNAL_EXIT"))
         g_pexit = false;
      return;
     }
   if(now >= g_posExit)
     {
      const bool lateExit = (now - g_posExit > InpLateMs);
      if(CloseByMarket(t, lateExit ? "DATA_DEFECT" : "TIME_EXIT"))
         g_pexit = false;
     }
  }

void EndOfTest(const MqlTick &t)
  {
   if(g_pos != 0 && !g_halt)
     {
      if(CloseByMarket(t, "END_OF_TEST"))
         g_pexit = false;
     }
  }

//--- the entry: skip chain of the reference on the entry candidate tick (exists = false: no tick at or after reopen, the
//--- last tick stands in as the candidate and the skip is LAST_TICK)
void ResolveEntry(const MqlTick &t, const long now, const bool exists, const bool lastTick)
  {
   g_pend = false;
   const int d = g_pDay;
   const bool isLong = g_pLong;
   const string side = isLong ? "L" : "S";
   const long evMsc = exists ? now : g_prevMsc;
   const long evBid = exists ? Pts(t.bid) : g_prevBid;
   const long evAsk = exists ? Pts(t.ask) : g_prevAsk;
   const long fill  = isLong ? evAsk : evBid;
   const long dist  = (2 * g_pAtr + FPX / 2) / FPX;
   const long stop  = isLong ? fill - dist : fill + dist;
   const long reo   = g_reo[d];
   long steps = 0;
   string skip = "";
   long skipStop = 0;
   if(evMsc < InpTradeFromMsc)
      skip = "WARMUP_DATA";
   else
      if(!exists || lastTick)
         skip = "LAST_TICK";
      else
         if(g_hol[d] != 0)
            skip = "SKIPPED_HOLIDAY_WEEK";
         else
            if(InGap(g_rl[d] - InpLateMs - 1, (now - reo <= InpLateMs) ? now : reo + InpLateMs))
               skip = "SKIPPED_BLOCKED:gap";
            else
               if(now - reo > InpLateMs)
                  skip = "SKIPPED_BLOCKED:late";
               else
                  if(g_blockedNow != 0)                              // data policy (SS-35): the signal is dropped
                     skip = "SKIPPED_BLOCKED:P" + IntegerToString(g_blockedNow);
                  else
                    {
                     skipStop = stop;
                     if(dist < (long)InpCostMult * (long)InpSMed)
                        skip = "SKIPPED_COST";
                     else
                        if(dist <= 0 || (isLong ? evBid <= stop : evAsk >= stop))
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
      Put(g_hDays, g_pRow + ",SKIP," + skip);
      g_nDayRows++;
      return;
     }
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
   g_stop    = stop;
   g_steps   = steps;
   g_ticket  = pid;
   g_entryBooked = VxExecPrice(px, isLong, SpreadPts(t));
   g_openMsc     = now;
   g_posExit     = g_wex[d];
   g_pexit       = false;
   g_posMargin   = (double)steps * InpLotStep * InpContract * (double)px / g_scale / InpLeverage;
   Ev(now, "ENTRY", side, px, stop, steps, "SIGNAL");
   Put(g_hDays, g_pRow + ",ENTRY,SIGNAL");
   g_nDayRows++;
   Monitor(now, isLong ? evBid : evAsk);                           // the entry tick is part of the monitored span
  }

long Max3(const long a, const long b, const long c)
  {
   return MathMax(a, MathMax(b, c));
  }

//--- the D1 bar of day g_di is complete (a tick after its rollover, or the end of the data)
void CloseBar()
  {
   const int d = g_di;
   const string key = g_key[d];
   if(g_nBar == 0)
     {
      Put(g_hDays, key + ",0,0,0,0,0," + IntegerToString(g_atr) + ",0,NO_SIGNAL,NO_BAR");
      g_nDayRows++;
      return;
     }
   const long hh = g_H;
   const long ll = g_L;
   const long cc = g_C;
   long tr = 0;
   if(g_nc > 0)
     {
      const long pc = g_closes[g_nc - 1];
      tr = Max3(hh - ll, LAbs(hh - pc), LAbs(ll - pc));         // maximum of the three
      g_nTr++;
      g_trSum += tr;
      if(g_nTr == ATR_DAYS)
         g_atr = (g_trSum * FPX + ATR_DAYS / 2) / ATR_DAYS;
      else
         if(g_nTr > ATR_DAYS)
            g_atr = ((ATR_DAYS - 1) * g_atr + tr * FPX + ATR_DAYS / 2) / ATR_DAYS;
     }
   ArrayResize(g_closes, g_nc + 1, 256);
   g_closes[g_nc] = cc;
   g_nc++;
   const long need = (long)MathMax(InpN, (int)ATR_DAYS) + 1;
   long r = 0;
   string decision = "NO_SIGNAL";
   string reason = "";
   if((long)g_nc < need || g_atr < 0)
      reason = "WARMUP_BARS";
   else
     {
      r = cc - g_closes[g_nc - 1 - InpN];
      if(g_pos != 0)
        {
         if(r != 0 && ((r > 0) != (g_pos > 0)))                     // opposite signal: leave at the first tick at or after reopen
           {
            g_pexit = true;
            g_pexitReo = g_reo[d];
           }
         reason = "IN_POSITION";
        }
      else
         if(g_eday[d] == 0)
            reason = "NOT_ENTRY_DAY";
         else
            if(r == 0)
               reason = "R_ZERO";
            else
               decision = "SIGNAL";
     }
   const string prefix = key + "," + IntegerToString(g_nBar) + "," + IntegerToString(hh) + "," + IntegerToString(ll) + "," +
                         IntegerToString(cc) + "," + IntegerToString(tr) + "," + IntegerToString(g_atr) + "," + IntegerToString(r);
   if(decision == "SIGNAL")
     {
      g_pend = true;
      g_pDay = d;
      g_pLong = (r > 0);
      g_pAtr = g_atr;
      g_pRow = prefix;
     }
   else
     {
      Put(g_hDays, prefix + "," + decision + "," + reason);
      g_nDayRows++;
     }
  }

void NextBar()
  {
   g_di++;
   g_nBar = 0;
   g_H = 0;
   g_L = 0;
   g_C = 0;
  }

//--- bars completed by this tick (now > rollover), oldest first. An entry or a signal exit of an EARLIER bar that is due on this
//--- tick is settled first (a data hole can put the tick after several rollovers); the position is otherwise judged as it was at
//--- the rollover, i.e. before this tick is managed.
void CloseBars(const MqlTick &t, const long now, const bool lastTick)
  {
   while(g_di < g_nDays && !g_halt && now > g_rl[g_di])
     {
      if(g_pexit && now >= g_pexitReo)
         ManagePosition(t, now);
      if(g_pend && now >= g_reo[g_pDay] && !g_halt)
         ResolveEntry(t, now, true, lastTick);
      if(g_halt)
         return;
      CloseBar();
      NextBar();
     }
  }

//--- the last tick has been processed: the remaining bars close on whatever they hold; an entry then has no tick (LAST_TICK)
void EndOfData(const MqlTick &t)
  {
   if(g_pend && !g_halt)
      ResolveEntry(t, 0, false, true);
   while(g_di < g_nDays && !g_halt)
     {
      CloseBar();
      NextBar();
      if(g_pend && !g_halt)
         ResolveEntry(t, 0, false, true);
     }
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("F4|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpContract <= 0.0 || InpLotStep <= 0.0 || InpLotMin <= 0.0 ||
      InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0 || (InpN != 10 && InpN != 20 && InpN != 60) ||
      InpLateMs <= 0 || InpCostMult < 0 || InpSMed < 0)
     {
      Print("F4|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("F4|ERROR|a hedging account is required (closing by position ticket)");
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
   Put(g_hDays, "day_key,n_bar,h,l,c,tr,atr_fp,r,decision,reason");
   Put(g_hEv, "time_msc,kind,side,price,stop,steps,reason");
   Put(g_hCost, "time_msc,entry_slip,exit_slip,swap_weight,swap_usd,commission_usd");
   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+//+------------------------------------------------------------------+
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
   //--- order matters: the bars this tick completes are judged with the position as it was at their rollover (before this tick
   //--- is managed), then the position is managed, then an entry due on this tick is made, then the tick joins its own bar
   CloseBars(t, now, lastTick);
   if(!g_halt)
      ManagePosition(t, now);
   if(!g_halt && g_pend && now >= g_reo[g_pDay])
      ResolveEntry(t, now, true, lastTick);
   if(!g_halt && g_di < g_nDays && now <= g_rl[g_di])
     {
      if(g_nBar == 0)
        {
         g_H = rawBid;
         g_L = rawBid;
        }
      else
        {
         if(rawBid > g_H)
            g_H = rawBid;
         if(rawBid < g_L)
            g_L = rawBid;
        }
      g_C = rawBid;
      g_nBar++;
     }
   g_havePrev = true;
   g_prevMsc  = now;
   g_prevBid  = bid;
   g_prevAsk  = Pts(t.ask);
   if(!g_halt && lastTick)
     {
      EndOfData(t);                                            // bars with no tick after the last one; entries: LAST_TICK
      EndOfTest(t);                                            // the position (as the reference saw it) leaves on the last tick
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
   int hm = FileOpen("f4\\" + InpName + ".meta.csv", flags);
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
   PrintFormat("F4|SUMMARY|ticks=%I64d|days=%d|events=%d|errors=%d", g_ticksSeen, g_nDayRows, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
