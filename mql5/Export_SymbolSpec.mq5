//+------------------------------------------------------------------+
//| Export_SymbolSpec.mq5                                            |
//| Dumps the trading specification of the given symbols and the     |
//| non-secret account settings of the connected account to a CSV,   |
//| so that a broker's published conditions can be compared with     |
//| what the terminal actually reports.                              |
//|                                                                  |
//| Waits for the server connection before reading anything: values |
//| read before the account is synchronised are defaults, not facts. |
//|                                                                  |
//| Writes MQL5/Files/spec/<server>_<UTC stamp>.csv with the columns |
//|   retrieved_utc,server,company,scope,name,property,value         |
//| It never writes the account login, name, password or balance.    |
//| Read-only: no trading functions, no DLL, no WebRequest.          |
//+------------------------------------------------------------------+
#property script_show_inputs
#property strict

input string InpSymbols = "EURUSD,GBPUSD,XAUUSD";   // comma-separated symbol names exactly as the server lists them (with suffix)

int    g_handle = INVALID_HANDLE;
string g_stamp, g_server, g_company;

void Row(const string scope, const string name, const string property, const string value)
  {
   FileWriteString(g_handle, StringFormat("%s,%s,\"%s\",%s,%s,%s,\"%s\"\n", g_stamp, g_server, g_company, scope, name, property, value));
  }

string Sessions(const string symbol, const bool trade)
  {
   string out = "";
   for(int d = 0; d < 7; d++)
     {
      for(uint i = 0; i < 10; i++)
        {
         datetime from, to;
         bool ok = trade ? SymbolInfoSessionTrade(symbol, (ENUM_DAY_OF_WEEK)d, i, from, to)
                         : SymbolInfoSessionQuote(symbol, (ENUM_DAY_OF_WEEK)d, i, from, to);
         if(!ok)
            break;
         out += StringFormat("%d:%s-%s;", d, TimeToString(from, TIME_MINUTES | TIME_SECONDS), TimeToString(to, TIME_MINUTES | TIME_SECONDS));
        }
     }
   return out;
  }

void DumpSymbol(const string s)
  {
   if(!SymbolSelect(s, true))
     {
      Row("symbol", s, "ERROR", "symbol not found on this server");
      return;
     }
   Row("symbol", s, "description", SymbolInfoString(s, SYMBOL_DESCRIPTION));
   Row("symbol", s, "path", SymbolInfoString(s, SYMBOL_PATH));
   Row("symbol", s, "currency_base", SymbolInfoString(s, SYMBOL_CURRENCY_BASE));
   Row("symbol", s, "currency_profit", SymbolInfoString(s, SYMBOL_CURRENCY_PROFIT));
   Row("symbol", s, "currency_margin", SymbolInfoString(s, SYMBOL_CURRENCY_MARGIN));
   Row("symbol", s, "digits", IntegerToString(SymbolInfoInteger(s, SYMBOL_DIGITS)));
   Row("symbol", s, "point", DoubleToString(SymbolInfoDouble(s, SYMBOL_POINT), 8));
   Row("symbol", s, "tick_size", DoubleToString(SymbolInfoDouble(s, SYMBOL_TRADE_TICK_SIZE), 8));
   Row("symbol", s, "tick_value", DoubleToString(SymbolInfoDouble(s, SYMBOL_TRADE_TICK_VALUE), 8));
   Row("symbol", s, "tick_value_profit", DoubleToString(SymbolInfoDouble(s, SYMBOL_TRADE_TICK_VALUE_PROFIT), 8));
   Row("symbol", s, "tick_value_loss", DoubleToString(SymbolInfoDouble(s, SYMBOL_TRADE_TICK_VALUE_LOSS), 8));
   Row("symbol", s, "contract_size", DoubleToString(SymbolInfoDouble(s, SYMBOL_TRADE_CONTRACT_SIZE), 2));
   Row("symbol", s, "volume_min", DoubleToString(SymbolInfoDouble(s, SYMBOL_VOLUME_MIN), 4));
   Row("symbol", s, "volume_max", DoubleToString(SymbolInfoDouble(s, SYMBOL_VOLUME_MAX), 4));
   Row("symbol", s, "volume_step", DoubleToString(SymbolInfoDouble(s, SYMBOL_VOLUME_STEP), 4));
   Row("symbol", s, "volume_limit", DoubleToString(SymbolInfoDouble(s, SYMBOL_VOLUME_LIMIT), 4));
   Row("symbol", s, "stops_level_points", IntegerToString(SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL)));
   Row("symbol", s, "freeze_level_points", IntegerToString(SymbolInfoInteger(s, SYMBOL_TRADE_FREEZE_LEVEL)));
   Row("symbol", s, "spread_float", IntegerToString(SymbolInfoInteger(s, SYMBOL_SPREAD_FLOAT)));
   Row("symbol", s, "spread_points_now", IntegerToString(SymbolInfoInteger(s, SYMBOL_SPREAD)));
   Row("symbol", s, "trade_mode", EnumToString((ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(s, SYMBOL_TRADE_MODE)));
   Row("symbol", s, "execution_mode", EnumToString((ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(s, SYMBOL_TRADE_EXEMODE)));
   Row("symbol", s, "calc_mode", EnumToString((ENUM_SYMBOL_CALC_MODE)SymbolInfoInteger(s, SYMBOL_TRADE_CALC_MODE)));
   Row("symbol", s, "filling_mode_flags", IntegerToString(SymbolInfoInteger(s, SYMBOL_FILLING_MODE)));
   Row("symbol", s, "order_mode_flags", IntegerToString(SymbolInfoInteger(s, SYMBOL_ORDER_MODE)));
   Row("symbol", s, "swap_mode", EnumToString((ENUM_SYMBOL_SWAP_MODE)SymbolInfoInteger(s, SYMBOL_SWAP_MODE)));
   Row("symbol", s, "swap_long", DoubleToString(SymbolInfoDouble(s, SYMBOL_SWAP_LONG), 6));
   Row("symbol", s, "swap_short", DoubleToString(SymbolInfoDouble(s, SYMBOL_SWAP_SHORT), 6));
   Row("symbol", s, "swap_rollover3days", EnumToString((ENUM_DAY_OF_WEEK)SymbolInfoInteger(s, SYMBOL_SWAP_ROLLOVER3DAYS)));
   Row("symbol", s, "margin_initial", DoubleToString(SymbolInfoDouble(s, SYMBOL_MARGIN_INITIAL), 4));
   Row("symbol", s, "margin_maintenance", DoubleToString(SymbolInfoDouble(s, SYMBOL_MARGIN_MAINTENANCE), 4));
   Row("symbol", s, "margin_hedged", DoubleToString(SymbolInfoDouble(s, SYMBOL_MARGIN_HEDGED), 4));
   double m_init = 0, m_maint = 0;
   if(SymbolInfoMarginRate(s, ORDER_TYPE_BUY, m_init, m_maint))
      Row("symbol", s, "margin_rate_buy_initial/maintenance", DoubleToString(m_init, 6) + "/" + DoubleToString(m_maint, 6));
   MqlTick t;
   bool have_tick = SymbolInfoTick(s, t);
   Row("symbol", s, "last_tick_utc_msc", have_tick ? IntegerToString(t.time_msc) : "none");
   if(have_tick)
     {
      int dg = (int)SymbolInfoInteger(s, SYMBOL_DIGITS);
      Row("symbol", s, "last_tick_bid", DoubleToString(t.bid, dg));   // the price OrderCalcMargin is given below
      Row("symbol", s, "last_tick_ask", DoubleToString(t.ask, dg));
     }
   double lots[2] = {0.01, 1.0};
   for(int k = 0; k < 2 && have_tick; k++)
     {
      double mb = 0, ms = 0, pb = 0, ps = 0;
      string tag = DoubleToString(lots[k], 2);
      Row("symbol", s, "margin_buy_" + tag + "_lot_account_ccy", OrderCalcMargin(ORDER_TYPE_BUY, s, lots[k], t.ask, mb) ? DoubleToString(mb, 4) : "ERROR " + IntegerToString(GetLastError()));
      Row("symbol", s, "margin_sell_" + tag + "_lot_account_ccy", OrderCalcMargin(ORDER_TYPE_SELL, s, lots[k], t.bid, ms) ? DoubleToString(ms, 4) : "ERROR " + IntegerToString(GetLastError()));
      //--- profit of a one-point favourable move, as the server computes it
      double pt = SymbolInfoDouble(s, SYMBOL_POINT);
      Row("symbol", s, "profit_buy_" + tag + "_lot_plus_1_point", OrderCalcProfit(ORDER_TYPE_BUY, s, lots[k], t.ask, t.ask + pt, pb) ? DoubleToString(pb, 6) : "ERROR " + IntegerToString(GetLastError()));
      Row("symbol", s, "profit_sell_" + tag + "_lot_minus_1_point", OrderCalcProfit(ORDER_TYPE_SELL, s, lots[k], t.bid, t.bid - pt, ps) ? DoubleToString(ps, 6) : "ERROR " + IntegerToString(GetLastError()));
     }
   Row("symbol", s, "sessions_quote(day:from-to)", Sessions(s, false));
   Row("symbol", s, "sessions_trade(day:from-to)", Sessions(s, true));
  }

void OnStart()
  {
   int waited = 0;
   for(; waited < 120 && !(TerminalInfoInteger(TERMINAL_CONNECTED) && AccountInfoInteger(ACCOUNT_LOGIN) > 0 && AccountInfoInteger(ACCOUNT_LEVERAGE) > 0); waited++)
      Sleep(500);
   Sleep(3000);   // let the symbol and account settings arrive after the login
   g_stamp   = TimeToString(TimeGMT(), TIME_DATE | TIME_SECONDS);
   g_server  = AccountInfoString(ACCOUNT_SERVER);
   g_company = AccountInfoString(ACCOUNT_COMPANY);
   string stamp = g_stamp;
   StringReplace(stamp, ".", "");
   StringReplace(stamp, ":", "");
   StringReplace(stamp, " ", "_");
   string name = "spec\\" + g_server + "_" + stamp + ".csv";
   g_handle = FileOpen(name, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(g_handle == INVALID_HANDLE)
     {
      PrintFormat("FileOpen(%s) failed, error %d", name, GetLastError());
      return;
     }
   FileWriteString(g_handle, "retrieved_utc,server,company,scope,name,property,value\n");
   //--- account settings that describe trading conditions; nothing that identifies the holder
   Row("account", "-", "trade_mode", EnumToString((ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE)));
   Row("account", "-", "currency", AccountInfoString(ACCOUNT_CURRENCY));
   Row("account", "-", "leverage", IntegerToString(AccountInfoInteger(ACCOUNT_LEVERAGE)));
   Row("account", "-", "margin_mode", EnumToString((ENUM_ACCOUNT_MARGIN_MODE)AccountInfoInteger(ACCOUNT_MARGIN_MODE)));
   Row("account", "-", "connected_after_wait", IntegerToString(TerminalInfoInteger(TERMINAL_CONNECTED)) + " (waited " + IntegerToString(waited / 2) + " s)");
   Row("account", "-", "margin_mode_raw", IntegerToString(AccountInfoInteger(ACCOUNT_MARGIN_MODE)));
   Row("account", "-", "hedge_allowed", IntegerToString(AccountInfoInteger(ACCOUNT_HEDGE_ALLOWED)));
   Row("account", "-", "fifo_close", IntegerToString(AccountInfoInteger(ACCOUNT_FIFO_CLOSE)));
   Row("account", "-", "trade_allowed", IntegerToString(AccountInfoInteger(ACCOUNT_TRADE_ALLOWED)));
   Row("account", "-", "trade_expert", IntegerToString(AccountInfoInteger(ACCOUNT_TRADE_EXPERT)));
   Row("account", "-", "stopout_mode", EnumToString((ENUM_ACCOUNT_STOPOUT_MODE)AccountInfoInteger(ACCOUNT_MARGIN_SO_MODE)));
   Row("account", "-", "margin_call_level", DoubleToString(AccountInfoDouble(ACCOUNT_MARGIN_SO_CALL), 2));
   Row("account", "-", "stop_out_level", DoubleToString(AccountInfoDouble(ACCOUNT_MARGIN_SO_SO), 2));
   Row("account", "-", "limit_orders", IntegerToString(AccountInfoInteger(ACCOUNT_LIMIT_ORDERS)));
   Row("account", "-", "terminal_build", IntegerToString(TerminalInfoInteger(TERMINAL_BUILD)));
   Row("account", "-", "server_time_minus_gmt_seconds", IntegerToString((long)(TimeTradeServer() - TimeGMT())));

   string symbols[];
   int n = StringSplit(InpSymbols, StringGetCharacter(",", 0), symbols);
   for(int i = 0; i < n; i++)
      DumpSymbol(symbols[i]);
   FileClose(g_handle);
   PrintFormat("spec written to MQL5\\Files\\%s (%d symbols, server %s)", name, n, g_server);
  }
//+------------------------------------------------------------------+
