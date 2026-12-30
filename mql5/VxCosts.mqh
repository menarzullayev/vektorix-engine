//+------------------------------------------------------------------+
//| VxCosts.mqh                                                      |
//| Cost arithmetic shared by the parity EAs. It is the MQL5 twin of |
//| vektorix/backtest/costs.py (COST_MODEL_SPEC v1.0, SS-50): keep   |
//| the two files identical in meaning and in the ORDER of floating  |
//| point operations.                                                |
//|                                                                  |
//| Costs live in the EA's PRIVATE ledger, never in the tester:      |
//|  - spread stress is already in the imported ticks;               |
//|  - slippage: every execution is BOOKED at a price moved against  |
//|    the trade; orders, levels and sizes use the raw deal price;   |
//|  - commission: per lot, once per trade, booked at the close;     |
//|  - swap: rate x rollover weight x lots x point value, booked at  |
//|    the close; a rollover r counts when open_msc < r <= close_msc.|
//|                                                                  |
//| Realised result of a trade (lots = steps * lot_step):            |
//|   gross    = side * (exit_ledger - entry_ledger) * steps * sv    |
//|   balance += gross + swap_usd - commission_usd                   |
//| No DLL imports, documented functions only.                       |
//+------------------------------------------------------------------+
#property strict

input int    InpSlipPoints       = 0;      // slippage per execution, points (FX stress: 10)
input double InpSlipSpreadMult   = 0.0;    // slippage per execution as a multiple of the tick's spread (gold stress: 0.5)
input double InpCommissionPerLot = 0.0;    // round-turn commission per lot, account currency (SS-06B: 7)
input double InpSwapLong         = 0.0;    // swap of a long, points per lot per night (negative = cost)
input double InpSwapShort        = 0.0;    // swap of a short, points per lot per night
input string InpRolloversFile    = "";     // CSV rollover_msc,weight on the tick clock, ascending (may be empty)

long g_vxRollMsc[];
int  g_vxRollCum[];   // g_vxRollCum[i] = sum of the weights of the first i rollovers

long VxRoundHalfUp(const double x)
  {
   return (long)MathFloor(x + 0.5);
  }

//--- read the rollover file; returns false when it is named but cannot be read
bool VxCostsInit(const bool common)
  {
   ArrayResize(g_vxRollMsc, 0);
   ArrayResize(g_vxRollCum, 1);
   g_vxRollCum[0] = 0;
   if(InpRolloversFile == "")
      return true;
   int h = FileOpen(InpRolloversFile, FILE_READ | FILE_TXT | FILE_ANSI | (common ? FILE_COMMON : 0));
   if(h == INVALID_HANDLE)
     {
      PrintFormat("VXCOSTS|ERROR|cannot open the rollover file %s, error %d", InpRolloversFile, GetLastError());
      return false;
     }
   int total = 0;
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      string f[];
      if(StringSplit(line, ',', f) != 2)
         continue;
      long t = StringToInteger(f[0]);
      if(t <= 0)
         continue;                                   // header line
      int n = ArraySize(g_vxRollMsc);
      ArrayResize(g_vxRollMsc, n + 1);
      ArrayResize(g_vxRollCum, n + 2);
      g_vxRollMsc[n] = t;
      total += (int)StringToInteger(f[1]);
      g_vxRollCum[n + 1] = total;
     }
   FileClose(h);
   return true;
  }

//--- slippage of one execution, in points, for the spread (points) of the tick it happens on
long VxSlip(const long spreadPoints)
  {
   double part = InpSlipSpreadMult * (double)spreadPoints;
   return (long)InpSlipPoints + VxRoundHalfUp(part);
  }

//--- ledger price of an execution: a buy is booked higher, a sell lower
long VxExecPrice(const long rawPoints, const bool buy, const long spreadPoints)
  {
   long s = VxSlip(spreadPoints);
   return buy ? rawPoints + s : rawPoints - s;
  }

//--- number of rollovers with time <= t  (bisect_right)
int VxCountAtOrBefore(const long t)
  {
   int lo = 0, hi = ArraySize(g_vxRollMsc);
   while(lo < hi)
     {
      int mid = (lo + hi) / 2;
      if(g_vxRollMsc[mid] <= t)
         lo = mid + 1;
      else
         hi = mid;
     }
   return lo;
  }

//--- sum of the weights of the rollovers r with openMsc < r <= closeMsc
int VxSwapWeight(const long openMsc, const long closeMsc)
  {
   return g_vxRollCum[VxCountAtOrBefore(closeMsc)] - g_vxRollCum[VxCountAtOrBefore(openMsc)];
  }

//--- swap money: rate * weight * steps * stepValue, in this order
double VxSwapUsd(const int side, const int weight, const long steps, const double stepValue)
  {
   double rate = (side > 0) ? InpSwapLong : InpSwapShort;
   double a = rate * (double)weight;
   double b = a * (double)steps;
   return b * stepValue;
  }

//--- commission money: commissionPerLot * steps * lotStep, in this order
double VxCommissionUsd(const long steps, const double lotStep)
  {
   double a = InpCommissionPerLot * (double)steps;
   return a * lotStep;
  }
