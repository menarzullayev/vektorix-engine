//+------------------------------------------------------------------+
//| Margin_Parity.mq5                                                |
//| Margin parity test EA (research/MARGIN_PARITY_TEST_PLAN.md, M2   |
//| and M3). It contains NO trading logic: it sends scripted BUY     |
//| market orders at given times and logs what the Strategy Tester   |
//| does with them - accepted, refused for lack of free margin, or   |
//| closed by the tester's stop-out. Costs are zero.                 |
//| Tester only: refuses to start anywhere else.                     |
//|                                                                  |
//| Output (common folder): margin/<name>.events.csv                 |
//|   time_msc,kind,lots,price,retcode,margin,free,equity,balance    |
//|   kind: FILL | REFUSED | STOP_OUT | CLOSED_OTHER | ERROR         |
//|   account figures are read AFTER the event                       |
//| Documented functions only; no DLL imports, no WebRequest.        |
//+------------------------------------------------------------------+
#property strict

input string InpName   = "margin";
input int    InpDigits = 5;
input string InpOrders = "";       // time_msc:lots;...  (a BUY is sent on the first tick stamped at or after time_msc)
input long   InpEndMsc = 0;        // ignore ticks after this time_msc (0 = no limit)
input bool   InpCommon = true;

struct Scripted
  {
   long              at;
   double            lots;
   bool              sent;
  };

Scripted g_orders[];
int      g_file = INVALID_HANDLE;
ulong    g_known[];                // tickets of positions opened by this EA and still believed open
int      g_events = 0;

ENUM_ORDER_TYPE_FILLING Filling()
  {
   long modes = SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE);
   if((modes & SYMBOL_FILLING_FOK) != 0)
      return ORDER_FILLING_FOK;
   if((modes & SYMBOL_FILLING_IOC) != 0)
      return ORDER_FILLING_IOC;
   return ORDER_FILLING_RETURN;
  }

void Row(const long t, const string kind, const double lots, const double price, const uint retcode)
  {
   string line = StringFormat("%I64d,%s,%.2f,%s,%u,%.2f,%.2f,%.2f,%.2f", t, kind, lots, DoubleToString(price, InpDigits), retcode,
                              AccountInfoDouble(ACCOUNT_MARGIN), AccountInfoDouble(ACCOUNT_MARGIN_FREE),
                              AccountInfoDouble(ACCOUNT_EQUITY), AccountInfoDouble(ACCOUNT_BALANCE));
   if(g_file != INVALID_HANDLE)
     {
      FileWriteString(g_file, line + "\n");
      FileFlush(g_file);
     }
   g_events++;
  }

int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("MARGIN|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   string parts[];
   int n = StringSplit(InpOrders, ';', parts);
   ArrayResize(g_orders, 0);
   for(int i = 0; i < n; i++)
     {
      string f[];
      if(StringSplit(parts[i], ':', f) != 2)
         continue;
      int k = ArraySize(g_orders);
      ArrayResize(g_orders, k + 1);
      g_orders[k].at   = StringToInteger(f[0]);
      g_orders[k].lots = StringToDouble(f[1]);
      g_orders[k].sent = false;
     }
   g_file = FileOpen("margin\\" + InpName + ".events.csv", FILE_WRITE | FILE_TXT | FILE_ANSI | (InpCommon ? FILE_COMMON : 0));
   if(g_file == INVALID_HANDLE)
     {
      PrintFormat("MARGIN|ERROR|cannot open the output file, error %d", GetLastError());
      return INIT_FAILED;
     }
   FileWriteString(g_file, "time_msc,kind,lots,price,retcode,margin,free,equity,balance\n");
   PrintFormat("MARGIN|START|%s: orders %d, leverage %I64d, stop-out mode %I64d, stop-out level %.2f, margin call level %.2f, balance %.2f",
               InpName, ArraySize(g_orders), AccountInfoInteger(ACCOUNT_LEVERAGE), AccountInfoInteger(ACCOUNT_MARGIN_SO_MODE),
               AccountInfoDouble(ACCOUNT_MARGIN_SO_SO), AccountInfoDouble(ACCOUNT_MARGIN_SO_CALL), AccountInfoDouble(ACCOUNT_BALANCE));
   return INIT_SUCCEEDED;
  }

//--- a position we opened is gone: find its closing deal and log why
void CheckClosed()
  {
   for(int i = ArraySize(g_known) - 1; i >= 0; i--)
     {
      if(PositionSelectByTicket(g_known[i]))
         continue;
      ulong ticket = g_known[i];
      ArrayRemove(g_known, i, 1);
      if(!HistorySelectByPosition(ticket))
        {
         Row(0, "ERROR", 0, 0, 0);
         continue;
        }
      for(int d = HistoryDealsTotal() - 1; d >= 0; d--)
        {
         ulong deal = HistoryDealGetTicket(d);
         if(HistoryDealGetInteger(deal, DEAL_ENTRY) != DEAL_ENTRY_OUT)
            continue;
         long reason = HistoryDealGetInteger(deal, DEAL_REASON);
         Row(HistoryDealGetInteger(deal, DEAL_TIME_MSC), reason == DEAL_REASON_SO ? "STOP_OUT" : "CLOSED_OTHER",
             HistoryDealGetDouble(deal, DEAL_VOLUME), HistoryDealGetDouble(deal, DEAL_PRICE), (uint)reason);
         break;
        }
     }
  }

void OnTick()
  {
   MqlTick t;
   if(!SymbolInfoTick(_Symbol, t))
      return;
   if(InpEndMsc > 0 && t.time_msc > InpEndMsc)
      return;
   CheckClosed();
   for(int i = 0; i < ArraySize(g_orders); i++)
     {
      if(g_orders[i].sent || t.time_msc < g_orders[i].at)
         continue;
      g_orders[i].sent = true;
      MqlTradeRequest req;
      MqlTradeResult  res;
      ZeroMemory(req);
      ZeroMemory(res);
      req.action       = TRADE_ACTION_DEAL;
      req.symbol       = _Symbol;
      req.volume       = g_orders[i].lots;
      req.type         = ORDER_TYPE_BUY;
      req.price        = t.ask;
      req.deviation    = 0;
      req.magic        = 20261116;
      req.type_filling = Filling();
      ResetLastError();
      bool ok = OrderSend(req, res);
      if(ok && (res.retcode == TRADE_RETCODE_DONE || res.retcode == TRADE_RETCODE_PLACED))
        {
         ulong pos = res.order;                    // hedging account: the position ticket equals the opening order ticket
         if(PositionSelectByTicket(pos))
           {
            int k = ArraySize(g_known);
            ArrayResize(g_known, k + 1);
            g_known[k] = pos;
           }
         Row(t.time_msc, "FILL", g_orders[i].lots, res.price, res.retcode);
        }
      else
         Row(t.time_msc, "REFUSED", g_orders[i].lots, t.ask, res.retcode);
     }
  }

void OnDeinit(const int reason)
  {
   CheckClosed();
   PrintFormat("MARGIN|SUMMARY|%s: events %d, open positions %d", InpName, g_events, PositionsTotal());
   if(g_file != INVALID_HANDLE)
      FileClose(g_file);
  }
