//+------------------------------------------------------------------+
//| Export_Ticks.mq5                                                 |
//| Writes the broker's own tick history of one symbol for a date    |
//| range to MQL5/Files/ticks/<symbol>_<from>_<to>.csv as            |
//|   time_msc,bid,ask                                               |
//| for an independent comparison with an archived tick dataset.     |
//| Read-only: CopyTicksRange and file output, no trading, no DLL.   |
//+------------------------------------------------------------------+
#property script_show_inputs
#property strict

input string InpSymbol = "EURUSD";
input string InpFrom   = "2026.10.19";   // first day (server time), inclusive
input string InpTo     = "2026.10.24";   // last day, inclusive
input bool   InpClose  = true;           // close the terminal when done

void Export()
  {
   //--- a start-up script runs before the terminal has logged in; without a connection the history is empty
   for(int w = 0; w < 60 && !TerminalInfoInteger(TERMINAL_CONNECTED); w++)
      Sleep(1000);
   PrintFormat("TICKS|INFO|connected=%d server=%s", (int)TerminalInfoInteger(TERMINAL_CONNECTED), AccountInfoString(ACCOUNT_SERVER));
   if(!SymbolSelect(InpSymbol, true))
     {
      PrintFormat("TICKS|ERROR|symbol %s not found", InpSymbol);
      return;
     }
   int digits = (int)SymbolInfoInteger(InpSymbol, SYMBOL_DIGITS);
   datetime day = StringToTime(InpFrom), last = StringToTime(InpTo);
   string from = InpFrom, to = InpTo;
   StringReplace(from, ".", "");
   StringReplace(to, ".", "");
   string name = "ticks\\" + InpSymbol + "_" + from + "_" + to + ".csv";
   int handle = FileOpen(name, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(handle == INVALID_HANDLE)
     {
      PrintFormat("TICKS|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
      return;
     }
   long total = 0;
   for(; day <= last; day += 86400)
     {
      MqlTick ticks[];
      int got = -1;
      MqlDateTime dt;
      TimeToStruct(day, dt);
      bool weekend = (dt.day_of_week == 6);                      // Saturday: nothing is expected
      for(int attempt = 0; attempt < 20 && (got < 0 || (got == 0 && !weekend)); attempt++)   // history arrives asynchronously: 0 first, data later
        {
         ResetLastError();
         got = CopyTicksRange(InpSymbol, ticks, COPY_TICKS_INFO, (ulong)day * 1000, (ulong)(day + 86400) * 1000 - 1);
         if(got <= 0 && !weekend)
            Sleep(3000);
        }
      if(got < 0)
        {
         PrintFormat("TICKS|ERROR|%s %s: CopyTicksRange failed, error %d", InpSymbol, TimeToString(day, TIME_DATE), GetLastError());
         continue;
        }
      for(int i = 0; i < got; i++)
         FileWriteString(handle, StringFormat("%I64d,%s,%s\n", ticks[i].time_msc, DoubleToString(ticks[i].bid, digits), DoubleToString(ticks[i].ask, digits)));
      total += got;
      PrintFormat("TICKS|DAY|%s %s: %d ticks", InpSymbol, TimeToString(day, TIME_DATE), got);
     }
   FileClose(handle);
   PrintFormat("TICKS|DONE|%s: %I64d ticks written to MQL5\\Files\\%s", InpSymbol, total, name);
  }

void OnStart()
  {
   Export();
   if(InpClose)
      TerminalClose(0);
  }
//+------------------------------------------------------------------+
