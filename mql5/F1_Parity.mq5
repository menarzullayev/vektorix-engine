//+------------------------------------------------------------------+
//| F1_Parity.mq5                                                    |
//| EXECUTION-PARITY check for F1, the Asian-range breakout at the   |
//| London open (F1_F3_F4_SPEC_DRAFT v0.2, D-106).                   |
//| Not a profitability test: no profit or performance figure is     |
//| computed or printed. The EA only writes a decision log that must |
//| equal the engine-free Python reference (f1_reference.py).        |
//|                                                                  |
//| Strategy Tester only (refuses to run anywhere else). Hedging     |
//| account. The tester symbol carries no cost; costs (SS-50) live   |
//| in the private ledger (VxCosts.mqh).                             |
//|                                                                  |
//| Day table: InpWindowsFile (common folder) holds one line per     |
//| London trading day "day_key,a0_ms,a1_ms,e1_ms,exit_ms,           |
//| dst_offset_min,rollover_ms" produced by vektorix.backtest.       |
//| f1_windows. The EA computes no DST. All instants are on the tick |
//| clock (UTC ms).                                                  |
//|                                                                  |
//| Online form of the reference rules, per day (ticks as seen by    |
//| OnTick, in order):                                               |
//|  * range ticks: a0 <= time < a1; H / L = max / min of the RAW    |
//|    bid (recovered from the stressed tick, see UnstressBid); the  |
//|    day needs >= InpMinMinutes distinct UTC minutes with a range  |
//|    tick (else THIN_WINDOW), H == L is FLAT_RANGE;                |
//|  * trigger: the first tick with a1 <= time < e1 and RAW ASK >=   |
//|    H + b (long) or raw bid <= L - b (short), b = InpSMed (D-109);|
//|    both on one tick: long wins. The day is                      |
//|    decided on that very tick (SKIP or ENTRY); none: NO_BREAK on  |
//|    the first tick at or after e1 (or at the end of the data);    |
//|  * entry: market order on the trigger tick, server-side stop     |
//|    L - b / H + b, and for InpTp = 1 | 2 a server-side take profit |
//|    at fill +- InpTp * (H - L). No take profit for InpTp = 0.     |
//|    The target is a limit: booked AT the target, no slippage and  |
//|    no price improvement (a better tester fill is only counted);  |
//|  * exit: the server stop (EXIT SL), the server target (EXIT TP), |
//|    else the first tick with time >= exit_ms closes at market     |
//|    (TIME_EXIT), else the last tick of the test (END_OF_TEST).    |
//|    An exit at or after the day's rollover_ms is relabelled       |
//|    *DATA_DEFECT (a label only);                                  |
//|  * the last tick is the InpEndTicks-th tick received;            |
//|  * risk monitor: margin level <= 100 writes a RISK_ALERT event.  |
//|                                                                  |
//| Arithmetic contract as in F2_Parity: integer prices in points,   |
//| lot steps floor(risk*balance/(D*step_value)+1e-9), private       |
//| balance, same order of floating point operations.                |
//|                                                                  |
//| Output (common folder, subfolder f1\):                           |
//|   <InpName>.days.csv   day_key,nrange,nmin,h,l,trig_ts,decision, |
//|                        reason                                    |
//|   <InpName>.events.csv time_msc,kind,side,price,stop,steps,reason|
//|   <InpName>.costs.csv  time_msc,entry_slip,exit_slip,swap_weight,|
//|                        swap_usd,commission_usd                   |
//|   <InpName>.meta.csv   key,value (ticks seen, end flag, errors)  |
//+------------------------------------------------------------------+
#property strict

input string InpName          = "f1";       // output file prefix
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
input int    InpMinMinutes    = 300;        // distinct UTC minutes with a range tick for the day to count
input double InpSpreadMult    = 1.0;        // spread multiplier of the stressed ticks (1.0: the ticks are raw)
input int    InpTp            = 0;          // target in ranges: 0 = none, 1, 2
input long   InpTradeFromMsc  = 0;          // no entry on ticks stamped earlier (WARMUP_DATA)
input long   InpEndMsc        = 0;          // time_msc of the last tick of the test (0 = never ends)
input long   InpEndTicks      = 0;          // number of ticks of the test: the tick with this ordinal is the last one (0 = use InpEndMsc)
input string InpWindowsFile   = "";         // CSV day_key,a0_ms,a1_ms,e1_ms,exit_ms,dst_offset_min,rollover_ms in the common folder
input string InpGapsFile      = "";         // CSV start_msc,end_msc in the common folder (may be empty)
input string InpPolicyFile    = "";         // CSV time_msc,ordinal,code of refused ticks (empty = P0)
input bool   InpCommon        = true;       // FILE_COMMON

#include "VxCosts.mqh"

const long   MAGIC = 20261118;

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

//--- day table
string g_key[];
long   g_a0[];
long   g_a1[];
long   g_e1[];
long   g_ex[];
long   g_rl[];                  // rollover_ms of the day (17:00 New York)
int    g_nDays = 0;
int    g_di    = 0;             // index of the day being processed

//--- state of the day being processed
long   g_nRange  = 0;           // ticks with a0 <= time < a1
long   g_nMin    = 0;           // distinct UTC minutes with a range tick
long   g_lastMin = -1;
long   g_H       = 0;
long   g_L       = 0;
long   g_rawBidNow = 0;         // raw quotes of the tick being processed (D-109)
long   g_rawAskNow = 0;
bool   g_closed  = false;       // the first tick at or after a1 has been seen
string g_rangeReason = "";      // THIN_WINDOW | FLAT_RANGE | ""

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

//--- D-109 (audit M-1): the raw bid AND the raw ask behind a stressed tick (raw ask = raw bid + the unique raw spread)
bool UnstressQuotes(const long bidS, const long askS, long &rawBid, long &rawAsk)
  {
   rawBid = bidS;
   rawAsk = askS;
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
   rawBid = bidS + FloorHalf(sp - s);
   rawAsk = rawBid + s;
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
      Print("F1|ERROR|", row);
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
   string name = "f1\\" + InpName + "." + suffix + ".csv";
   int handle = FileOpen(name, flags);
   if(handle == INVALID_HANDLE)
      PrintFormat("F1|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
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

//--- day table: lines "day_key,a0_ms,a1_ms,e1_ms,exit_ms,dst_offset_min,rollover_ms" (a first line without numbers is the header)
bool LoadWindows()
  {
   ArrayResize(g_key, 0);
   ArrayResize(g_a0, 0);
   ArrayResize(g_a1, 0);
   ArrayResize(g_e1, 0);
   ArrayResize(g_ex, 0);
   ArrayResize(g_rl, 0);
   g_nDays = 0;
   if(InpWindowsFile == "")
     {
      Print("F1|ERROR|InpWindowsFile is empty");
      return false;
     }
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpWindowsFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("F1|ERROR|cannot open windows file '%s', error %d", InpWindowsFile, GetLastError());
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
      bool good = (n == 7);
      if(good)
        {
         for(int j = 1; j < 7; j++)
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
         PrintFormat("F1|ERROR|bad windows line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      const long a0 = StringToInteger(f[1]);
      const long a1 = StringToInteger(f[2]);
      const long e1 = StringToInteger(f[3]);
      const long ex = StringToInteger(f[4]);
      const long rl = StringToInteger(f[6]);
      if(!(a0 < a1 && a1 < e1 && e1 < ex && prevExit < a0))
        {
         PrintFormat("F1|ERROR|windows line %d: need a0 < a1 < e1 < exit and the previous exit before a0", lineNo);
         ok = false;
         break;
        }
      prevExit = ex;
      ArrayResize(g_key, g_nDays + 1, 256);
      ArrayResize(g_a0, g_nDays + 1, 256);
      ArrayResize(g_a1, g_nDays + 1, 256);
      ArrayResize(g_e1, g_nDays + 1, 256);
      ArrayResize(g_ex, g_nDays + 1, 256);
      ArrayResize(g_rl, g_nDays + 1, 256);
      StringTrimLeft(f[0]);
      StringTrimRight(f[0]);
      g_key[g_nDays] = f[0];
      g_a0[g_nDays]  = a0;
      g_a1[g_nDays]  = a1;
      g_e1[g_nDays]  = e1;
      g_ex[g_nDays]  = ex;
      g_rl[g_nDays]  = rl;
      g_nDays++;
     }
   FileClose(h);
   if(ok && g_nDays == 0)
     {
      Print("F1|ERROR|the windows file has no day");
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
      PrintFormat("F1|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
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
         PrintFormat("F1|ERROR|bad gaps line %d: '%s'", lineNo, line);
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
      PrintFormat("F1|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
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
         PrintFormat("F1|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_polMsc);
      const long msc = StringToInteger(f[0]);
      const long ord = StringToInteger(f[1]);
      if(k > 0 && (msc < g_polMsc[k - 1] || (msc == g_polMsc[k - 1] && ord <= g_polOrd[k - 1])))
        {
         PrintFormat("F1|ERROR|policy line %d is not sorted/unique: '%s'", lineNo, line);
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

string RangeReason()
  {
   if(g_nMin < (long)InpMinMinutes)
      return "THIN_WINDOW";
   if(g_H == g_L)
      return "FLAT_RANGE";
   return "";
  }

void FinishDay(const long trigTs, const string decision, const string reason)
  {
   Put(g_hDays, g_key[g_di] + "," + IntegerToString(g_nRange) + "," + IntegerToString(g_nMin) + "," + IntegerToString(g_H) + "," +
        IntegerToString(g_L) + "," + IntegerToString(trigTs) + "," + decision + "," + reason);
   g_nDayRows++;
  }

void NextDay()
  {
   g_di++;
   g_nRange = 0;
   g_nMin   = 0;
   g_lastMin = -1;
   g_H = 0;
   g_L = 0;
   g_closed = false;
   g_rangeReason = "";
  }

//+------------------------------------------------------------------+
//| the trigger tick of the day: skip chain of the reference, entry  |
//+------------------------------------------------------------------+
void OnTrigger(const MqlTick &t, const long now, const bool isLong, const bool lastTick)
  {
   const int d = g_di;
   const long b = (long)InpSMed;
   const string side = isLong ? "L" : "S";
   const long evBid = Pts(t.bid);
   const long evAsk = Pts(t.ask);
   const long fill  = isLong ? evAsk : evBid;
   const long stop  = isLong ? g_L - b : g_H + b;
   const long dist  = isLong ? fill - stop : stop - fill;
   const long distRaw = isLong ? g_rawAskNow - stop : stop - g_rawBidNow;   // L3 on the RAW fill (D-109, Q-7)
   const long rng   = g_H - g_L;
   const long target = (InpTp == 0) ? 0 : (isLong ? fill + (long)InpTp * rng : fill - (long)InpTp * rng);
   long steps = 0;
   string skip = "";
   long skipStop = 0;
   string decision = "SKIP";
   string reason = "";
   if(now < InpTradeFromMsc)
      skip = "WARMUP_DATA";
   else
      if(lastTick)
         skip = "LAST_TICK";
      else
         if(InGap(g_a0[d] - InpLateMs - 1, now))
            skip = "SKIPPED_BLOCKED:gap";
         else
            if(g_blockedNow != 0)                                  // data policy (SS-35): the signal is dropped
               skip = "SKIPPED_BLOCKED:P" + IntegerToString(g_blockedNow);
            else
              {
               skipStop = stop;
               if(distRaw < (long)InpCostMult * (long)InpSMed)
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
      Ev(now, "SKIP", side, fill, skipStop, showSteps ? steps : 0, skip);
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
      req.sl           = PtsToPrice(stop);
      req.tp           = (InpTp == 0) ? 0.0 : PtsToPrice(target);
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
      decision = "ENTRY";
      reason = "SIGNAL";
      Monitor(now, isLong ? evBid : evAsk);                           // the entry tick is part of the monitored span
     }
   FinishDay(now, decision, reason);
  }

//--- the tick (or the end of the data, eExists = false) moves the day pointer; a tick may finish several days
void DayStep(const MqlTick &t, const long now, const long raw, const bool eExists, const bool lastTick)
  {
   while(g_di < g_nDays && !g_halt)
     {
      if(!eExists)
        {
         const string rr = RangeReason();                          // statistics of whatever ticks the day got
         FinishDay(-1, "NO_SIGNAL", rr != "" ? rr : "NO_BREAK");
         NextDay();
         continue;
        }
      const long a0 = g_a0[g_di];
      const long a1 = g_a1[g_di];
      const long e1 = g_e1[g_di];
      if(now < a0)
         break;
      if(now < a1)
        {
         if(g_nRange == 0)
           {
            g_H = raw;
            g_L = raw;
           }
         else
           {
            if(raw > g_H)
               g_H = raw;
            if(raw < g_L)
               g_L = raw;
           }
         const long minute = now / 60000;
         if(g_nRange == 0 || minute != g_lastMin)                  // time never goes backwards: a new value is a new minute
           {
            g_nMin++;
            g_lastMin = minute;
           }
         g_nRange++;
         break;
        }
      if(!g_closed)
        {
         g_closed = true;
         g_rangeReason = RangeReason();
        }
      if(g_rangeReason != "")
        {
         FinishDay(-1, "NO_SIGNAL", g_rangeReason);
         NextDay();
         continue;
        }
      if(now < e1)
        {
         const long b = (long)InpSMed;
         if(g_rawAskNow >= g_H + b || raw <= g_L - b)            // long: raw ask; short: raw bid (both: long wins)
           {
            OnTrigger(t, now, g_rawAskNow >= g_H + b, lastTick);
            if(g_halt)
               return;
            NextDay();
            continue;
           }
         break;
        }
      FinishDay(-1, "NO_SIGNAL", "NO_BREAK");
      NextDay();
     }
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("F1|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpContract <= 0.0 || InpLotStep <= 0.0 || InpLotMin <= 0.0 ||
      InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0 || InpTp < 0 || InpTp > 2 ||
      InpLateMs <= 0 || InpCostMult < 0 || InpSMed < 0 || InpMinMinutes < 0)
     {
      Print("F1|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("F1|ERROR|a hedging account is required (closing by position ticket)");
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
   Put(g_hDays, "day_key,nrange,nmin,h,l,trig_ts,decision,reason");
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
   long rawAsk = Pts(t.ask);
   if(!UnstressQuotes(bid, Pts(t.ask), rawBid, rawAsk))
     {
      Fail(now, "-", "UNSTRESS_FAILED");
      return;
     }
   g_rawBidNow = rawBid;
   g_rawAskNow = rawAsk;
   ManagePosition(t, now, lastTick);                           // server stop / target, time exit, end of test
   if(!g_halt)
      DayStep(t, now, rawBid, true, lastTick);                 // range, trigger, entries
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
   int hm = FileOpen("f1\\" + InpName + ".meta.csv", flags);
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
   PrintFormat("F1|SUMMARY|ticks=%I64d|days=%d|events=%d|errors=%d", g_ticksSeen, g_nDayRows, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
