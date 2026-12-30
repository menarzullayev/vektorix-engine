//+------------------------------------------------------------------+
//| Gate2_ImportTicks.mq5                                            |
//| Gate 2 POC: import engine-neutral fixture ticks into a custom    |
//| symbol and read them back for a round-trip comparison.           |
//|                                                                  |
//| STATUS: written from the official MQL5 reference, NOT yet        |
//| compiled or executed (no MT5 terminal is installed). Treat every |
//| line as unverified until the first run.                          |
//|                                                                  |
//| Uses only documented functions: CustomSymbolCreate,              |
//| CustomSymbolSetInteger/Double, CustomTicksDelete,                |
//| CustomTicksReplace, CustomRatesReplace, CopyTicksRange, Bars,    |
//| FileOpen/FileRead*/FileReadArray.                                |
//| No DLL imports, no WebRequest, no trading functions.             |
//+------------------------------------------------------------------+
#property script_show_inputs
#property strict

input string InpFixture  = "GT-02";      // fixture id: reads MQL5/Files/gate2/<id>.csv
input string InpSymbol   = "GT_EURUSD";  // custom symbol name (Latin letters, digits, . _ & # only; max 31 chars)
input int    InpDigits   = 5;            // price digits of the fixture (5 = FX, 3 = gold)
input bool   InpRecreate = true;         // delete and recreate the custom symbol first
input bool   InpBinary   = false;        // read gate2/<id>.tk (24-byte records: int64 time_msc, double bid, double ask) instead of the CSV
input bool   InpRates    = false;        // also build M1 bid bars from the same ticks and apply them with CustomRatesReplace
input bool   InpClose    = false;        // close the terminal when done (clean shutdown saves the custom symbol)
input double InpContract = 100000.0;     // contract size of the custom symbol (100 for gold in the margin parity runs)
input bool   InpCfdMargin = false;       // margin = lots x contract x price / leverage (SYMBOL_CALC_MODE_CFDLEVERAGE) instead of the FOREX mode
input int    InpWarmup   = 0;            // flat M1 bars written BEFORE the first tick's day (the tester needs prior history to start on time)

//--- one record of a .tk file written by vektorix.backtest.mt5_ticks.write_tk (little-endian, no header)
struct TkRow
  {
   long              time_msc;
   double            bid;
   double            ask;
  };

int LoadTk(const string name, MqlTick &ticks[])
  {
   int handle = FileOpen(name, FILE_READ | FILE_BIN);
   if(handle == INVALID_HANDLE)
     {
      PrintFormat("FileOpen(%s) failed, error %d", name, GetLastError());
      return -1;
     }
   TkRow rows[];
   int n = (int)FileReadArray(handle, rows);
   FileClose(handle);
   ArrayResize(ticks, n);
   for(int i = 0; i < n; i++)
     {
      ZeroMemory(ticks[i]);
      ticks[i].time_msc = rows[i].time_msc;
      ticks[i].time     = (datetime)(rows[i].time_msc / 1000);
      ticks[i].bid      = NormalizeDouble(rows[i].bid, InpDigits);
      ticks[i].ask      = NormalizeDouble(rows[i].ask, InpDigits);
      ticks[i].flags    = TICK_FLAG_BID | TICK_FLAG_ASK;
     }
   return n;
  }

//--- M1 bid bars from the ticks: a bar is [open, open + 60 s), a minute without ticks gives no bar.
//--- MqlRates.spread semantics are not stated in the reference (open question U10): the first tick's spread is used.
int BuildM1(const MqlTick &ticks[], const int n, MqlRates &rates[])
  {
   int m = 0;
   long cur = -1;
   double point = MathPow(10.0, -InpDigits);
   for(int i = 0; i < n; i++)
     {
      long minute = ticks[i].time_msc / 60000;
      if(minute != cur)
        {
         cur = minute;
         ArrayResize(rates, m + 1, 4096);
         ZeroMemory(rates[m]);
         rates[m].time = (datetime)(minute * 60);
         rates[m].open = rates[m].high = rates[m].low = rates[m].close = ticks[i].bid;
         rates[m].spread = (int)MathRound((ticks[i].ask - ticks[i].bid) / point);
         m++;
        }
      rates[m - 1].high  = MathMax(rates[m - 1].high, ticks[i].bid);
      rates[m - 1].low   = MathMin(rates[m - 1].low, ticks[i].bid);
      rates[m - 1].close = ticks[i].bid;
      rates[m - 1].tick_volume++;
     }
   return m;
  }

//--- read "time_msc,bid,ask" rows; rows are already in source order and must stay in it
int LoadCsv(const string name, MqlTick &ticks[])
  {
   int handle = FileOpen(name, FILE_READ | FILE_CSV | FILE_ANSI, ',');
   if(handle == INVALID_HANDLE)
     {
      PrintFormat("FileOpen(%s) failed, error %d", name, GetLastError());
      return -1;
     }
   int n = 0;
   while(!FileIsEnding(handle))
     {
      string ts = FileReadString(handle);
      if(ts == "")
         break;
      double bid = StringToDouble(FileReadString(handle));
      double ask = StringToDouble(FileReadString(handle));
      ArrayResize(ticks, n + 1, 4096);
      ZeroMemory(ticks[n]);
      ticks[n].time_msc = StringToInteger(ts);            // milliseconds since 1970-01-01 (UTC in our fixtures)
      ticks[n].time     = (datetime)(ticks[n].time_msc / 1000);
      ticks[n].bid      = NormalizeDouble(bid, InpDigits);
      ticks[n].ask      = NormalizeDouble(ask, InpDigits);
      ticks[n].flags    = TICK_FLAG_BID | TICK_FLAG_ASK;  // documented: flags are derived from fields > 0 anyway
      n++;
     }
   FileClose(handle);
   return n;
  }

//--- CustomTicksReplace does NOT sort; an out-of-order tick stops the replacement for that day
bool IsNonDecreasing(const MqlTick &ticks[], const int n)
  {
   for(int i = 1; i < n; i++)
      if(ticks[i].time_msc < ticks[i - 1].time_msc)
        {
         PrintFormat("order violation at row %d: %I64d < %I64d", i, ticks[i].time_msc, ticks[i - 1].time_msc);
         return false;
        }
   return true;
  }

void Import();

void OnStart()
  {
   Import();
   if(InpClose)
      TerminalClose(0);
  }

void Import()
  {
   MqlTick src[];
   int n = InpBinary ? LoadTk("gate2\\" + InpFixture + ".tk", src) : LoadCsv("gate2\\" + InpFixture + ".csv", src);
   if(n <= 0)
      return;
   if(!IsNonDecreasing(src, n))
      return;

   if(InpRecreate)
     {
      SymbolSelect(InpSymbol, false);
      CustomSymbolDelete(InpSymbol);
     }
   ResetLastError();
   if(!CustomSymbolCreate(InpSymbol, "Gate2"))
     {
      int err = GetLastError();
      if(err != 5304)                                     // ERR_CUSTOM_SYMBOL_EXIST is fine when not recreating
        {
         PrintFormat("CustomSymbolCreate failed, error %d", err);
         return;
        }
     }
   CustomSymbolSetInteger(InpSymbol, SYMBOL_DIGITS, InpDigits);
   CustomSymbolSetDouble(InpSymbol, SYMBOL_POINT, MathPow(10.0, -InpDigits));
   CustomSymbolSetDouble(InpSymbol, SYMBOL_TRADE_TICK_SIZE, MathPow(10.0, -InpDigits));
   CustomSymbolSetDouble(InpSymbol, SYMBOL_TRADE_CONTRACT_SIZE, InpContract);
   CustomSymbolSetDouble(InpSymbol, SYMBOL_VOLUME_MIN, 0.01);
   CustomSymbolSetDouble(InpSymbol, SYMBOL_VOLUME_STEP, 0.01);
   CustomSymbolSetDouble(InpSymbol, SYMBOL_VOLUME_MAX, 100.0);        // observed: without a maximum every order is rejected with "Invalid volume"
   CustomSymbolSetInteger(InpSymbol, SYMBOL_TRADE_MODE, SYMBOL_TRADE_MODE_FULL);
   CustomSymbolSetInteger(InpSymbol, SYMBOL_TRADE_CALC_MODE, InpCfdMargin ? SYMBOL_CALC_MODE_CFDLEVERAGE : SYMBOL_CALC_MODE_FOREX);
   //--- measured 2026-11-16: a freshly created custom symbol has a stops level of 5 points; the real broker symbols have 0
   //--- (EXNESS_BROKER_SPEC.json), and with 5 the tester rejects a stop that is 4 points from the quote (retcode 10016).
   CustomSymbolSetInteger(InpSymbol, SYMBOL_TRADE_STOPS_LEVEL, 0);
   CustomSymbolSetInteger(InpSymbol, SYMBOL_TRADE_FREEZE_LEVEL, 0);
   //--- observed: with a non-USD base/margin currency the tester starts downloading real EURUSD ticks from the
   //--- trade server for currency conversion. All three are USD so the test depends on our ticks only.
   CustomSymbolSetString(InpSymbol, SYMBOL_CURRENCY_BASE, "USD");
   CustomSymbolSetString(InpSymbol, SYMBOL_CURRENCY_PROFIT, "USD");
   CustomSymbolSetString(InpSymbol, SYMBOL_CURRENCY_MARGIN, "USD");
   //--- observed: with the default sessions an order on a Sunday tick (22:00 UTC market open on a UTC-clock import) is
   //--- rejected with "Market closed". Quotes and trading are allowed around the clock on every day: a tick means a market.
   int sessions_ok = 0;
   for(int d = 0; d < 7; d++)
     {
      ENUM_DAY_OF_WEEK day = (ENUM_DAY_OF_WEEK)d;
      bool q = CustomSymbolSetSessionQuote(InpSymbol, day, 0, (datetime)0, (datetime)86400);
      bool t = CustomSymbolSetSessionTrade(InpSymbol, day, 0, (datetime)0, (datetime)86400);
      if(q && t)
         sessions_ok++;
     }
   datetime s_from = 0, s_to = 0;
   bool has_sunday = SymbolInfoSessionTrade(InpSymbol, SUNDAY, 0, s_from, s_to);
   PrintFormat("%s: sessions set on %d of 7 days; Sunday trade session present=%s from %d s to %d s", InpFixture, sessions_ok,
               has_sunday ? "true" : "false", (int)s_from, (int)s_to);
   PrintFormat("%s: symbol %s currencies base=%s profit=%s margin=%s, volume max %.2f", InpFixture, InpSymbol,
               SymbolInfoString(InpSymbol, SYMBOL_CURRENCY_BASE), SymbolInfoString(InpSymbol, SYMBOL_CURRENCY_PROFIT),
               SymbolInfoString(InpSymbol, SYMBOL_CURRENCY_MARGIN), SymbolInfoDouble(InpSymbol, SYMBOL_VOLUME_MAX));
   CustomSymbolSetInteger(InpSymbol, SYMBOL_SPREAD_FLOAT, true);

   //--- observed (build 6320): with no history before the test start the tester moves the start to the end of the
   //--- range and delivers 0 ticks. Flat bars on the previous day give it history without touching the tick sequence.
   if(InpWarmup > 0)
     {
      MqlRates warm[];
      ArrayResize(warm, InpWarmup);
      datetime day = (datetime)(src[0].time_msc / 1000 / 86400 * 86400);
      for(int i = 0; i < InpWarmup; i++)
        {
         ZeroMemory(warm[i]);
         warm[i].time = day - (InpWarmup - i) * 60;
         warm[i].open = warm[i].high = warm[i].low = warm[i].close = src[0].bid;
         warm[i].tick_volume = 1;
         warm[i].spread = (int)MathRound((src[0].ask - src[0].bid) / MathPow(10.0, -InpDigits));
        }
      ResetLastError();
      int w = CustomRatesReplace(InpSymbol, warm[0].time, warm[InpWarmup - 1].time, warm);
      PrintFormat("%s: warm-up CustomRatesReplace applied %d of %d bars before %s, error %d", InpFixture, w, InpWarmup,
                  TimeToString(day), GetLastError());
     }

   long from_msc = src[0].time_msc;
   long to_msc   = src[n - 1].time_msc;
   CustomTicksDelete(InpSymbol, from_msc, to_msc);
   ResetLastError();
   int written = CustomTicksReplace(InpSymbol, from_msc, to_msc, src, n);
   PrintFormat("%s: CustomTicksReplace wrote %d of %d ticks, error %d", InpFixture, written, n, GetLastError());
   if(written < 0)
      return;

   //--- open question U1: are M1 bars built from the ticks automatically? Report the count before touching rates.
   SymbolSelect(InpSymbol, true);
   PrintFormat("%s: M1 bars after CustomTicksReplace (before any CustomRatesReplace): %d", InpFixture, Bars(InpSymbol, PERIOD_M1));
   if(InpRates)
     {
      MqlRates rates[];
      int m = BuildM1(src, n, rates);
      ResetLastError();
      int applied = CustomRatesReplace(InpSymbol, rates[0].time, rates[m - 1].time, rates);
      PrintFormat("%s: CustomRatesReplace applied %d of %d M1 bars, error %d; M1 bars now %d", InpFixture, applied, m, GetLastError(),
                  Bars(InpSymbol, PERIOD_M1));
     }

   //--- read back; COPY_TICKS_ALL returns ticks from past to present (index 0 = oldest)
   SymbolSelect(InpSymbol, true);
   MqlTick back[];
   ResetLastError();
   int got = CopyTicksRange(InpSymbol, back, COPY_TICKS_ALL, (ulong)from_msc, (ulong)to_msc);
   PrintFormat("%s: CopyTicksRange returned %d ticks, error %d", InpFixture, got, GetLastError());

   //--- write the read-back in the same text form as the input, for a byte-level diff outside MT5
   string out = "gate2\\" + InpFixture + ".readback.csv";
   int handle = FileOpen(out, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(handle == INVALID_HANDLE)
     {
      PrintFormat("FileOpen(%s) for writing failed, error %d", out, GetLastError());
      return;
     }
   for(int i = 0; i < got; i++)
      FileWriteString(handle, StringFormat("%I64d,%s,%s\n", back[i].time_msc,
                                           DoubleToString(back[i].bid, InpDigits), DoubleToString(back[i].ask, InpDigits)));
   FileClose(handle);

   //--- in-terminal summary; the authoritative comparison is the SHA-256 computed in Python
   int mismatches = MathAbs(got - n);
   for(int i = 0; i < MathMin(got, n); i++)
      if(back[i].time_msc != src[i].time_msc || back[i].bid != src[i].bid || back[i].ask != src[i].ask)
         mismatches++;
   PrintFormat("%s: source %d, read back %d, mismatching rows %d -> %s", InpFixture, n, got, mismatches,
               mismatches == 0 ? "ROUNDTRIP OK" : "ROUNDTRIP DIFFERS");
  }
//+------------------------------------------------------------------+
