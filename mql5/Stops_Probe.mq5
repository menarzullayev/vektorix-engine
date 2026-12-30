//+------------------------------------------------------------------+
//| Stops_Probe.mq5                                                  |
//| MEASURES which stop-distance rule the MT5 Strategy Tester applies|
//| to market orders with attached SL / TP on a custom symbol.       |
//|                                                                  |
//| Background: the tester rejected                                  |
//|   instant sell 4.7 at 1.13176 sl 1.13197 tp 1.13137 (bid 1.13176|
//|   ask 1.13193, 17 points) with [Invalid stops] (10016) while     |
//|   hundreds of other attached-stop entries were accepted.         |
//|                                                                  |
//| This EA never trades for profit. While FLAT, at probe ticks it   |
//| sends ONE request per method for a chosen (side, level, offset): |
//|   CHECK    OrderCheck of the market order with the stops         |
//|   ATTACHED OrderSend of the market order with the stops          |
//|   MODIFY   OrderSend of the market order WITHOUT stops, then     |
//|            TRADE_ACTION_SLTP with the same levels                |
//| and closes any filled position on the same tick (rows with       |
//| method CLOSE). Every attempt is one CSV row.                     |
//|                                                                  |
//| Grid: per observed spread value s (points) the EA walks the      |
//|   side {sell, buy} x level {SL, TP} x k grid once (InpPasses     |
//|   times), where k runs from InpKMin to 2*s+InpKExtra plus three  |
//|   far control offsets. The probed level sits k points from the   |
//|   natural reference: sell SL = ask + k, sell TP = bid - k,       |
//|   buy SL = bid - k, buy TP = ask + k. The other level is placed |
//|   InpFarPts points away. The grid is advanced by InpSteps steps  |
//|   (default 4 = both sides x both levels at the same k) on every  |
//|   InpEvery-th tick that carries spread s, so each spread value is|
//|   probed over its whole k range even when it is rare (a spread of|
//|   30 points occurs on ~50 of 88k ticks of the probe window). Set |
//|   InpSteps=1 for strictly one combination per tick.              |
//|                                                                  |
//| Exact failing quote: on the first tick at/after InpExactMsc whose|
//|   bid/ask equal InpExactBid/InpExactAsk (or, after InpExactWait- |
//|   Msc without such a tick, on the first tick after the wait, with|
//|   exact_match=0 in the aux column) the EA sends the failing sell |
//|   (SL InpExactSl + 0..InpExactVariants points, TP InpExactTp) at |
//|   InpExactVolume and at the minimum volume, then sweeps all four |
//|   side x level combinations over k on that very quote (stage     |
//|   EXACTQ). Volume is a probe dimension because the original      |
//|   failure was a 4.7 lot order.                                   |
//|                                                                  |
//| Output (common folder, subfolder turtle\):                       |
//|   <InpName>.probe.csv        one row per attempt                 |
//|   <InpName>.probe.props.csv  key,value symbol / account facts    |
//| No balance, equity or profit column is written.                  |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"

input string InpName         = "stops_probe";                  // output file prefix
input string InpSymbol       = "SPD_EURUSD_2019_02_w1_UTC_x15"; // custom symbol that must be the tester symbol
input bool   InpCommon       = true;                           // FILE_COMMON
input int    InpEvery        = 1;                              // probe on every N-th tick that carries the same spread value
input int    InpSteps        = 4;                              // grid steps taken on one probe tick (1 = one combination per tick)
input int    InpPasses       = 1;                              // full grid passes per spread value
input int    InpMaxProbes    = 40000;                          // hard cap on generic grid attempts
input int    InpMaxSpreadPts = 80;                             // ticks with a wider spread are not probed
input int    InpKMin         = -2;                             // smallest offset (points)
input int    InpKExtra       = 5;                              // largest offset = 2 * spread + InpKExtra
input int    InpFarPts       = 500;                            // distance of the level that is NOT probed
input int    InpMethods      = 7;                              // bit mask: 1 CHECK, 2 ATTACHED, 4 MODIFY
input double InpVolume       = 0.0;                            // generic grid volume, 0 = SYMBOL_VOLUME_MIN
input long   InpExactMsc     = 1549860877622;                  // time_msc of the failing tick (2019-02-11 04:54:37.622 UTC)
input double InpExactBid     = 1.13176;
input double InpExactAsk     = 1.13193;
input double InpExactSl      = 1.13197;                        // failing sell stop loss
input double InpExactTp      = 1.13137;                        // failing sell take profit
input double InpExactVolume  = 4.7;
input int    InpExactVariants = 20;                            // SL variants +0 .. +N points
input long   InpExactWaitMsc = 600000;                         // give up waiting for the exact quote after this long

const long   MAGIC = 20261118;

int      g_h         = INVALID_HANDLE;
int      g_rows      = 0;
int      g_digits    = 5;
double   g_pt        = 0.00001;
double   g_volMin    = 0.01;
long     g_stopsLvl  = 0;
long     g_tick      = 0;
int      g_probes    = 0;
bool     g_halt      = false;
bool     g_exactDone = false;
string   g_stage     = "GRID";

int      g_seq[];                   // per spread value: grid steps handed out
int      g_cnt[];                   // per spread value: ticks seen
int      g_rcCode[64];
int      g_rcN[64];
int      g_rcUsed    = 0;

//--- the quote the current attempt is made on
long     q_msc    = 0;
double   q_bid    = 0.0;
double   q_ask    = 0.0;
int      q_spread = 0;              // from the tick, in points
long     q_sspread = 0;             // SYMBOL_SPREAD at the same moment
double   q_sbid   = 0.0;            // SYMBOL_BID / SYMBOL_ASK as the symbol reports them
double   q_sask   = 0.0;

//+------------------------------------------------------------------+
string Px(const double v)
  {
   return DoubleToString(v, g_digits);
  }

string Clean(const string s)
  {
   string r = s;
   StringReplace(r, ",", ";");
   StringReplace(r, "\"", "'");
   StringReplace(r, "\r", " ");
   StringReplace(r, "\n", " ");
   return r;
  }

void Put(const int handle, const string row)
  {
   if(handle != INVALID_HANDLE)
      FileWriteString(handle, row + "\n");
  }

void Count(const long code)
  {
   for(int i = 0; i < g_rcUsed; i++)
      if(g_rcCode[i] == (int)code)
        {
         g_rcN[i]++;
         return;
        }
   if(g_rcUsed < 64)
     {
      g_rcCode[g_rcUsed] = (int)code;
      g_rcN[g_rcUsed] = 1;
      g_rcUsed++;
     }
  }

//--- one CSV row; CLOSE rows are written but not counted in the retcode summary
void Row(const string method, const bool buy, const string probed, const long k, const double vol, const double sl, const double tp,
         const long retcode, const string text, const double deal, const string aux)
  {
   string s = g_stage + "," + IntegerToString(g_tick) + "," + IntegerToString(q_msc) + "," + Px(q_bid) + "," + Px(q_ask) + "," +
              IntegerToString(q_spread) + "," + IntegerToString(q_sspread) + "," + Px(q_sbid) + "," + Px(q_sask) + "," +
              IntegerToString(g_stopsLvl) + "," + (buy ? "BUY" : "SELL") + "," + probed + "," + IntegerToString(k) + "," +
              DoubleToString(vol, 2) + "," + Px(sl) + "," + Px(tp) + "," + method + "," + IntegerToString(retcode) + "," +
              Clean(text) + "," + Px(deal) + "," + Clean(aux);
   Put(g_h, s);
   g_rows++;
   if(method != "CLOSE")
      Count(retcode);
   if((g_rows % 500) == 0 && g_h != INVALID_HANDLE)
      FileFlush(g_h);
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

bool IsOk(const uint rc)
  {
   return rc == (uint)TRADE_RETCODE_DONE || rc == (uint)TRADE_RETCODE_PLACED;
  }

void FillDeal(MqlTradeRequest &req, const bool buy, const double vol, const double sl, const double tp)
  {
   ZeroMemory(req);
   req.action       = TRADE_ACTION_DEAL;
   req.symbol       = _Symbol;
   req.volume       = NormalizeDouble(vol, 2);
   req.type         = buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   req.price        = buy ? q_ask : q_bid;
   req.sl           = sl;
   req.tp           = tp;
   req.deviation    = 0;
   req.magic        = MAGIC;
   req.type_filling = Filling();
  }

bool FindPos(ulong &ticket, bool &isBuy, double &vol)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong tk = PositionGetTicket(i);
      if(tk == 0)
         continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != MAGIC)
         continue;
      ticket = tk;
      isBuy  = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      vol    = PositionGetDouble(POSITION_VOLUME);
      return true;
     }
   return false;
  }

//--- close every position of this EA on the current quote; true = flat afterwards
bool CloseAll()
  {
   for(int n = 0; n < 3; n++)
     {
      ulong tk = 0;
      bool isBuy = false;
      double vol = 0.0;
      if(!FindPos(tk, isBuy, vol))
         return true;
      MqlTradeRequest req;
      MqlTradeResult  res;
      ZeroMemory(req);
      ZeroMemory(res);
      req.action       = TRADE_ACTION_DEAL;
      req.symbol       = _Symbol;
      req.position     = tk;
      req.volume       = vol;
      req.type         = isBuy ? ORDER_TYPE_SELL : ORDER_TYPE_BUY;
      req.price        = isBuy ? q_bid : q_ask;
      req.deviation    = 0;
      req.magic        = MAGIC;
      req.type_filling = Filling();
      ResetLastError();
      bool sent = OrderSend(req, res);
      Row("CLOSE", !isBuy, "-", 0, vol, 0.0, 0.0, (long)res.retcode, res.comment, res.price, sent ? "sent" : "send_failed err " + IntegerToString(GetLastError()));
     }
   ulong tk2 = 0;
   bool b2 = false;
   double v2 = 0.0;
   return !FindPos(tk2, b2, v2);
  }

//--- method CHECK
void DoCheck(const bool buy, const string probed, const long k, const double vol, const double sl, const double tp)
  {
   MqlTradeRequest req;
   MqlTradeCheckResult chk;
   FillDeal(req, buy, vol, sl, tp);
   ZeroMemory(chk);
   ResetLastError();
   bool ok = OrderCheck(req, chk);
   Row("CHECK", buy, probed, k, vol, sl, tp, (long)chk.retcode, chk.comment, 0.0, ok ? "check_true" : "check_false");
  }

//--- method ATTACHED
void DoAttached(const bool buy, const string probed, const long k, const double vol, const double sl, const double tp)
  {
   MqlTradeRequest req;
   MqlTradeResult  res;
   FillDeal(req, buy, vol, sl, tp);
   ZeroMemory(res);
   ResetLastError();
   bool sent = OrderSend(req, res);
   string aux = sent ? "sent" : "send_failed err " + IntegerToString(GetLastError());
   Row("ATTACHED", buy, probed, k, vol, sl, tp, (long)res.retcode, res.comment, IsOk(res.retcode) ? res.price : 0.0, aux);
   if(IsOk(res.retcode) && !CloseAll())
     {
      Print("PROBE|ERROR|could not return to flat after ATTACHED");
      g_halt = true;
     }
  }

//--- method MODIFY: market order without stops, then TRADE_ACTION_SLTP with the same levels
void DoModify(const bool buy, const string probed, const long k, const double vol, const double sl, const double tp)
  {
   MqlTradeRequest req;
   MqlTradeResult  res;
   FillDeal(req, buy, vol, 0.0, 0.0);
   ZeroMemory(res);
   ResetLastError();
   bool sent = OrderSend(req, res);
   if(!IsOk(res.retcode))
     {
      Row("MODIFY", buy, probed, k, vol, sl, tp, (long)res.retcode, res.comment, 0.0,
          "OPEN_FAILED sent=" + (sent ? "1" : "0"));
      return;
     }
   double openPx = res.price;
   ulong tk = 0;
   bool isBuy = false;
   double pv = 0.0;
   if(!FindPos(tk, isBuy, pv))
     {
      Row("MODIFY", buy, probed, k, vol, sl, tp, (long)res.retcode, res.comment, openPx, "NO_POSITION_AFTER_OPEN");
      return;
     }
   MqlTradeRequest mod;
   MqlTradeResult  mres;
   ZeroMemory(mod);
   ZeroMemory(mres);
   mod.action   = TRADE_ACTION_SLTP;
   mod.symbol   = _Symbol;
   mod.position = tk;
   mod.sl       = sl;
   mod.tp       = tp;
   mod.magic    = MAGIC;
   ResetLastError();
   bool msent = OrderSend(mod, mres);
   Row("MODIFY", buy, probed, k, vol, sl, tp, (long)mres.retcode, mres.comment, openPx,
       msent ? "open=" + IntegerToString((long)res.retcode) : "send_failed err " + IntegerToString(GetLastError()));
   if(!CloseAll())
     {
      Print("PROBE|ERROR|could not return to flat after MODIFY");
      g_halt = true;
     }
  }

//--- one probe: every enabled method on the same quote
void Attempt(const bool buy, const string probed, const long k, const double vol, const double sl, const double tp)
  {
   if(g_halt)
      return;
   if(!CloseAll())
     {
      Print("PROBE|ERROR|not flat before a probe");
      g_halt = true;
      return;
     }
   if((InpMethods & 1) != 0)
      DoCheck(buy, probed, k, vol, sl, tp);
   if((InpMethods & 2) != 0)
      DoAttached(buy, probed, k, vol, sl, tp);
   if((InpMethods & 4) != 0 && !g_halt)
      DoModify(buy, probed, k, vol, sl, tp);
  }

//--- stop levels of a single-level probe; the other level is InpFarPts away
void Levels(const bool buy, const bool probeTp, const long k, double &sl, double &tp)
  {
   const double off = (double)k * g_pt;
   const double farD = (double)InpFarPts * g_pt;
   if(!buy)
     {
      sl = NormalizeDouble(probeTp ? q_ask + farD : q_ask + off, g_digits);
      tp = NormalizeDouble(probeTp ? q_bid - off : q_bid - farD, g_digits);
     }
   else
     {
      sl = NormalizeDouble(probeTp ? q_bid - farD : q_bid - off, g_digits);
      tp = NormalizeDouble(probeTp ? q_ask + off : q_ask + farD, g_digits);
     }
  }

void ProbeOne(const bool buy, const bool probeTp, const long k, const double vol)
  {
   double sl = 0.0, tp = 0.0;
   Levels(buy, probeTp, k, sl, tp);
   Attempt(buy, probeTp ? "TP" : "SL", k, vol, sl, tp);
  }

//--- k values of one spread value: InpKMin .. 2*s+InpKExtra, then three far controls
int GridLen(const int s)
  {
   return (2 * s + InpKExtra - InpKMin + 1) + 3;
  }

long GridK(const int s, const int ki)
  {
   const int nk0 = 2 * s + InpKExtra - InpKMin + 1;
   if(ki < nk0)
      return InpKMin + ki;
   const int j = ki - nk0;
   if(j == 0)
      return InpFarPts / 5;
   if(j == 1)
      return InpFarPts / 2;
   return InpFarPts - 1;
  }

//--- the failing configuration and a sweep on its quote
void RunExact()
  {
   const double volMin = g_volMin;
   double vols[2];
   int nv = 0;
   vols[nv++] = InpExactVolume;
   if(MathAbs(InpExactVolume - volMin) > 1e-9)
      vols[nv++] = volMin;
   g_stage = "EXACT";
   for(int vi = 0; vi < nv; vi++)
      for(int v = 0; v <= InpExactVariants && !g_halt; v++)
        {
         const double sl = NormalizeDouble(InpExactSl + (double)v * g_pt, g_digits);
         const double tp = NormalizeDouble(InpExactTp, g_digits);
         const long k = (long)MathRound((sl - q_ask) / g_pt);
         Attempt(false, "BOTH", k, vols[vi], sl, tp);
        }
   g_stage = "EXACTQ";
   const int kmax = 2 * q_spread + InpKExtra;
   for(int side = 0; side < 2; side++)
      for(int lvl = 0; lvl < 2; lvl++)
         for(int k = InpKMin; k <= kmax && !g_halt; k++)
            ProbeOne(side == 1, lvl == 1, k, volMin);
   g_stage = "GRID";
  }

//+------------------------------------------------------------------+
void Prop(const int h, const string key, const string value)
  {
   Put(h, key + "," + Clean(value));
   PrintFormat("PROBE|PROP|%s=%s", key, value);
  }

string ModeBits(const long v, const string a, const long fa, const string b, const long fb, const string c, const long fc)
  {
   string r = "";
   if((v & fa) != 0)
      r += a + "|";
   if((v & fb) != 0)
      r += b + "|";
   if((v & fc) != 0)
      r += c + "|";
   return r;
  }

int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("PROBE|ERROR|this EA runs in the Strategy Tester only");
      return INIT_FAILED;
     }
   if(InpSymbol != "" && InpSymbol != _Symbol)
     {
      PrintFormat("PROBE|ERROR|tester symbol %s differs from InpSymbol %s", _Symbol, InpSymbol);
      return INIT_FAILED;
     }
   if(InpEvery < 1 || InpSteps < 1 || InpPasses < 1 || InpMaxSpreadPts < 1 || InpFarPts < 50 || InpMethods < 1 || InpMethods > 7 || InpKMin > 0)
     {
      Print("PROBE|ERROR|invalid input parameters");
      return INIT_PARAMETERS_INCORRECT;
     }
   g_digits   = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   g_pt       = SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   g_volMin   = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   g_stopsLvl = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL);
   if(g_pt <= 0.0 || g_volMin <= 0.0)
     {
      Print("PROBE|ERROR|symbol point or minimum volume is not positive");
      return INIT_FAILED;
     }
   ArrayResize(g_seq, InpMaxSpreadPts + 1);
   ArrayResize(g_cnt, InpMaxSpreadPts + 1);
   ArrayInitialize(g_seq, 0);
   ArrayInitialize(g_cnt, 0);

   int fl = FILE_WRITE | FILE_TXT | FILE_ANSI;
   if(InpCommon)
      fl |= FILE_COMMON;
   g_h = FileOpen("turtle\\" + InpName + ".probe.csv", fl);
   int hp = FileOpen("turtle\\" + InpName + ".probe.props.csv", fl);
   if(g_h == INVALID_HANDLE || hp == INVALID_HANDLE)
     {
      PrintFormat("PROBE|ERROR|FileOpen failed, error %d", GetLastError());
      if(g_h != INVALID_HANDLE)
         FileClose(g_h);
      if(hp != INVALID_HANDLE)
         FileClose(hp);
      g_h = INVALID_HANDLE;
      return INIT_FAILED;
     }
   Put(g_h, "stage,tick_no,time_msc,bid,ask,spread_points,sym_spread,sym_bid,sym_ask,stops_level,side,probed,k,vol,sl,tp,method,retcode,retcode_text,deal_price,aux");

   Put(hp, "key,value");
   Prop(hp, "symbol", _Symbol);
   Prop(hp, "digits", IntegerToString(g_digits));
   Prop(hp, "point", DoubleToString(g_pt, 10));
   Prop(hp, "tick_size", DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE), 10));
   Prop(hp, "tick_value", DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE), 6));
   Prop(hp, "contract_size", DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_TRADE_CONTRACT_SIZE), 2));
   Prop(hp, "volume_min", DoubleToString(g_volMin, 4));
   Prop(hp, "volume_max", DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX), 4));
   Prop(hp, "volume_step", DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP), 4));
   Prop(hp, "SYMBOL_TRADE_STOPS_LEVEL", IntegerToString(g_stopsLvl));
   Prop(hp, "SYMBOL_TRADE_FREEZE_LEVEL", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_TRADE_FREEZE_LEVEL)));
   Prop(hp, "SYMBOL_SPREAD_at_init", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_SPREAD)));
   Prop(hp, "SYMBOL_SPREAD_FLOAT", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_SPREAD_FLOAT)));
   Prop(hp, "SYMBOL_TRADE_MODE", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_TRADE_MODE)));
   Prop(hp, "SYMBOL_TRADE_EXEMODE", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_TRADE_EXEMODE)) +
        " (0 request, 1 instant, 2 market, 3 exchange)");
   Prop(hp, "SYMBOL_TRADE_CALC_MODE", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_TRADE_CALC_MODE)));
   long fm = SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE);
   Prop(hp, "SYMBOL_FILLING_MODE", IntegerToString(fm) + " " + ModeBits(fm, "FOK", SYMBOL_FILLING_FOK, "IOC", SYMBOL_FILLING_IOC, "-", 0));
   long om = SymbolInfoInteger(_Symbol, SYMBOL_ORDER_MODE);
   Prop(hp, "SYMBOL_ORDER_MODE", IntegerToString(om) + " " +
        ModeBits(om, "MARKET", SYMBOL_ORDER_MARKET, "LIMIT", SYMBOL_ORDER_LIMIT, "STOP", SYMBOL_ORDER_STOP) +
        ModeBits(om, "STOP_LIMIT", SYMBOL_ORDER_STOP_LIMIT, "SL", SYMBOL_ORDER_SL, "TP", SYMBOL_ORDER_TP));
   Prop(hp, "SYMBOL_EXPIRATION_MODE", IntegerToString(SymbolInfoInteger(_Symbol, SYMBOL_EXPIRATION_MODE)));
   Prop(hp, "ACCOUNT_MARGIN_MODE", IntegerToString(AccountInfoInteger(ACCOUNT_MARGIN_MODE)) + " (0 netting, 1 exchange, 2 hedging)");
   Prop(hp, "ACCOUNT_LEVERAGE", IntegerToString(AccountInfoInteger(ACCOUNT_LEVERAGE)));
   Prop(hp, "ACCOUNT_TRADE_ALLOWED", IntegerToString(AccountInfoInteger(ACCOUNT_TRADE_ALLOWED)));
   Prop(hp, "terminal_build", IntegerToString(TerminalInfoInteger(TERMINAL_BUILD)));
   Prop(hp, "InpMethods", IntegerToString(InpMethods));
   FileFlush(hp);
   FileClose(hp);
   return INIT_SUCCEEDED;
  }

void LoadQuote(const MqlTick &t)
  {
   q_msc     = t.time_msc;
   q_bid     = t.bid;
   q_ask     = t.ask;
   q_spread  = (int)MathRound((t.ask - t.bid) / g_pt);
   q_sspread = SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);
   q_sbid    = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   q_sask    = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
  }

void OnTick()
  {
   if(g_halt)
      return;
   MqlTick t;
   if(!SymbolInfoTick(_Symbol, t))
      return;
   g_tick++;
   LoadQuote(t);

   if(!g_exactDone && q_msc >= InpExactMsc)
     {
      const bool match = MathAbs(q_bid - InpExactBid) < g_pt * 0.5 && MathAbs(q_ask - InpExactAsk) < g_pt * 0.5;
      if(match || q_msc > InpExactMsc + InpExactWaitMsc)
        {
         g_exactDone = true;
         PrintFormat("PROBE|EXACT|tick %I64d time_msc %I64d bid %s ask %s exact_match=%d", g_tick, q_msc, Px(q_bid), Px(q_ask), match ? 1 : 0);
         if(!match)
            Put(g_h, "NOTE,exact quote never seen: the exact stage ran on the first tick after the wait (exact_match=0)");
         RunExact();
         if(g_halt)
            return;
        }
     }

   if(g_probes >= InpMaxProbes)
      return;
   const int s = q_spread;
   if(s < 0 || s > InpMaxSpreadPts)
      return;
   g_cnt[s]++;
   if((g_cnt[s] % InpEvery) != 0)
      return;
   const int nk = GridLen(s);
   const int per = 4 * nk;
   g_stage = "GRID";
   for(int st = 0; st < InpSteps && !g_halt && g_probes < InpMaxProbes; st++)
     {
      const int i = g_seq[s];
      if(i >= per * InpPasses)
         break;
      g_seq[s]++;
      const int j = i % per;
      const int combo = j % 4;
      const int ki = j / 4;
      ProbeOne((combo & 1) != 0, (combo & 2) != 0, GridK(s, ki), InpVolume > 0.0 ? InpVolume : g_volMin);
      g_probes++;
     }
  }

void OnDeinit(const int reason)
  {
   if(g_h != INVALID_HANDLE)
     {
      FileFlush(g_h);
      FileClose(g_h);
      g_h = INVALID_HANDLE;
     }
   int spreadsSeen = 0, spreadsDone = 0;
   for(int s = 0; s < ArraySize(g_cnt); s++)
     {
      if(g_cnt[s] > 0)
         spreadsSeen++;
      if(g_seq[s] > 0 && g_seq[s] >= GridLen(s) * 4 * InpPasses)
         spreadsDone++;
     }
   PrintFormat("PROBE|SUMMARY|ticks %I64d, grid attempts %d, rows %d, spread values seen %d, grids complete %d, exact stage done=%d, halted=%d",
               g_tick, g_probes, g_rows, spreadsSeen, spreadsDone, g_exactDone ? 1 : 0, g_halt ? 1 : 0);
   for(int i = 0; i < g_rcUsed; i++)
      PrintFormat("PROBE|SUMMARY|retcode %d: %d rows", g_rcCode[i], g_rcN[i]);
  }
//+------------------------------------------------------------------+
