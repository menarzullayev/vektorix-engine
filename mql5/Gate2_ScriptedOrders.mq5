//+------------------------------------------------------------------+
//| Gate2_ScriptedOrders.mq5                                         |
//| Gate 2 minimal test EA: logs every tick the Strategy Tester      |
//| delivers, sends the fixture's scripted market orders and logs    |
//| every resulting deal. It contains NO trading logic of its own    |
//| and must only be run in the tester on a Gate 2 custom symbol.    |
//|                                                                  |
//| STATUS: written from the official MQL5 reference, NOT yet        |
//| compiled or executed (no MT5 terminal is installed). Treat every |
//| line as unverified until the first run.                          |
//|                                                                  |
//| Documented functions only: SymbolInfoTick, SymbolInfoInteger,    |
//| OrderSend, HistorySelect, HistoryDealsTotal, HistoryDealGet*,    |
//| CopyRates, StringSplit, FileOpen/FileWriteString.                |
//| No DLL imports, no WebRequest.                                   |
//|                                                                  |
//| Output (read by scripts/gate2_compare_mt5.py):                   |
//|   gate2/<id>.ticks.csv  time_msc,bid,ask                         |
//|   gate2/<id>.fills.csv  tick_index,time_msc,entry,reason,price,  |
//|                         volume,commission,profit                 |
//|   gate2/<id>.bars.csv   time_s,open,high,low,close,tick_volume   |
//| Every row is also printed to the tester journal with the prefix  |
//| "GATE2|" in case the tester agent cannot write to the chosen     |
//| folder (not stated in the reference: open question U11).         |
//+------------------------------------------------------------------+
#property strict

input string InpFixture = "GT-06-A";                    // fixture id (output file names)
input string InpOrders  = "0:BUY:0.10:109950:110200";   // at:SIDE:lots:sl:tp;...  prices in points, 0 = none ("orders_spec" in <id>.json)
input int    InpDigits  = 5;                            // price digits of the fixture
input bool   InpCommon  = true;                         // write to the terminals' common folder (FILE_COMMON)
input bool   InpJournal = true;                         // also print every row to the journal (switch off for real months)
input long   InpEndMsc  = 0;                            // ignore ticks and deals stamped after this time_msc (0 = no limit)
input bool   InpExtraBars = false;                      // also write the tester's H4 and D1 bars (<id>.bars_H4.csv, <id>.bars_D1.csv)

struct ScriptedOrder
  {
   int               at;      // 0-based index of the tick on which the order is sent
   bool              buy;
   double            lots;
   double            sl;      // price, 0 = none
   double            tp;
   bool              sent;
  };

ScriptedOrder g_orders[];
int      g_tick      = -1;             // index of the tick being handled
int      g_deals     = 0;              // history deals already logged
long     g_first_msc = 0;
int      g_hTicks    = INVALID_HANDLE;
int      g_hFills    = INVALID_HANDLE;
bool     g_ended     = false;          // a tick after InpEndMsc has been seen

int OpenOut(const string suffix)
  {
   int flags = FILE_WRITE | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      flags |= FILE_COMMON;
   string name = "gate2\\" + InpFixture + "." + suffix + ".csv";
   int handle = FileOpen(name, flags);
   if(handle == INVALID_HANDLE)
      PrintFormat("GATE2|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
   return handle;
  }

void Emit(const int handle, const string kind, const string row)
  {
   if(handle != INVALID_HANDLE)
      FileWriteString(handle, row + "\n");
   if(InpJournal)
      Print("GATE2|", kind, "|", row);
  }

bool ParseOrders()
  {
   ArrayResize(g_orders, 0);
   if(InpOrders == "")
      return true;
   string parts[];
   int n = StringSplit(InpOrders, StringGetCharacter(";", 0), parts);
   double point = MathPow(10.0, -InpDigits);
   for(int i = 0; i < n; i++)
     {
      string f[];
      if(StringSplit(parts[i], StringGetCharacter(":", 0), f) != 5 || (f[1] != "BUY" && f[1] != "SELL"))
        {
         PrintFormat("GATE2|ERROR|bad order spec '%s'", parts[i]);
         return false;
        }
      ArrayResize(g_orders, i + 1);
      g_orders[i].at   = (int)StringToInteger(f[0]);
      g_orders[i].buy  = (f[1] == "BUY");
      g_orders[i].lots = StringToDouble(f[2]);
      g_orders[i].sl   = NormalizeDouble(StringToInteger(f[3]) * point, InpDigits);
      g_orders[i].tp   = NormalizeDouble(StringToInteger(f[4]) * point, InpDigits);
      g_orders[i].sent = false;
     }
   return true;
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

//--- log every BUY/SELL deal that appeared in the history since the last call
void ScanDeals()
  {
   if(!HistorySelect(0, TimeCurrent() + 86400))
      return;
   int total = HistoryDealsTotal();
   for(int i = g_deals; i < total; i++)
     {
      ulong ticket = HistoryDealGetTicket(i);
      if(ticket == 0)
         continue;
      long type = HistoryDealGetInteger(ticket, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL)
         continue;                                         // skips the initial balance operation
      if(InpEndMsc > 0 && HistoryDealGetInteger(ticket, DEAL_TIME_MSC) > InpEndMsc)
         continue;                                         // executed by the tester after the guarded end
      long entry = HistoryDealGetInteger(ticket, DEAL_ENTRY);
      string e = entry == DEAL_ENTRY_IN ? "IN" : entry == DEAL_ENTRY_OUT ? "OUT" : entry == DEAL_ENTRY_INOUT ? "INOUT" : "OUT_BY";
      long reason = HistoryDealGetInteger(ticket, DEAL_REASON);
      string r = reason == DEAL_REASON_SL ? "SL" : reason == DEAL_REASON_TP ? "TP" : reason == DEAL_REASON_EXPERT ? "EXPERT" :
                 reason == DEAL_REASON_SO ? "SO" : "OTHER";
      Emit(g_hFills, "FILL", StringFormat("%d,%I64d,%s,%s,%s,%.2f,%.2f,%.2f", g_tick,
                                          HistoryDealGetInteger(ticket, DEAL_TIME_MSC), e, r,
                                          DoubleToString(HistoryDealGetDouble(ticket, DEAL_PRICE), InpDigits),
                                          HistoryDealGetDouble(ticket, DEAL_VOLUME),
                                          HistoryDealGetDouble(ticket, DEAL_COMMISSION),
                                          HistoryDealGetDouble(ticket, DEAL_PROFIT)));
     }
   g_deals = total;
  }

int WriteBars(const ENUM_TIMEFRAMES tf, const string suffix, const int seconds)
  {
   int handle = OpenOut(suffix);
   MqlRates rates[];
   ArraySetAsSeries(rates, false);                          // index 0 = oldest
   int n = g_tick >= 0 ? CopyRates(_Symbol, tf, (datetime)(g_first_msc / 1000 / seconds * seconds),
                              InpEndMsc > 0 ? (datetime)(InpEndMsc / 1000) : TimeCurrent(), rates) : 0;
   for(int i = 0; i < n; i++)
      Emit(handle, "BAR", StringFormat("%I64d,%s,%s,%s,%s,%I64d", (long)rates[i].time,
                                       DoubleToString(rates[i].open, InpDigits), DoubleToString(rates[i].high, InpDigits),
                                       DoubleToString(rates[i].low, InpDigits), DoubleToString(rates[i].close, InpDigits),
                                       rates[i].tick_volume));
   if(handle != INVALID_HANDLE)
      FileClose(handle);
   return n;
  }

int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("GATE2|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(!ParseOrders())
      return INIT_PARAMETERS_INCORRECT;
   g_hTicks = OpenOut("ticks");
   g_hFills = OpenOut("fills");
   return INIT_SUCCEEDED;
  }

void OnTick()
  {
   MqlTick t;
   if(!SymbolInfoTick(_Symbol, t))
      return;
   //--- end guard: the tester range is run one day longer than the data (it does not deliver ticks stamped
   //--- 23:59:59 on the day before ToDate); nothing after InpEndMsc may reach the logs or trigger an order
   if(InpEndMsc > 0 && t.time_msc > InpEndMsc)
     {
      if(!g_ended)
        {
         ScanDeals();
         g_ended = true;
         PrintFormat("GATE2|END|first tick after the end guard: %I64d > %I64d", t.time_msc, InpEndMsc);
        }
      return;
     }
   g_tick++;
   if(g_tick == 0)
      g_first_msc = t.time_msc;
   Emit(g_hTicks, "TICK", StringFormat("%I64d,%s,%s", t.time_msc, DoubleToString(t.bid, InpDigits), DoubleToString(t.ask, InpDigits)));
   ScanDeals();                                            // SL/TP deals the tester executed on or before this tick
   for(int i = 0; i < ArraySize(g_orders); i++)
     {
      if(g_orders[i].sent || g_orders[i].at != g_tick)
         continue;
      g_orders[i].sent = true;
      MqlTradeRequest req;
      MqlTradeResult  res;
      ZeroMemory(req);
      ZeroMemory(res);
      req.action       = TRADE_ACTION_DEAL;
      req.symbol       = _Symbol;
      req.volume       = g_orders[i].lots;
      req.type         = g_orders[i].buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
      req.price        = g_orders[i].buy ? t.ask : t.bid;
      req.sl           = g_orders[i].sl;
      req.tp           = g_orders[i].tp;
      req.deviation    = 0;
      req.magic        = 20261115;
      req.type_filling = Filling();
      ResetLastError();
      if(!OrderSend(req, res))
         PrintFormat("GATE2|ERROR|OrderSend failed on tick %d: retcode %u, error %d", g_tick, res.retcode, GetLastError());
      ScanDeals();                                         // the market deal itself
     }
  }

void OnDeinit(const int reason)
  {
   ScanDeals();
   //--- bars as the tester holds them for this symbol (bar-construction parity)
   int n = WriteBars(PERIOD_M1, "bars", 60);
   if(InpExtraBars)
     {
      WriteBars(PERIOD_H4, "bars_H4", 14400);
      WriteBars(PERIOD_D1, "bars_D1", 86400);
     }
   PrintFormat("GATE2|SUMMARY|%s: ticks %d, history deals %d, M1 bars %d", InpFixture, g_tick + 1, g_deals, n);
   if(g_hTicks != INVALID_HANDLE)
      FileClose(g_hTicks);
   if(g_hFills != INVALID_HANDLE)
      FileClose(g_hFills);
  }
//+------------------------------------------------------------------+
