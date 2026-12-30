//+------------------------------------------------------------------+
//| NR_Parity.mq5                                                    |
//| EXECUTION-PARITY check for NR2/NR20 (Smart NR), corrected t+1    |
//| variant (STRATEGY_SPECIFICATIONS section 4, SS-25..SS-41).       |
//| Not a profitability test: no profit or performance figure is    |
//| computed or printed. The EA only writes a decision log that must |
//| equal the engine-free Python reference (nr_reference.py) and the |
//| NautilusTrader implementation.                                   |
//|                                                                  |
//| Strategy Tester only (refuses to run anywhere else). Hedging    |
//| account. Costs (SS-50, VxCosts.mqh) are booked in the PRIVATE    |
//| ledger only: every execution is booked at VxExecPrice(raw price, |
//| buy, spread of the tick), swap and commission when the position  |
//| closes; orders, levels and the logged prices stay raw. The tester|
//| itself runs with zero costs.                                     |
//|                                                                  |
//| Bars are built here from BID ticks (SymbolInfoTick in OnTick),   |
//| bar id = time_msc / (InpFrameSec*1000). No CopyRates, iMA, iATR, |
//| iHighest and no dependence on the chart period.                  |
//|                                                                  |
//| Variants: InpExpiryBars (0 = unlimited, 20 = twenty closed bars) |
//| x InpCloseStop (false = hard stop at the box edge, true =        |
//| close-based stop decided at bar close + emergency server stop).  |
//|                                                                  |
//| Virtual stop orders live inside the EA (no broker pending order):|
//| long fires on the first tick with ask >= Hi, short on the first  |
//| tick with bid <= Lo; the trigger sends a market deal with the    |
//| server stop-loss and the server take-profit attached.            |
//|                                                                  |
//| SS-49: if on the entry tick the stop level that would be placed  |
//| with the entry (hard stop, or the emergency stop in the close-   |
//| based mode) is already reached (long bid <= stop, short ask >=   |
//| stop) the entry is not sent: SKIP SKIPPED_BEYOND_LEVEL.          |
//|                                                                  |
//| Order of events on a tick (same as the reference):               |
//|   0. a box that was alive before a data gap is cancelled         |
//|   1. a new bar starts -> the bar that just closed is evaluated   |
//|      and logged; box REPLACED / PENDING / EXPIRED; the           |
//|      close-based stop condition is evaluated with the position   |
//|      state BEFORE this tick                                      |
//|   2. server stop / take-profit detected (position vanished,      |
//|      read from the deal history) -> EXIT SL / SL_EMERGENCY / TP  |
//|   3. close-based exit: market deal closing by ticket (SL_CLOSE)  |
//|   4. gap cancel of a box born on this tick, then the virtual     |
//|      stop orders (entry or SKIP)                                 |
//|   5. last tick: open position closed by market (END_OF_TEST)     |
//| Step 2 runs on every tick, not only on bar-opening ticks.        |
//|                                                                  |
//| KNOWN CONVENTION K1: when price gaps over the take-profit the    |
//| tester fills at the tick price, the reference at the level. With |
//| InpLogTpAtLevel = true the TP row logs the LEVEL as exit price   |
//| (and the private ledger uses the level) and the real deal price  |
//| goes into the extra last column deal_price (0 on other rows).    |
//| With InpLogTpAtLevel = false the deal price is logged and the    |
//| column deal_price is not written.                                |
//|                                                                  |
//| LIMITATION: ticks may share one time_msc and OnTick may run once|
//| for several of them. The EA processes what SymbolInfoTick gives; |
//| the comparison therefore works on time stamps, not tick indices. |
//| The gap rule uses the time_msc of the previous tick THE EA SAW.  |
//|                                                                  |
//| Arithmetic contract (identical operation order to the Python     |
//| reference): integer prices in points, EMA(200) as a double with  |
//| alpha = 2.0/201.0 and one_minus_alpha = 1.0 - alpha computed once|
//| and every product / sum in its own statement (no fused multiply- |
//| add), range series and ranks as integers, round_half_up(x) =     |
//| floor(x + 0.5), lot steps counted as                             |
//| floor(risk*balance/(distance*step_value) + 1e-9), private        |
//| balance ledger, private margin check.                            |
//|                                                                  |
//| Output (common folder, subfolder turtle\):                       |
//|   <InpName>.bars.csv    open_msc,o,h,l,c,ema,cand_mask,nstar,rk, |
//|                         box_hi,box_lo,sig                        |
//|   <InpName>.events.csv  time_msc,kind,side,price,stop,steps,     |
//|                         reason,tp,box_hi,box_lo,box_left         |
//|                         [,deal_price when InpLogTpAtLevel]       |
//|   <InpName>.costs.csv   time_msc,entry_slip,exit_slip,swap_weight|
//|                         ,swap_usd,commission_usd (one row per    |
//|                         closed position, time_msc = exit row)    |
//+------------------------------------------------------------------+
#property strict

#include "VxCosts.mqh"

input string InpName          = "nr";       // output file prefix
input int    InpDigits        = 5;          // price digits of the symbol
input int    InpFrameSec      = 3600;       // 3600 = H1, 900 = M15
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
input string InpPolicyFile    = "";         // CSV time_msc,ordinal,code (one line per REFUSED tick, sorted); empty = policy P0
input bool   InpCommon        = true;       // FILE_COMMON
input int    InpExpiryBars    = 20;         // 0 = unlimited, 20 = twenty closed bars
input bool   InpCloseStop     = false;      // false = hard stop at the box edge, true = close-based stop + emergency stop
input bool   InpLogTpAtLevel  = true;       // K1: log the take-profit LEVEL, real deal price in column deal_price
input long   InpTickPts       = 1;          // minimum price increment in points (reference Spec.tick)

//--- contract constants (reference: LOOK_BACK, N_MIN, N_MAX, EMA_LEN, EXIT_R, EMERGENCY_BOXES, OVERLAP_BLOCK_BARS, WARM_UP_BARS)
const int    LOOK_BACK       = 20;
const int    N_MIN           = 2;
const int    N_MAX           = 20;
const int    EMA_LEN         = 200;
const long   EXIT_R          = 2;
const long   EMERGENCY_BOXES = 2;
const long   OVERLAP_BLOCK   = 50;
const int    WARM_UP_BARS    = 1000;
const int    RW              = N_MAX + 1;   // row width of the range table
const long   MAGIC           = 20261117;

//--- derived constants
double g_scale      = 1.0;      // 10^digits
double g_step_value = 0.0;      // contract_size * lot_step / 10^digits
double g_alpha      = 0.0;      // 2.0 / 201.0
double g_oma        = 0.0;      // 1.0 - alpha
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

//--- data policy (SS-39): refused ticks, identified by (time_msc, ordinal among the ticks that share the time_msc)
long   g_polT[];
long   g_polO[];
int    g_polC[];
int    g_polIdx  = 0;           // cursor: first entry not yet passed
long   g_ord     = 0;           // ordinal of the current tick among ticks with the same time_msc
int    g_polCode = 0;           // policy code of the current tick (0 = allowed)

//--- closed bars (index = bar ordinal)
long   g_hi[];
long   g_lo[];
long   g_cls[];
long   g_r[];                   // g_r[t*RW + n] = r(n,t), n = 2..20
int    g_nb = 0;                // number of closed bars

//--- current (forming) bar
bool   g_haveCur = false;
long   g_curOpen = 0;
long   g_curO = 0, g_curH = 0, g_curL = 0, g_curC = 0;

//--- indicators / setup state
double g_ema       = 0.0;
bool   g_setupPrev = false;

//--- pending virtual box
bool   g_pendOn    = false;
long   g_pHi       = 0;
long   g_pLo       = 0;
long   g_pLeft     = 0;
long   g_pBorn     = 0;
bool   g_pAllowL   = false;
bool   g_pAllowS   = false;
int    g_pRefused  = 0;         // bit c set: this box was already refused with policy code c (one SKIP row per box and code)

//--- private ledger and position
double g_balance = 0.0;
int    g_pos     = 0;           // +1 long, -1 short, 0 flat
long   g_entryPx = 0;           // raw entry price (as logged)
long   g_entryBooked = 0;       // ledger price of the entry (slippage booked)
long   g_entrySlip = 0;         // |booked - raw| of the entry, points
long   g_openMsc = 0;           // time_msc of the entry row
long   g_stop    = 0;
long   g_tp      = 0;
long   g_steps   = 0;
long   g_posHi   = 0;           // box of the open position
long   g_posLo   = 0;
long   g_posLeft = 0;
ulong  g_ticket  = 0;           // position ticket (hedging)
bool   g_haveEntry = false;
long   g_lastEntryBar = 0;      // ordinal of the bar that was open at the last entry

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

void AddSig(string &sig, const string part)
  {
   if(sig != "")
      sig += "+";
   sig += part;
  }

//--- one event row; the trailing fields follow the reference tuple (tp, box_hi, box_lo, box_left)
void Ev(const long tmsc, const string kind, const string side, const long price, const long stop, const long steps,
        const string reason, const long tp, const long bhi, const long blo, const long bleft, const long dealPx = 0)
  {
   string row = IntegerToString(tmsc) + "," + kind + "," + side + "," + IntegerToString(price) + "," +
                IntegerToString(stop) + "," + IntegerToString(steps) + "," + reason + "," + IntegerToString(tp) + "," +
                IntegerToString(bhi) + "," + IntegerToString(blo) + "," + IntegerToString(bleft);
   if(InpLogTpAtLevel)
      row += "," + IntegerToString(dealPx);
   g_nEv++;
   if(kind == "ERROR")
     {
      g_nErr++;
      Print("NR|ERROR|", row);
     }
   Put(g_hEv, row);
   if(g_hEv != INVALID_HANDLE)
      FileFlush(g_hEv);
  }

//--- parity must fail loudly: write ERROR, stop trading, ask the tester to stop
void Fail(const long tmsc, const string side, const string code)
  {
   Ev(tmsc, "ERROR", side, 0, 0, 0, code, 0, 0, 0, 0);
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
      PrintFormat("NR|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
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
      PrintFormat("NR|ERROR|cannot open gaps file '%s', error %d", InpGapsFile, GetLastError());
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
         PrintFormat("NR|ERROR|bad gaps line %d: '%s'", lineNo, line);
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

//--- policy file: lines "time_msc,ordinal,code", code 1..3, strictly increasing by (time_msc, ordinal); a non-numeric first line is a header
bool LoadPolicy()
  {
   ArrayResize(g_polT, 0);
   ArrayResize(g_polO, 0);
   ArrayResize(g_polC, 0);
   g_polIdx = 0;
   if(InpPolicyFile == "")
      return true;
   int flags = FILE_READ | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   int h = FileOpen(InpPolicyFile, flags);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("NR|ERROR|cannot open policy file '%s', error %d", InpPolicyFile, GetLastError());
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
      if(!good)
        {
         if(lineNo == 1)
            continue;                                      // header
         PrintFormat("NR|ERROR|bad policy line %d: '%s'", lineNo, line);
         ok = false;
         break;
        }
      const long tm = StringToInteger(f[0]);
      const long od = StringToInteger(f[1]);
      const long cd = StringToInteger(f[2]);
      int k = ArraySize(g_polT);
      if(cd < 1 || cd > 3 || (k > 0 && (tm < g_polT[k - 1] || (tm == g_polT[k - 1] && od <= g_polO[k - 1]))))
        {
         PrintFormat("NR|ERROR|policy line %d has a bad code or is not sorted: '%s'", lineNo, line);
         ok = false;
         break;
        }
      ArrayResize(g_polT, k + 1);
      ArrayResize(g_polO, k + 1);
      ArrayResize(g_polC, k + 1);
      g_polT[k] = tm;
      g_polO[k] = od;
      g_polC[k] = (int)cd;
     }
   FileClose(h);
   return ok;
  }

//--- decide the policy code of the tick (tmsc, ordinal); a refused tick that the tester did not deliver is an ERROR
bool PolicyAdvance(const long tmsc, const long ordinal)
  {
   g_polCode = 0;
   const int n = ArraySize(g_polT);
   if(g_polIdx < n && (g_polT[g_polIdx] < tmsc || (g_polT[g_polIdx] == tmsc && g_polO[g_polIdx] < ordinal)))
     {
      Fail(tmsc, "-", "POLICY_TICK_MISMATCH:" + IntegerToString(g_polT[g_polIdx]) + "," + IntegerToString(g_polO[g_polIdx]));
      return false;
     }
   if(g_polIdx < n && g_polT[g_polIdx] == tmsc && g_polO[g_polIdx] == ordinal)
     {
      g_polCode = g_polC[g_polIdx];
      g_polIdx++;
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

//--- reference gap_at(i): false on the very first tick the EA saw
bool GapAt(const long curMsc)
  {
   return g_havePrev && InGap(g_prevMsc, curMsc);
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

//--- realised ledger update (SS-50), same operation order as the reference:
//--- balance += ((pos * (exit_booked - entry_booked) * steps) * step_value + swap) - commission, the integer product is exact
//--- spreadPts = ask - bid, in points, of the tick that is being processed when the execution is detected or sent
void BookExit(const long tmsc, const long exitPx, const long spreadPts)
  {
   const long booked = VxExecPrice(exitPx, g_pos < 0, spreadPts);
   long prod = (long)g_pos * (booked - g_entryBooked) * g_steps;
   double gross = (double)prod * g_step_value;
   const int weight = VxSwapWeight(g_openMsc, tmsc);
   double swap = VxSwapUsd(g_pos, weight, g_steps, g_step_value);
   double commission = VxCommissionUsd(g_steps, InpLotStep);
   double net = gross + swap;
   net = net - commission;
   g_balance += net;
   Put(g_hCost, IntegerToString(tmsc) + "," + IntegerToString(g_entrySlip) + "," + IntegerToString(LAbs(booked - exitPx)) + "," +
        IntegerToString(weight) + "," + DoubleToString(swap, 6) + "," + DoubleToString(commission, 6));
   if(g_hCost != INVALID_HANDLE)
      FileFlush(g_hCost);
  }

//--- logPx = price written to the log and booked in the ledger; dealPx only for the deal_price column
void LogExit(const long tmsc, const long logPx, const string reason, const long dealPx, const long spreadPts)
  {
   BookExit(tmsc, logPx, spreadPts);
   Ev(tmsc, "EXIT", g_pos > 0 ? "L" : "S", logPx, g_stop, g_steps, reason, g_tp, g_posHi, g_posLo, g_posLeft, dealPx);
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

//--- cancel the pending box (event CANCEL carries the cancelled box)
void CancelPend(const long tmsc, const string reason)
  {
   if(!g_pendOn)
      return;
   Ev(tmsc, "CANCEL", "-", 0, 0, 0, reason, 0, g_pHi, g_pLo, g_pLeft);
   g_pendOn = false;
  }

//+------------------------------------------------------------------+
//| step 1: evaluate the bar that has just closed                     |
//+------------------------------------------------------------------+
void EvalBar(const long tmsc, bool &wantClose)
  {
   const int t = g_nb;                        // ordinal of the bar that has just closed (= bars closed before it)
   ArrayResize(g_hi, t + 1, 4096);
   ArrayResize(g_lo, t + 1, 4096);
   ArrayResize(g_cls, t + 1, 4096);
   ArrayResize(g_r, (t + 1) * RW, 65536);
   g_hi[t]  = g_curH;
   g_lo[t]  = g_curL;
   g_cls[t] = g_curC;
   g_nb = t + 1;
   //--- EMA: first value = close, then alpha*c + one_minus_alpha*ema (separate statements: no fused multiply-add)
   if(t == 0)
      g_ema = (double)g_curC;
   else
     {
      double p1 = g_alpha * (double)g_curC;
      double p2 = g_oma * g_ema;
      g_ema = p1 + p2;
     }
   //--- r(n,t): window of the n newest bars (truncated at the start of the data)
   long runHi = g_curH, runLo = g_curL;
   for(int n = N_MIN; n <= N_MAX; n++)
     {
      int j = t - n + 1;
      if(j >= 0)
        {
         runHi = LMax(runHi, g_hi[j]);
         runLo = LMin(runLo, g_lo[j]);
        }
      g_r[t * RW + n] = runHi - runLo;
     }
   string sig = "";
   long candMask = 0, boxHi = 0, boxLo = 0, bestRk = 0;
   int nStar = 0;
   if(t >= WARM_UP_BARS)
     {
      for(int n = N_MIN; n <= N_MAX; n++)
        {
         long cur = g_r[t * RW + n];
         long mn = g_r[(t - LOOK_BACK) * RW + n];
         for(int k = t - LOOK_BACK + 1; k < t; k++)
            mn = LMin(mn, g_r[k * RW + n]);
         if(cur < mn)
           {
            candMask |= ((long)1 << n);
            long rk = 0;
            for(int k = t - LOOK_BACK + 1; k <= t; k++)
               if(g_r[(k - 1) * RW + n] <= g_r[k * RW + n])
                  rk++;
            if(nStar == 0 || rk < bestRk)          // strict: the smaller n wins a tie
              {
               nStar = n;
               bestRk = rk;
              }
         }
        }
      const bool setupNow = (nStar != 0);
      const bool isNew = setupNow && !g_setupPrev;
      g_setupPrev = setupNow;
      if(nStar != 0)
        {
         boxHi = g_hi[t];
         boxLo = g_lo[t];
         for(int j = t - nStar + 1; j <= t; j++)
           {
            boxHi = LMax(boxHi, g_hi[j]);
            boxLo = LMin(boxLo, g_lo[j]);
           }
        }
      if(isNew)
        {
         if(g_pendOn)
            CancelPend(tmsc, "REPLACED");
         g_pendOn  = true;
         g_pRefused = 0;
         g_pHi     = boxHi;
         g_pLo     = boxLo;
         g_pLeft   = t - nStar + 1;
         g_pBorn   = t;
         g_pAllowL = ((double)g_curC > g_ema);
         g_pAllowS = ((double)g_curC < g_ema);
         string sides = (g_pAllowL ? "L" : "") + (g_pAllowS ? "S" : "");
         if(sides == "")
            sides = "-";
         Ev(tmsc, "PENDING", sides, 0, 0, 0, "NR" + IntegerToString(nStar), 0, g_pHi, g_pLo, g_pLeft);
         AddSig(sig, "NEW");
         if(g_pAllowL)
            AddSig(sig, "AL");
         if(g_pAllowS)
            AddSig(sig, "AS");
        }
      else
         if(setupNow)
            AddSig(sig, "SETUP");
      if(g_pendOn && InpExpiryBars > 0 && (long)t - g_pBorn >= InpExpiryBars)
         CancelPend(tmsc, "EXPIRED");
     }
   if(g_pos != 0 && InpCloseStop)
     {
      if(g_pos > 0 && g_curC <= g_posLo)
        {
         wantClose = true;
         AddSig(sig, "XL");
        }
      else
         if(g_pos < 0 && g_curC >= g_posHi)
           {
            wantClose = true;
            AddSig(sig, "XS");
           }
     }
   string emaTxt = MathIsValidNumber(g_ema) ? DoubleToString(g_ema, 6) : "nan";
   Put(g_hBars, IntegerToString(g_curOpen) + "," + IntegerToString(g_curO) + "," + IntegerToString(g_curH) + "," +
        IntegerToString(g_curL) + "," + IntegerToString(g_curC) + "," + emaTxt + "," + IntegerToString(candMask) + "," +
        IntegerToString(nStar) + "," + IntegerToString(bestRk) + "," + IntegerToString(boxHi) + "," + IntegerToString(boxLo) +
        "," + sig);
   g_nBars++;
  }

//+------------------------------------------------------------------+
//| step 2: server stop-loss / take-profit detection (every tick)     |
//+------------------------------------------------------------------+
void CheckStop(const MqlTick &t)
  {
   const long tickMsc = t.time_msc;
   const long spreadPts = Pts(t.ask) - Pts(t.bid);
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
   const long reason  = HistoryDealGetInteger(d, DEAL_REASON);
   const long dealPx  = Pts(HistoryDealGetDouble(d, DEAL_PRICE));
   const long dealMsc = HistoryDealGetInteger(d, DEAL_TIME_MSC);
   if(reason == DEAL_REASON_SL)
     {
      LogExit(dealMsc, dealPx, InpCloseStop ? "SL_EMERGENCY" : "SL", 0, spreadPts);
      return;
     }
   if(reason == DEAL_REASON_TP)
     {
      if(InpLogTpAtLevel)
         LogExit(dealMsc, g_tp, "TP", dealPx, spreadPts);   // K1: the level is logged and booked
      else
         LogExit(dealMsc, dealPx, "TP", 0, spreadPts);
      return;
     }
   Fail(tickMsc, side, "UNEXPECTED_CLOSE_REASON:" + IntegerToString(reason));
  }

//+------------------------------------------------------------------+
//| step 4: virtual stop orders -> entry or SKIP                      |
//+------------------------------------------------------------------+
void TryTrigger(const MqlTick &t, const bool lastTick)
  {
   if(!g_pendOn || g_pos != 0)
      return;
   const long askP = Pts(t.ask);
   const long bidP = Pts(t.bid);
   const bool longHit  = g_pAllowL && askP >= g_pHi;
   const bool shortHit = g_pAllowS && bidP <= g_pLo;
   if(!longHit && !shortHit)
      return;
   const long bHi = g_pHi, bLo = g_pLo, bLeft = g_pLeft;
   g_pendOn = false;                                   // the trigger consumes the box whatever happens next
   const bool isLong = longHit;                        // both sides on one tick: long wins
   const int dir = isLong ? 1 : -1;
   const string side = isLong ? "L" : "S";
   const long now = t.time_msc;
   const long fill = isLong ? askP : bidP;
   const long rng = LMax(bHi - bLo, InpTickPts);
   const long tgt = isLong ? bHi + EXIT_R * rng : bLo - EXIT_R * rng;
   const long hard = isLong ? bLo : bHi;
   const long emergency = isLong ? bHi - EMERGENCY_BOXES * rng : bLo + EMERGENCY_BOXES * rng;
   const long sl = InpCloseStop ? emergency : hard;
   const long distance = isLong ? fill - sl : sl - fill;
   string reason = "";
   bool quiet = false;
   if(now < InpTradeFromMsc)
      reason = "WARMUP_DATA";
   else
      if(lastTick)
         reason = "LAST_TICK";
      else
         if(g_polCode != 0)                                // SS-39: refused, the box stays pending
           {
            reason = "SKIPPED_BLOCKED:P" + IntegerToString(g_polCode);
            g_pendOn = true;
            quiet = ((g_pRefused >> g_polCode) & 1) != 0;   // later refusals of this box with this code are silent
            g_pRefused |= (1 << g_polCode);
           }
         else
         if(g_haveEntry && bLeft <= g_lastEntryBar + OVERLAP_BLOCK)
            reason = "SKIPPED_OVERLAP";
         else
            if((isLong ? bidP <= sl : askP >= sl) || distance <= 0 || (isLong ? fill >= tgt : fill <= tgt))   // SS-49, SS-34
               reason = "SKIPPED_BEYOND_LEVEL";
   if(reason != "")
     {
      if(!quiet)
         Ev(now, "SKIP", side, fill, sl, 0, reason, tgt, bHi, bLo, bLeft);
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
      Ev(now, "SKIP", side, fill, sl, steps, "SKIPPED_SIZE", tgt, bHi, bLo, bLeft);
      return;
     }
   if(margin > g_balance)
     {
      Ev(now, "SKIP", side, fill, sl, steps, "SKIPPED_MARGIN", tgt, bHi, bLo, bLeft);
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
   req.tp           = PtsToPrice(tgt);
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
   g_entryBooked = VxExecPrice(px, isLong, askP - bidP);
   g_entrySlip   = LAbs(g_entryBooked - px);
   g_openMsc     = now;
   g_stop    = sl;
   g_tp      = tgt;
   g_steps   = steps;
   g_posHi   = bHi;
   g_posLo   = bLo;
   g_posLeft = bLeft;
   g_ticket  = pid;
   g_haveEntry = true;
   g_lastEntryBar = g_nb;                              // ordinal of the bar that is open now (= closed bars)
   Ev(now, "ENTRY", side, px, sl, steps, "TRIGGER", tgt, bHi, bLo, bLeft);
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("NR|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpName == "" || InpDigits < 0 || InpDigits > 10 || InpFrameSec <= 0 || InpContract <= 0.0 || InpLotStep <= 0.0 ||
      InpLotMin <= 0.0 || InpLotMax < InpLotMin || InpLeverage <= 0.0 || InpStartBalance <= 0.0 || InpRisk <= 0.0 ||
      (InpExpiryBars != 0 && InpExpiryBars != 20) || InpTickPts <= 0)
     {
      Print("NR|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("NR|ERROR|a hedging account is required (closing by position ticket)");
      return INIT_FAILED;
     }
   g_scale = 1.0;
   for(int i = 0; i < InpDigits; i++)
      g_scale *= 10.0;                                       // exact for 10^0..10^10
   g_step_value = InpContract * InpLotStep / g_scale;
   g_alpha      = 2.0 / (double)(EMA_LEN + 1);
   g_oma        = 1.0 - g_alpha;
   g_frame_ms   = (long)InpFrameSec * 1000;
   g_balance    = InpStartBalance;
   g_ema        = 0.0;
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
   Put(g_hBars, "open_msc,o,h,l,c,ema,cand_mask,nstar,rk,box_hi,box_lo,sig");
   Put(g_hCost, "time_msc,entry_slip,exit_slip,swap_weight,swap_usd,commission_usd");
   Put(g_hEv, "time_msc,kind,side,price,stop,steps,reason,tp,box_hi,box_lo,box_left" + (InpLogTpAtLevel ? ",deal_price" : ""));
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
   g_ord = (g_havePrev && now == g_prevMsc) ? g_ord + 1 : 0;   // ordinal among ticks that share this time_msc
   if(!PolicyAdvance(now, g_ord))
      return;
   const bool lastTick = (InpEndMsc > 0 && now >= InpEndMsc);
   const long bid = Pts(t.bid);
   const long openMs = now / g_frame_ms * g_frame_ms;
   bool wantClose = false;
   const bool gapNow = GapAt(now);
   if(g_pendOn && gapNow)                                      // step 0: a box that was alive before the gap
      CancelPend(now, "SKIPPED_BLOCKED:gap");
   const bool newBar = (!g_haveCur || g_curOpen != openMs);
   if(newBar && g_haveCur)
      EvalBar(now, wantClose);                                 // step 1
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
      CloseByMarket(t, "SL_CLOSE");                           // step 3
   if(!g_halt && g_pendOn && gapNow)                          // step 4: a box created on a gap tick
      CancelPend(now, "SKIPPED_BLOCKED:gap");
   if(!g_halt)
      TryTrigger(t, lastTick);                                // step 4
   if(!g_halt && lastTick)
     {
      if(g_pos != 0)
         CloseByMarket(t, "END_OF_TEST");                     // step 5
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
   PrintFormat("NR|SUMMARY|bars=%d|events=%d|errors=%d", g_nBars, g_nEv, g_nErr);
  }
//+------------------------------------------------------------------+
