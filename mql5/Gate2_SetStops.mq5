//+------------------------------------------------------------------+
//| Gate2_SetStops.mq5                                               |
//| Sets SYMBOL_TRADE_STOPS_LEVEL and SYMBOL_TRADE_FREEZE_LEVEL of   |
//| every custom symbol whose name starts with InpPrefix to the      |
//| value measured on the real broker symbol (0 points, see          |
//| EXNESS_BROKER_SPEC.json). Measured 2026-11-16: a custom symbol   |
//| created with CustomSymbolCreate has a stops level of 5 points,   |
//| so the tester rejected an order whose stop was 4 points from the |
//| quote ("Invalid stops", retcode 10016).                          |
//| Writes one line per symbol to MQL5\Files\gate2\setstops.csv.     |
//+------------------------------------------------------------------+
#property script_show_inputs
#property strict

input string InpPrefix = "SPD_";
input int    InpStopsLevel = 0;
input int    InpFreezeLevel = 0;
input bool   InpClose = true;

void OnStart()
  {
   int h = FileOpen("gate2\\setstops.csv", FILE_WRITE | FILE_ANSI | FILE_TXT);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("SETSTOPS|ERROR|cannot open output, error %d", GetLastError());
      return;
     }
   FileWrite(h, "symbol,stops_before,freeze_before,stops_after,freeze_after,ok");
   int total = SymbolsTotal(false), seen = 0, changed = 0, failed = 0;
   for(int i = 0; i < total; i++)
     {
      string s = SymbolName(i, false);
      if(StringFind(s, InpPrefix) != 0 || !SymbolInfoInteger(s, SYMBOL_CUSTOM))
         continue;
      seen++;
      long sb = SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL), fb = SymbolInfoInteger(s, SYMBOL_TRADE_FREEZE_LEVEL);
      bool ok = CustomSymbolSetInteger(s, SYMBOL_TRADE_STOPS_LEVEL, InpStopsLevel) && CustomSymbolSetInteger(s, SYMBOL_TRADE_FREEZE_LEVEL, InpFreezeLevel);
      long sa = SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL), fa = SymbolInfoInteger(s, SYMBOL_TRADE_FREEZE_LEVEL);
      ok = ok && sa == InpStopsLevel && fa == InpFreezeLevel;
      if(ok && (sb != sa || fb != fa))
         changed++;
      if(!ok)
         failed++;
      FileWrite(h, StringFormat("%s,%d,%d,%d,%d,%d", s, sb, fb, sa, fa, (int)ok));
     }
   FileClose(h);
   PrintFormat("SETSTOPS|SUMMARY|custom symbols with prefix %s: %d, changed %d, failed %d", InpPrefix, seen, changed, failed);
   if(InpClose)
      TerminalClose(0);
  }
//+------------------------------------------------------------------+
