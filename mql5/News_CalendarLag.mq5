//+------------------------------------------------------------------+
//| News_CalendarLag.mq5                                             |
//| Measures how late the built-in economic calendar delivers the    |
//| actual figures. Asks for calendar changes once a second and      |
//| appends every change to MQL5/Files/news/calendar_<start>.csv     |
//| with the UTC time it was seen (PC clock, 1 s resolution).        |
//| Every 5 minutes a "clock" row: time zone of the server and how   |
//| far its tick times are ahead of the PC clock.                    |
//| At the start: every event of the four countries and how often it  |
//| was released in the last 8 weeks (times only, no prices), to      |
//| events_<start>.csv. The list of traded events is chosen from it.  |
//| The time of every one of those releases goes to history_<start>.  |
//| Once an hour, 22 minutes past: the timetable of USD, EUR and GBP  |
//| figures from 24 h back to 7 days ahead, to schedule_<start>.csv,  |
//| so that a figure that never came is not overlooked.               |
//| Read-only: calendar and file output, no trading, no DLL.         |
//| vektorix/adapters/news/calendar_lag.py reads the file.                    |
//+------------------------------------------------------------------+
#property script_show_inputs
#property strict

input int  InpMinutes = 0;      // run time, 0 = until stopped
input bool InpClose   = true;   // close the terminal when done

string Utc(const datetime t)
  {
   MqlDateTime d;
   TimeToStruct(t, d);
   return StringFormat("%04d-%02d-%02dT%02d:%02d:%02d+00:00", d.year, d.mon, d.day, d.hour, d.min, d.sec);
  }

long g_base_ms = 0;               // PC clock in ms at GetTickCount64() = 0

//--- TimeGMT() has whole seconds: wait for the next one and tie the millisecond counter to it
void SyncClock()
  {
   datetime t = TimeGMT();
   while(TimeGMT() == t && !IsStopped())
      Sleep(1);
   g_base_ms = (long)TimeGMT() * 1000 - (long)GetTickCount64();
  }

string Value(const bool present, const double value) { return present ? DoubleToString(value, 6) : ""; }

string Unit(const MqlCalendarEvent &e) { return EnumToString(e.unit) + "|" + EnumToString(e.multiplier); }

void ExportEvents(const string stamp)
  {
   string countries[] = {"US", "EU", "DE", "GB"};
   int handle = FileOpen("news\\events_" + stamp + ".csv", FILE_WRITE | FILE_TXT | FILE_ANSI, 0, CP_UTF8);
   if(handle == INVALID_HANDLE)
     {
      PrintFormat("CALENDAR|ERROR|events file, error %d", GetLastError());
      return;
     }
   FileWriteString(handle, "country\tevent_id\timportance\ttype\ttime_mode\tunit\treleases_8_weeks\twith_forecast\tname\n");
   int history = FileOpen("news\\history_" + stamp + ".csv", FILE_WRITE | FILE_TXT | FILE_ANSI, 0, CP_UTF8);
   if(history != INVALID_HANDLE)
      FileWriteString(history, "scheduled_utc\tcountry\tevent_id\timportance\tforecast\n");
   datetime to = TimeTradeServer(), from = to - 56 * 86400;
   int offset = (int)MathRound((double)(to - TimeGMT()) / 900.0) * 900;
   for(int c = 0; c < ArraySize(countries); c++)
     {
      MqlCalendarEvent events[];
      int n = CalendarEventByCountry(countries[c], events);
      for(int i = 0; i < n; i++)
        {
         MqlCalendarValue values[];
         int got = CalendarValueHistoryByEvent(events[i].id, values, from, to), with_actual = 0, with_forecast = 0;
         for(int k = 0; k < got; k++)
           {
            with_actual += values[k].HasActualValue();
            with_forecast += values[k].HasActualValue() && values[k].HasForecastValue();
            if(values[k].HasActualValue() && history != INVALID_HANDLE)
               FileWriteString(history, StringFormat("%s\t%s\t%I64u\t%d\t%d\n", Utc(values[k].time - offset), countries[c], events[i].id, (int)events[i].importance, (int)values[k].HasForecastValue()));
           }
         string title = events[i].name;
         StringReplace(title, "\t", " ");
         FileWriteString(handle, StringFormat("%s\t%I64u\t%d\t%s\t%s\t%s\t%d\t%d\t%s\n", countries[c], events[i].id, (int)events[i].importance,
                         EnumToString(events[i].type), EnumToString(events[i].time_mode), Unit(events[i]), with_actual, with_forecast, title));
        }
     }
   FileClose(handle);
   if(history != INVALID_HANDLE)
      FileClose(history);
  }

void ExportSchedule(const int handle)
  {
   string currencies[] = {"USD", "EUR", "GBP"};
   datetime server = TimeTradeServer(), now = TimeGMT();
   int offset = (int)MathRound((double)(server - now) / 900.0) * 900, rows = 0;
   uint begin = GetTickCount();
   for(int c = 0; c < ArraySize(currencies); c++)
     {
      MqlCalendarValue values[];
      int got = CalendarValueHistory(values, server - 86400, server + 7 * 86400, NULL, currencies[c]);
      for(int i = 0; i < got; i++)
        {
         MqlCalendarEvent e;
         if(!CalendarEventById(values[i].event_id, e) || (int)e.importance < 2)
            continue;
         string title = e.name;
         StringReplace(title, "\t", " ");
         FileWriteString(handle, StringFormat("%s\t%s\t%I64u\t%I64u\t%s\t%d\t%s\t%d\t%s\n", Utc(now), Utc(values[i].time - offset), values[i].id, values[i].event_id,
                         currencies[c], (int)e.importance, EnumToString(e.time_mode), (int)values[i].HasForecastValue(), title));
         rows++;
        }
     }
   FileFlush(handle);
   PrintFormat("CALENDAR|SCHEDULE|%d figures in %d ms", rows, GetTickCount() - begin);
  }

void Measure()
  {
   for(int w = 0; w < 60 && !TerminalInfoInteger(TERMINAL_CONNECTED); w++)
      Sleep(1000);
   datetime start = TimeGMT();
   string stamp = TimeToString(start, TIME_DATE | TIME_SECONDS);
   StringReplace(stamp, ".", "");
   StringReplace(stamp, ":", "");
   StringReplace(stamp, " ", "_");
   string name = "news\\calendar_" + stamp + ".csv";
   int handle = FileOpen(name, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_SHARE_READ, 0, CP_UTF8);
   if(handle == INVALID_HANDLE)
     {
      PrintFormat("CALENDAR|ERROR|FileOpen(%s) failed, error %d", name, GetLastError());
      return;
     }
   FileWriteString(handle, "kind\tseen_utc\tscheduled_utc\tvalue_id\tevent_id\tcurrency\timportance\tactual\tforecast\tprevious\trevised\tname\tcountry\tunit\n");
   int schedule = FileOpen("news\\schedule_" + stamp + ".csv", FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_SHARE_READ, 0, CP_UTF8);
   if(schedule == INVALID_HANDLE)
     {
      PrintFormat("CALENDAR|ERROR|schedule file, error %d", GetLastError());
      FileClose(handle);
      return;
     }
   FileWriteString(schedule, "exported_utc\tscheduled_utc\tvalue_id\tevent_id\tcurrency\timportance\ttime_mode\tforecast\tname\n");
   ExportEvents(stamp);
   ulong change = 0;
   MqlCalendarValue values[];
   ResetLastError();
   for(int w = 0; w < 300 && change == 0 && !IsStopped(); w++)   // 0 until the terminal has loaded the calendar
     {
      CalendarValueLast(change, values);               // change_id = 0: only sets the starting point
      if(change == 0)
         Sleep(1000);
     }
   if(change == 0)
     {
      Print("CALENDAR|ERROR|the calendar did not load in 5 minutes");
      FileClose(handle);
      FileClose(schedule);
      return;
     }
   PrintFormat("CALENDAR|INFO|connected=%d change_id=%I64u error=%d file=%s", (int)TerminalInfoInteger(TERMINAL_CONNECTED), change, GetLastError(), name);
   long polls = 0, rows = 0, errors = 0;
   datetime beat = 0;
   long last_tick = 0, ticks = 0, ahead_ms = LONG_MIN;
   SyncClock();
   ExportSchedule(schedule);
   datetime exported = TimeGMT();
   while(!IsStopped() && (InpMinutes <= 0 || TimeGMT() - start < InpMinutes * 60))
     {
      ResetLastError();
      ArrayFree(values);
      int got = CalendarValueLast(change, values);
      datetime now = TimeGMT();
      int offset = (int)MathRound((double)(TimeTradeServer() - now) / 900.0) * 900;   // server time zone, in quarter hours
      if(GetLastError() != 0)
         errors++;
      polls++;
      for(int i = 0; i < got; i++)
        {
         MqlCalendarEvent e;
         MqlCalendarCountry c;
         if(!CalendarEventById(values[i].event_id, e) || !CalendarCountryById(e.country_id, c))
           {
            errors++;
            continue;
           }
         string title = e.name;
         StringReplace(title, "\t", " ");
         FileWriteString(handle, StringFormat("value\t%s\t%s\t%I64u\t%I64u\t%s\t%d\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", Utc(now), Utc(values[i].time - offset),
                         values[i].id, values[i].event_id, c.currency, (int)e.importance,
                         Value(values[i].HasActualValue(), values[i].GetActualValue()), Value(values[i].HasForecastValue(), values[i].GetForecastValue()),
                         Value(values[i].HasPreviousValue(), values[i].GetPreviousValue()), Value(values[i].HasRevisedValue(), values[i].GetRevisedValue()), title, c.code, Unit(e)));
         rows++;
        }
      if(now - beat >= 300)
        {
         FileWriteString(handle, StringFormat("heartbeat\t%s\t\t%I64d\t%I64d\t\t%d\t%I64u\t\t\t\tpolls, errors, connected, change id\t\t\n", Utc(now), polls, errors, (int)TerminalInfoInteger(TERMINAL_CONNECTED), change));
         //--- largest of all ticks = the one with the shortest way here; it is still too small by that network delay
         if(ticks > 0)
            FileWriteString(handle, StringFormat("clock\t%s\t\t%I64d\t%d\t\t0\t%s\t\t\t\tticks, server zone s, server minus PC s\t\t\n", Utc(now), ticks, offset, DoubleToString(ahead_ms / 1000.0, 3)));
         ticks = 0;
         ahead_ms = LONG_MIN;
         SyncClock();
         beat = now;
        }
      if(now - exported > 1800 && (now / 60) % 60 == 22)
        {
         ExportSchedule(schedule);
         exported = now;
        }
      FileFlush(handle);
      for(int k = 0; k < 20 && !IsStopped(); k++)
        {
         MqlTick tick;
         if(SymbolInfoTick(_Symbol, tick) && tick.time_msc != last_tick)
           {
            if(last_tick != 0)
              {
               ahead_ms = MathMax(ahead_ms, tick.time_msc - (long)offset * 1000 - (g_base_ms + (long)GetTickCount64()));
               ticks++;
              }
            last_tick = tick.time_msc;
           }
         Sleep(50);
        }
     }
   FileClose(handle);
   FileClose(schedule);
   PrintFormat("CALENDAR|DONE|%I64d polls, %I64d rows, %I64d errors, MQL5\\Files\\%s", polls, rows, errors, name);
  }

void OnStart()
  {
   Measure();
   if(InpClose)
      TerminalClose(0);
  }
