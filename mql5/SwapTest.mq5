//+------------------------------------------------------------------+
//| SwapTest.mq5                                                     |
//| Measures whether swap, commission or any other charge is really  |
//| booked on a DEMO account, by holding four 0.01-lot positions     |
//| across the rollover.                                             |
//|                                                                  |
//| InpAction = open | snapshot | close                              |
//|   open      opens BUY and SELL 0.01 lot on each symbol, once     |
//|   snapshot  writes positions (swap, profit) and every deal of    |
//|             the last 7 days that is not a plain buy/sell         |
//|   close     closes the test positions, then writes a snapshot    |
//|                                                                  |
//| SAFETY: refuses to do anything unless the account is a DEMO      |
//| account AND the server name contains "Trial" AND the login is    |
//| the expected one (compared, never printed). Volume is fixed      |
//| at the symbol minimum and capped at 0.01. It never writes the    |
//| login, the holder's name, the password or the balance.           |
//| No DLL, no WebRequest.                                           |
//+------------------------------------------------------------------+
#property script_show_inputs
#property strict

input string InpAction  = "snapshot";          // open | snapshot | close
input string InpSymbols = "EURUSD,XAUUSD";     // symbols to test
input long   InpMagic   = 20261116;            // marks the test positions
input bool   InpClose   = true;                // close the terminal when done
input long   InpExpectedLogin = 0;          // the only account this run may touch; 0 = refuse to trade (snapshot still allowed)

int g_file = INVALID_HANDLE;

void Line(const string kind, const string a, const string b = "", const string c = "", const string d = "", const string e = "", const string f = "")
  {
   FileWriteString(g_file, StringFormat("%s,%s,%s,%s,%s,%s,%s,%s\n", TimeToString(TimeTradeServer(), TIME_DATE | TIME_SECONDS), kind, a, b, c, d, e, f));
  }

bool DemoOnly()
  {
   bool demo = (ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO;
   bool trial = StringFind(AccountInfoString(ACCOUNT_SERVER), "Trial") >= 0;
   // the expected login is only COMPARED; neither value is printed or written anywhere
   bool expected = InpExpectedLogin != 0 && AccountInfoInteger(ACCOUNT_LOGIN) == InpExpectedLogin;
   bool reading  = InpAction == "snapshot" && InpExpectedLogin == 0;
   bool ok = demo && trial && (expected || reading);
   if(!ok)
      PrintFormat("SWAPTEST|REFUSED|demo=%d trial_server=%d expected_account=%d; nothing was done", (int)demo, (int)trial, (int)expected);
   return ok;
  }

int CountOurs(const string symbol, const long type)
  {
   int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t > 0 && PositionGetInteger(POSITION_MAGIC) == InpMagic && PositionGetString(POSITION_SYMBOL) == symbol && PositionGetInteger(POSITION_TYPE) == type)
         n++;
     }
   return n;
  }

void Send(const string symbol, const ENUM_ORDER_TYPE type, const double volume, const ulong position = 0)
  {
   MqlTradeRequest req;
   MqlTradeResult  res;
   ZeroMemory(req);
   ZeroMemory(res);
   MqlTick t;
   if(!SymbolInfoTick(symbol, t))
     {
      Line("ERROR", symbol, "no tick");
      return;
     }
   req.action       = TRADE_ACTION_DEAL;
   req.symbol       = symbol;
   req.volume       = volume;
   req.type         = type;
   req.price        = (type == ORDER_TYPE_BUY) ? t.ask : t.bid;
   req.deviation    = 50;
   req.magic        = InpMagic;
   req.comment      = "swaptest";
   req.position     = position;
   req.type_filling = ORDER_FILLING_FOK;
   bool ok = OrderSend(req, res);
   Line(position == 0 ? "OPEN" : "CLOSE", symbol, EnumToString(type), DoubleToString(volume, 2), DoubleToString(res.price, (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS)),
        IntegerToString(res.retcode), ok ? "sent" : "failed " + IntegerToString(GetLastError()));
  }

void Snapshot()
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      string s = PositionGetString(POSITION_SYMBOL);
      Line("POSITION", s, EnumToString((ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE)), DoubleToString(PositionGetDouble(POSITION_VOLUME), 2),
           TimeToString((datetime)PositionGetInteger(POSITION_TIME), TIME_DATE | TIME_SECONDS), "swap=" + DoubleToString(PositionGetDouble(POSITION_SWAP), 2),
           "profit=" + DoubleToString(PositionGetDouble(POSITION_PROFIT), 2));
     }
   if(!HistorySelect(TimeTradeServer() - 7 * 86400, TimeTradeServer() + 86400))
      return;
   for(int i = 0; i < HistoryDealsTotal(); i++)
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0)
         continue;
      ENUM_DEAL_TYPE type = (ENUM_DEAL_TYPE)HistoryDealGetInteger(d, DEAL_TYPE);
      bool ours = HistoryDealGetInteger(d, DEAL_MAGIC) == InpMagic;
      bool plain = (type == DEAL_TYPE_BUY || type == DEAL_TYPE_SELL);
      if(type == DEAL_TYPE_BALANCE)
         continue;                        // deposits are not a trading cost and would reveal the balance
      if(plain && !ours)
         continue;
      Line("DEAL", HistoryDealGetString(d, DEAL_SYMBOL), EnumToString(type), TimeToString((datetime)HistoryDealGetInteger(d, DEAL_TIME), TIME_DATE | TIME_SECONDS),
           "commission=" + DoubleToString(HistoryDealGetDouble(d, DEAL_COMMISSION), 2), "swap=" + DoubleToString(HistoryDealGetDouble(d, DEAL_SWAP), 2),
           "fee=" + DoubleToString(HistoryDealGetDouble(d, DEAL_FEE), 2) + " profit=" + DoubleToString(HistoryDealGetDouble(d, DEAL_PROFIT), 2));
     }
  }

void OnStart()
  {
   for(int w = 0; w < 120 && !(TerminalInfoInteger(TERMINAL_CONNECTED) && AccountInfoInteger(ACCOUNT_LEVERAGE) > 0); w++)
      Sleep(500);
   Sleep(3000);
   string stamp = TimeToString(TimeGMT(), TIME_DATE | TIME_SECONDS);
   StringReplace(stamp, ".", "");
   StringReplace(stamp, ":", "");
   StringReplace(stamp, " ", "_");
   string name = "swaptest\\" + InpAction + "_" + stamp + ".csv";
   g_file = FileOpen(name, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(g_file == INVALID_HANDLE)
     {
      PrintFormat("SWAPTEST|ERROR|FileOpen failed %d", GetLastError());
      return;
     }
   FileWriteString(g_file, "server_time,kind,a,b,c,d,e,f\n");
   Line("INFO", AccountInfoString(ACCOUNT_SERVER), "action=" + InpAction, "connected=" + IntegerToString(TerminalInfoInteger(TERMINAL_CONNECTED)),
        "trade_allowed=" + IntegerToString(TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)), "gmt=" + stamp);
   if(DemoOnly())
     {
      string symbols[];
      int n = StringSplit(InpSymbols, StringGetCharacter(",", 0), symbols);
      if(InpAction == "open")
        {
         for(int i = 0; i < n; i++)
           {
            SymbolSelect(symbols[i], true);
            double vol = MathMin(0.01, SymbolInfoDouble(symbols[i], SYMBOL_VOLUME_MIN));
            if(vol <= 0 || vol > 0.01)
              {
               Line("ERROR", symbols[i], "minimum volume is not 0.01; skipped");
               continue;
              }
            if(CountOurs(symbols[i], POSITION_TYPE_BUY) == 0)
               Send(symbols[i], ORDER_TYPE_BUY, vol);
            if(CountOurs(symbols[i], POSITION_TYPE_SELL) == 0)
               Send(symbols[i], ORDER_TYPE_SELL, vol);
           }
         Sleep(2000);
        }
      else if(InpAction == "close")
        {
         for(int i = PositionsTotal() - 1; i >= 0; i--)
           {
            ulong t = PositionGetTicket(i);
            if(t == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic)
               continue;
            string s = PositionGetString(POSITION_SYMBOL);
            bool buy = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY;
            Send(s, buy ? ORDER_TYPE_SELL : ORDER_TYPE_BUY, PositionGetDouble(POSITION_VOLUME), t);
           }
         Sleep(2000);
        }
      Snapshot();
     }
   else
      Line("REFUSED", "account check failed: demo, Trial server and expected login are all required");
   FileClose(g_file);
   PrintFormat("SWAPTEST|DONE|%s -> MQL5\\Files\\%s", InpAction, name);
   if(InpClose)
      TerminalClose(0);
  }
//+------------------------------------------------------------------+
