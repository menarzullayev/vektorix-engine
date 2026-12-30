//+------------------------------------------------------------------+
//| Troika_Parity.mq5                                                |
//| EXECUTION-PARITY check for the Troika contract                   |
//| (STRATEGY_SPECIFICATIONS section 2, four variants: ADR method    |
//| D1/H1 x exit TP1/TP3). Not a profitability test: no profit or   |
//| performance figure is computed or printed. The EA only writes a  |
//| decision log that must equal the engine-free Python reference    |
//| (troika_reference.py) and the NautilusTrader implementation.     |
//|                                                                  |
//| Strategy Tester only (refuses to run anywhere else). The tester  |
//| itself charges nothing: costs (SS-50, VxCosts.mqh) live in the   |
//| EA's private ledger only. Hedging account.                       |
//|                                                                  |
//| H1 bars are built here from BID ticks (SymbolInfoTick in OnTick),|
//| bar id = time_msc / (InpFrameSec*1000). D1 bars (ADR source) are |
//| built from BID ticks too, but their day boundaries come from a   |
//| file (InpDaysFile, one boundary_msc per line, ascending, on the  |
//| tick clock): day id of a tick = number of boundaries <= time_msc.|
//| No CopyRates, iMA/iATR, iHighest, no dependence on chart period.|
//|                                                                  |
//| Order of events on a tick (reference, SS-11):                    |
//|   1. D1 bar close (first tick of a later day id)                 |
//|   2. H1 bar close and evaluation of the signal (position state   |
//|      is the one BEFORE this tick)                                |
//|   3. protective block of the open position: break-even (MODIFY,  |
//|      TRADE_ACTION_SLTP), then SL, then TP. SL and TP are server  |
//|      side: a vanished position is detected from the deal history |
//|      before anything else of the tick. If the server closed the  |
//|      position on TP while break-even was still pending, the      |
//|      MODIFY row is written first (reference order), then EXIT.   |
//|      Not run on the tick that opens the position.                |
//|   4. entry (market deal with server SL and TP attached)          |
//|   5. last tick: market close by ticket (END_OF_TEST)             |
//|                                                                  |
//| LIMITATION: ticks may share one time_msc and OnTick may run once |
//| for several of them. The EA processes what SymbolInfoTick gives; |
//| the comparison therefore works on time stamps, not tick indices. |
//| The gap rule uses the time_msc of the previous tick THE EA SAW.  |
//|                                                                  |
//| Arithmetic contract (identical operation order to the Python     |
//| reference): integer prices in points, ADR = integer sum / 8      |
//| (exact), tp_dist = floor(k*adr + 0.5), step = floor(adr/3.0 +    |
//| 0.5), lot steps floor(risk*balance/(distance*step_value) + 1e-9),|
//| private balance ledger, private margin check.                    |
//|                                                                  |
//| Costs (SS-50): every execution is BOOKED at VxExecPrice(raw deal |
//| price, buy, ask-bid points of the tick OnTick is processing);    |
//| levels, sizing distance, margin and the logged prices stay RAW.  |
//| On a close: balance += side*(exit_booked-entry_booked)*steps*sv  |
//| + swap - commission (this order). The break-even MODIFY is not an|
//| execution and costs nothing.                                     |
//| Data policy (7.6, SS-35): InpPolicyFile (common folder, empty =  |
//| P0) holds one line per REFUSED tick, "time_msc,ordinal,code",    |
//| sorted, code 1..3; ordinal is the 0-based position of the tick   |
//| among ticks sharing that time_msc. The EA counts the ordinal     |
//| itself from the ticks it receives and refuses only a NEW ENTRY   |
//| (SKIPPED_BLOCKED:P<code>), immediately after the gap check and   |
//| before SKIPPED_CONTIGUITY; the signal is dropped. Break-even,    |
//| SL, TP and the end-of-test close are never affected. A listed    |
//| tick the EA never saw writes ERROR POLICY_TICK_MISSED.           |
//| SS-49: no entry when the stop is already reached on the entry    |
//| tick (long bid <= SL, short ask >= SL): SKIPPED_BEYOND_LEVEL.    |
//|                                                                  |
//| Output (common folder, subfolder turtle\):                       |
//|   <InpName>.bars.csv    open_msc,o,h,l,c,adr,pattern,signal      |
//|   <InpName>.events.csv  time_msc,kind,side,price,stop,steps,     |
//|                         reason,tp,deal_price                     |
//|   <InpName>.costs.csv   time_msc,entry_slip,exit_slip,           |
//|                         swap_weight,swap_usd,commission_usd      |
//+------------------------------------------------------------------+
#property strict

#include "VxCosts.mqh"

input string InpName          = "troika";   // output file prefix
input int    InpDigits        = 5;          // price digits of the symbol
input int    InpFrameSec      = 3600;       // signal timeframe: 3600 = H1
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
input string InpAdrMethod     = "D1";       // "D1" (8 completed days) | "H1" (192 H1 bars x 24)
input int    InpExitTp        = 1;          // 1 = TP1 (1 x ADR), 3 = TP3 (3 x ADR)
input int    InpSlBufferPoints = 20;        // stop buffer in points (20 = 2 pip on 5 digits, 200 on gold)
input string InpDaysFile      = "";         // CSV boundary_msc, one per line, ascending, tick clock
input bool   InpLogTpAtLevel  = true;       // log the TP level as exit price (real deal price in deal_price)

//--- contract constants (reference: ADR_D1_DAYS, ADR_H1_BARS, PATTERN_BARS, STEP_DIV)
const int    ADR_D1_DAYS = 8;
const int    ADR_H1_BARS = 192;
const int    PATTERN_BARS = 4;
const double STEP_DIV    = 3.0;
const long   MAGIC       = 20261116;

//--- derived constants
double g_scale      = 1.0;      // 10^digits
double g_step_value = 0.0;      // contract_size * lot_step / 10^digits
long   g_frame_ms   = 0;
bool   g_useD1      = true;
int    g_warmH1     = 4;

//--- files and counters
int    g_hBars = INVALID_HANDLE;
int    g_hEv   = INVALID_HANDLE;
int    g_hCost = INVALID_HANDLE;
int    g_nBars = 0;
int    g_nEv   = 0;
int    g_nErr  = 0;
bool   g_halt  = false;         // an ERROR was written: no further trading
bool   g_done  = false;         // the last tick has been processed

//--- data policy: refused ticks (sorted by time_msc, ordinal) and the cursor over them
long   g_polMsc[];
long   g_polOrd[];
int    g_polCode[];
int    g_polCur   = 0;
bool   g_ordHave  = false;      // an ordinal counter exists
long   g_ordMsc   = 0;          // time_msc of the last tick seen by the ordinal counter
long   g_ord      = 0;          // 0-based ordinal of the current tick among ticks with the same time_msc
int    g_blockedNow = 0;        // policy code of the current tick (0 = allowed)

//--- gap records and day boundaries
long   g_gapS[];
long   g_gapE[];
long   g_days[];
int    g_dayPtr = 0;

//--- closed H1 bars
long   g_op[];
long   g_hi[];
long   g_lo[];
long   g_cls[];
long   g_rng[];
bool   g_gIn[];
bool   g_gMid[];
int    g_nb = 0;
long   g_h1Sum = 0;

//--- current (forming) H1 bar
bool   g_haveCur = false;
long   g_curOpen = 0;
long   g_curO = 0, g_curH = 0, g_curL = 0, g_curC = 0;
bool   g_curGapIn = false;
bool   g_curGapMid = false;

//--- D1 bars
long   g_d1Rng[];
int    g_nD1 = 0;
long   g_d1Sum = 0;
bool   g_haveDay = false;
long   g_curDay = 0;
long   g_dHi = 0, g_dLo = 0;

//--- private ledger and position
double g_balance = 0.0;
int    g_pos     = 0;           // +1 long, -1 short, 0 flat
long   g_entryPx = 0;
long   g_stop    = 0;
long   g_tp      = 0;
long   g_beLevel = 0;
bool   g_beDone  = false;
long   g_steps   = 0;
ulong  g_ticket  = 0;           // position ticket (hedging)
long   g_entryBooked = 0;       // ledger price of the entry execution (raw price +- slippage)
long   g_entryMsc    = 0;       // time_msc logged in the ENTRY row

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

void Ev(const long tmsc, const string kind, const string side, const long price, const long stop, const long steps,
        const string reason, const long tp, const long dealPrice)
  {
   string row = IntegerToString(tmsc) + "," + kind + "," + side + "," + IntegerToString(price) + "," +
                IntegerToString(stop) + "," + IntegerToString(steps) + "," + reason + "," + IntegerToString(tp) + "," +
                IntegerToString(dealPrice);
   g_nEv++;
   if(kind == "ERROR")
     {
      g_nErr++;
      Print("TROIKA|ERROR|", row);
     }
   Put(g_hEv, row);
   if(g_hEv != INVALID_HANDLE)
      FileFlush(g_hEv);
  }

//--- parity must fail loudly: write ERROR, stop trading, ask the tester to stop
void Fail(const long tmsc, const string side, const string code)
  {
   Ev(tmsc, "ERROR", side, 0, 0, 0, code, 0, 0);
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
      PrintFormat("TROIKA|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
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
      PrintFormat("TROIKA|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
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
         PrintFormat("TROIKA|ERROR|bad gaps line %d: '%s'", lineNo, line);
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
      PrintFormat("TROIKA|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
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
         PrintFormat("TROIKA|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      int k = ArraySize(g_polMsc);
      const long msc = StringToInteger(f[0]);
      const long ord = StringToInteger(f[1]);
      if(k > 0 && (msc < g_polMsc[k - 1] || (msc == g_polMsc[k - 1] && ord <= g_polOrd[k - 1])))
        {
         PrintFormat("TROIKA|ERROR|policy line %d is not sorted/unique: '%s'", lineNo, line);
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

//--- day boundaries file: one boundary_msc per line, ascending (a non-numeric first line is a header)
bool LoadDays()
  {
   ArrayResize(g_days, 0);
   g_dayPtr = 0;
   if(InpDaysFile == "")
      return !g_useD1;                                     // the D1 method cannot run without day boundaries
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpDaysFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("TROIKA|ERROR|cannot open days file '%s', error %d", InpDaysFile, GetLastError());
      return false;
     }
   int lineNo = 0;
   bool ok = true;
   long prev = -1;
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      lineNo++;
      StringTrimLeft(line);
      StringTrimRight(line);
      if(line == "")
         continue;
      if(!IsDigits(line))
        {
         if(lineNo == 1)
            continue;                                      // header
         PrintFormat("TROIKA|ERROR|bad days line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      long v = StringToInteger(line);
      if(v < prev)
        {
         PrintFormat("TROIKA|ERROR|days file not ascending at line %d", lineNo);
         ok = false;
         break;
        }
      prev = v;
      int k = ArraySize(g_days);
      ArrayResize(g_days, k + 1, 1024);
      g_days[k] = v;
     }
   FileClose(h);
   return ok;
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

//--- realised ledger update, same operation order as the reference (SS-50):
//--- balance += (pos * (exit_booked - entry_booked) * steps) * step_value + swap - commission
//--- the integer product is exact; the cost record goes to <InpName>.costs.csv
void BookExit(const long exitPx, const long tmsc, const long spread)
  {
   const long exitBooked = VxExecPrice(exitPx, g_pos < 0, spread);   // a short closes by buying
   const int weight = VxSwapWeight(g_entryMsc, tmsc);
   double swap = VxSwapUsd(g_pos, weight, g_steps, g_step_value);
   const double commission = VxCommissionUsd(g_steps, InpLotStep);
   long prod = (long)g_pos * (exitBooked - g_entryBooked) * g_steps;
   g_balance += (double)prod * g_step_value + swap - commission;
   if(swap == 0.0)
      swap = 0.0;                                                    // never print a negative zero
   long entrySlip = g_entryBooked - g_entryPx;
   long exitSlip  = exitBooked - exitPx;
   Put(g_hCost, IntegerToString(tmsc) + "," + IntegerToString(entrySlip < 0 ? -entrySlip : entrySlip) + "," +
        IntegerToString(exitSlip < 0 ? -exitSlip : exitSlip) + "," + IntegerToString(weight) + "," +
        DoubleToString(swap, 6) + "," + DoubleToString(commission, 6));
   if(g_hCost != INVALID_HANDLE)
      FileFlush(g_hCost);
  }

void LogExit(const long tmsc, const long exitPx, const string reason, const long dealPrice, const long spread)
  {
   BookExit(exitPx, tmsc, spread);
   Ev(tmsc, "EXIT", g_pos > 0 ? "L" : "S", exitPx, g_stop, g_steps, reason, g_tp, dealPrice);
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
   LogExit(t.time_msc, px, reason, 0, Pts(t.ask) - Pts(t.bid));
   return true;
  }

//+------------------------------------------------------------------+
//| step 1: D1 bar close (before the H1 evaluation) and day update    |
//+------------------------------------------------------------------+
void UpdateDay(const long now, const long bid)
  {
   while(g_dayPtr < ArraySize(g_days) && g_days[g_dayPtr] <= now)
      g_dayPtr++;
   const long day = (long)g_dayPtr;
   if(g_haveDay && day != g_curDay)
     {
      const long rngD = g_dHi - g_dLo;
      ArrayResize(g_d1Rng, g_nD1 + 1, 1024);
      g_d1Rng[g_nD1] = rngD;
      g_nD1++;
      g_d1Sum += rngD;
      if(g_nD1 > ADR_D1_DAYS)
         g_d1Sum -= g_d1Rng[g_nD1 - ADR_D1_DAYS - 1];
     }
   if(!g_haveDay || day != g_curDay)
     {
      g_haveDay = true;
      g_curDay = day;
      g_dHi = bid;
      g_dLo = bid;
     }
   else
     {
      g_dHi = LMax(g_dHi, bid);
      g_dLo = LMin(g_dLo, bid);
     }
  }

//+------------------------------------------------------------------+
//| step 2: evaluate the H1 bar that has just closed                  |
//+------------------------------------------------------------------+
void EvalBar(int &wantOpen, bool &contig, double &adrOut)
  {
   const int n0 = g_nb;
   ArrayResize(g_op, n0 + 1, 4096);
   ArrayResize(g_hi, n0 + 1, 4096);
   ArrayResize(g_lo, n0 + 1, 4096);
   ArrayResize(g_cls, n0 + 1, 4096);
   ArrayResize(g_rng, n0 + 1, 4096);
   ArrayResize(g_gIn, n0 + 1, 4096);
   ArrayResize(g_gMid, n0 + 1, 4096);
   g_op[n0]   = g_curO;
   g_hi[n0]   = g_curH;
   g_lo[n0]   = g_curL;
   g_cls[n0]  = g_curC;
   g_gIn[n0]  = g_curGapIn;
   g_gMid[n0] = g_curGapMid;
   const long rng = g_curH - g_curL;
   g_rng[n0] = rng;
   g_h1Sum += rng;
   g_nb = n0 + 1;
   const int n = g_nb;                        // bars closed including this one
   if(n > ADR_H1_BARS)
      g_h1Sum -= g_rng[n - ADR_H1_BARS - 1];
   const bool haveAdr = g_useD1 ? (g_nD1 >= ADR_D1_DAYS) : (n >= ADR_H1_BARS);
   double adr = 0.0;
   if(haveAdr)
      adr = (double)(g_useD1 ? g_d1Sum : g_h1Sum) / 8.0;
   string pattern = "";
   if(n >= PATTERN_BARS)
     {
      bool g0 = g_cls[n - 1] > g_op[n - 1], g1 = g_cls[n - 2] > g_op[n - 2], g2 = g_cls[n - 3] > g_op[n - 3], g3 = g_cls[n - 4] > g_op[n - 4];
      bool r0 = g_cls[n - 1] < g_op[n - 1], r1 = g_cls[n - 2] < g_op[n - 2], r2 = g_cls[n - 3] < g_op[n - 3], r3 = g_cls[n - 4] < g_op[n - 4];
      if(g0 && g1 && g2 && !g3)
         pattern = "L";
      else
         if(r0 && r1 && r2 && !r3)
            pattern = "S";
     }
   string signal = "";
   if(pattern != "" && haveAdr && n >= g_warmH1 && g_pos == 0)
     {
      signal = pattern;
      wantOpen = (signal == "L") ? 1 : -1;
      bool any = false;
      for(int k = n - 3; k < n; k++)
         if(g_gIn[k] || g_gMid[k])
            any = true;
      contig = !g_gMid[n - 4] && !any;
     }
   adrOut = adr;
   string adrTxt = haveAdr ? DoubleToString(adr, 6) : "nan";
   Put(g_hBars, IntegerToString(g_curOpen) + "," + IntegerToString(g_curO) + "," + IntegerToString(g_curH) + "," +
        IntegerToString(g_curL) + "," + IntegerToString(g_curC) + "," + adrTxt + "," + pattern + "," + signal);
   g_nBars++;
  }

//+------------------------------------------------------------------+
//| step 3: protective block (every tick while a position is open)    |
//+------------------------------------------------------------------+
bool MoveToBreakeven(const MqlTick &t, const long tmsc, const long trigPx)
  {
   const string side = g_pos > 0 ? "L" : "S";
   MqlTradeRequest req;
   MqlTradeResult  res;
   ZeroMemory(req);
   ZeroMemory(res);
   req.action   = TRADE_ACTION_SLTP;
   req.symbol   = _Symbol;
   req.position = g_ticket;
   req.sl       = PtsToPrice(g_entryPx);
   req.tp       = PtsToPrice(g_tp);
   req.magic    = MAGIC;
   ResetLastError();
   bool sent = OrderSend(req, res);
   if(!sent || (res.retcode != (uint)TRADE_RETCODE_DONE && res.retcode != (uint)TRADE_RETCODE_PLACED))
     {
      Fail(tmsc, side, "RETCODE:" + IntegerToString((long)res.retcode));
      return false;
     }
   g_stop   = g_entryPx;
   g_beDone = true;
   Ev(tmsc, "MODIFY", side, trigPx, g_stop, g_steps, "BREAKEVEN", g_tp, 0);
   return true;
  }

void Protect(const MqlTick &t)
  {
   if(g_pos == 0 || g_halt)
      return;
   const string side = g_pos > 0 ? "L" : "S";
   const long b = Pts(t.bid);
   const long a = Pts(t.ask);
   if(PositionSelectByTicket(g_ticket))
     {
      // still open: break-even check (long on bid, short on ask)
      if(!g_beDone)
        {
         if(g_pos > 0 && b >= g_beLevel)
            MoveToBreakeven(t, t.time_msc, b);
         else
            if(g_pos < 0 && a <= g_beLevel)
               MoveToBreakeven(t, t.time_msc, a);
        }
      return;
     }
   //--- the position vanished: the server stop-loss or take-profit closed it on this tick
   if(!HistorySelectByPosition(g_ticket))
     {
      Fail(t.time_msc, side, "NO_CLOSE_DEAL");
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
      Fail(t.time_msc, side, "NO_CLOSE_DEAL");
      return;
     }
   const long reason = HistoryDealGetInteger(d, DEAL_REASON);
   const long dmsc   = HistoryDealGetInteger(d, DEAL_TIME_MSC);
   const long dpx    = Pts(HistoryDealGetDouble(d, DEAL_PRICE));
   if(reason == DEAL_REASON_SL)
     {
      LogExit(dmsc, dpx, "SL", 0, a - b);
      return;
     }
   if(reason == DEAL_REASON_TP)
     {
      // reference order: break-even first (a TP hit implies the break-even level was reached), then the exit
      if(!g_beDone)
        {
         g_stop   = g_entryPx;
         g_beDone = true;
         Ev(dmsc, "MODIFY", side, g_pos > 0 ? b : a, g_stop, g_steps, "BREAKEVEN", g_tp, 0);
        }
      LogExit(dmsc, InpLogTpAtLevel ? g_tp : dpx, "TP", dpx, a - b);
      return;
     }
   Fail(t.time_msc, side, "UNEXPECTED_CLOSE_REASON:" + IntegerToString(reason));
  }

//+------------------------------------------------------------------+
//| step 4: entry                                                     |
//+------------------------------------------------------------------+
void TryEntry(const MqlTick &t, const int dir, const double adr, const bool contig, const bool gapHere, const bool lastTick)
  {
   const long now = t.time_msc;
   const string side = dir > 0 ? "L" : "S";
   const long fill = dir > 0 ? Pts(t.ask) : Pts(t.bid);
   string reason = "";
   if(now < InpTradeFromMsc)
      reason = "WARMUP_DATA";
   else
      if(lastTick)
         reason = "LAST_TICK";
      else
         if(gapHere)
            reason = "SKIPPED_BLOCKED:gap";
         else
            if(g_blockedNow != 0)                                      // data policy (SS-35): the signal is dropped
               reason = "SKIPPED_BLOCKED:P" + IntegerToString(g_blockedNow);
            else
               if(!contig)
                  reason = "SKIPPED_CONTIGUITY";
   if(reason != "")
     {
      Ev(now, "SKIP", side, fill, 0, 0, reason, 0, 0);
      return;
     }
   const int n = g_nb;
   const long tpDist   = RoundHalfUp((double)InpExitTp * adr);
   const long stepDist = RoundHalfUp(adr / STEP_DIV);
   long sl = 0, distance = 0, tpLevel = 0, beLevel = 0;
   if(dir > 0)
     {
      sl = LMin(g_lo[n - 3], LMin(g_lo[n - 2], g_lo[n - 1])) - (long)InpSlBufferPoints;
      distance = fill - sl;
      tpLevel = fill + tpDist;
      beLevel = fill + stepDist;
     }
   else
     {
      sl = LMax(g_hi[n - 3], LMax(g_hi[n - 2], g_hi[n - 1])) + (long)InpSlBufferPoints;
      distance = sl - fill;
      tpLevel = fill - tpDist;
      beLevel = fill - stepDist;
     }
   //--- SS-34 (fill beyond a level) and SS-49 (the stop is already reached by the exit side of the quote)
   const bool stopReached = (dir > 0) ? (Pts(t.bid) <= sl) : (Pts(t.ask) >= sl);
   if(distance <= 0 || tpDist <= 0 || stepDist <= 0 || stopReached)
     {
      Ev(now, "SKIP", side, fill, sl, 0, "SKIPPED_BEYOND_LEVEL", tpLevel, 0);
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
      Ev(now, "SKIP", side, fill, sl, steps, "SKIPPED_SIZE", tpLevel, 0);
      return;
     }
   if(margin > g_balance)
     {
      Ev(now, "SKIP", side, fill, sl, steps, "SKIPPED_MARGIN", tpLevel, 0);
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
   req.tp           = PtsToPrice(tpLevel);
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
   g_tp      = tpLevel;
   g_beLevel = beLevel;
   g_beDone  = false;
   g_steps   = steps;
   g_ticket  = pid;
   g_entryBooked = VxExecPrice(px, dir > 0, Pts(t.ask) - Pts(t.bid));   // a long enters by buying
   g_entryMsc    = now;
   Ev(now, "ENTRY", side, px, sl, steps, "SIGNAL", tpLevel, 0);
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("TROIKA|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpFrameSec <= 0 || InpContract <= 0.0 || InpLotStep <= 0.0 ||
      InpLotMin <= 0.0 || InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0 ||
      (InpAdrMethod != "D1" && InpAdrMethod != "H1") || (InpExitTp != 1 && InpExitTp != 3) || InpSlBufferPoints < 0)
     {
      Print("TROIKA|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("TROIKA|ERROR|a hedging account is required (closing by position ticket)");
      return INIT_FAILED;
     }
   g_useD1  = (InpAdrMethod == "D1");
   g_warmH1 = g_useD1 ? PATTERN_BARS : ADR_H1_BARS + PATTERN_BARS;
   g_scale = 1.0;
   for(int i = 0; i < InpDigits; i++)
      g_scale *= 10.0;                                       // exact for 10^0..10^10
   g_step_value = InpContract * InpLotStep / g_scale;
   g_frame_ms   = (long)InpFrameSec * 1000;
   g_balance    = InpStartBalance;
   if(!VxCostsInit(InpCommon))
      return INIT_FAILED;
   if(!LoadPolicy())
      return INIT_FAILED;
   if(!LoadGaps())
      return INIT_FAILED;
   if(!LoadDays())
     {
      Print("TROIKA|ERROR|day boundaries are required for the D1 ADR method");
      return INIT_FAILED;
     }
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
   Put(g_hBars, "open_msc,o,h,l,c,adr,pattern,signal");
   Put(g_hEv, "time_msc,kind,side,price,stop,steps,reason,tp,deal_price");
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
   const bool gapHere = g_havePrev && InGap(g_prevMsc, now);
   int  wantOpen = 0;
   bool contig = true;
   double adr = 0.0;
   UpdateDay(now, bid);                                       // step 1: D1 bar close BEFORE the H1 evaluation
   const bool newBar = (!g_haveCur || g_curOpen != openMs);
   if(newBar && g_haveCur)
      EvalBar(wantOpen, contig, adr);                         // step 2
   if(newBar)
     {
      g_haveCur = true;
      g_curOpen = openMs;
      g_curO = bid;
      g_curH = bid;
      g_curL = bid;
      g_curC = bid;
      g_curGapIn = gapHere;
      g_curGapMid = false;
     }
   else
     {
      g_curH = LMax(g_curH, bid);
      g_curL = LMin(g_curL, bid);
      g_curC = bid;
      g_curGapMid = g_curGapMid || gapHere;
     }
   Protect(t);                                                // step 3, every tick
   if(!g_halt && wantOpen != 0 && g_pos == 0)
      TryEntry(t, wantOpen, adr, contig, gapHere, lastTick);  // step 4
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
   PrintFormat("TROIKA|SUMMARY|bars=%d|events=%d|errors=%d", g_nBars, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
