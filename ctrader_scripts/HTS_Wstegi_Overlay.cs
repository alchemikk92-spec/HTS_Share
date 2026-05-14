using cAlgo.API;
using cAlgo.API.Indicators;
using cAlgo.API.Internals;

namespace cAlgo.Indicators
{
    public enum HtsMaMethod
    {
        SMA,
        EMA,
        RMA
    }

    [Indicator(IsOverlay = true, TimeZone = TimeZones.UTC, AccessRights = AccessRights.None)]
    public class HTS_Wstegi_Overlay : Indicator
    {
        [Parameter("Metoda MA", Group = "Wstęgi", DefaultValue = HtsMaMethod.EMA)]
        public HtsMaMethod MaMethod { get; set; }

        [Parameter("Długość Szybka (Blue)", Group = "Wstęgi", DefaultValue = 66)]
        public int LenFast { get; set; }

        [Parameter("Długość Wolna (Red)", Group = "Wstęgi", DefaultValue = 288)]
        public int LenSlow { get; set; }

        [Parameter("Ghost Width (%)", Group = "Ghost Bands", DefaultValue = 20.0)]
        public double GhostPercent { get; set; }

        [Parameter("Pokaż Ghost Blue", Group = "Widok", DefaultValue = true)]
        public bool ShowGhostBlue { get; set; }

        [Parameter("Pokaż Ghost Red", Group = "Widok", DefaultValue = true)]
        public bool ShowGhostRed { get; set; }

        [Output("Blue High", LineColor = "DodgerBlue", Thickness = 2)]
        public IndicatorDataSeries BlueHighLine { get; set; }

        [Output("Blue Low", LineColor = "DodgerBlue", Thickness = 2)]
        public IndicatorDataSeries BlueLowLine { get; set; }

        [Output("Red High", LineColor = "Crimson", Thickness = 2)]
        public IndicatorDataSeries RedHighLine { get; set; }

        [Output("Red Low", LineColor = "Crimson", Thickness = 2)]
        public IndicatorDataSeries RedLowLine { get; set; }

        [Output("Ghost Blue High", LineColor = "DeepSkyBlue", Thickness = 1, PlotType = PlotType.DiscontinuousLine)]
        public IndicatorDataSeries GhostBlueHighLine { get; set; }

        [Output("Ghost Blue Low", LineColor = "DeepSkyBlue", Thickness = 1, PlotType = PlotType.DiscontinuousLine)]
        public IndicatorDataSeries GhostBlueLowLine { get; set; }

        [Output("Ghost Red High", LineColor = "OrangeRed", Thickness = 1, PlotType = PlotType.DiscontinuousLine)]
        public IndicatorDataSeries GhostRedHighLine { get; set; }

        [Output("Ghost Red Low", LineColor = "OrangeRed", Thickness = 1, PlotType = PlotType.DiscontinuousLine)]
        public IndicatorDataSeries GhostRedLowLine { get; set; }

        private MovingAverage blueHigh;
        private MovingAverage blueLow;
        private MovingAverage redHigh;
        private MovingAverage redLow;

        protected override void Initialize()
        {
            var maType = MapMaType(MaMethod);

            blueHigh = Indicators.MovingAverage(Bars.HighPrices, LenFast, maType);
            blueLow  = Indicators.MovingAverage(Bars.LowPrices, LenFast, maType);
            redHigh  = Indicators.MovingAverage(Bars.HighPrices, LenSlow, maType);
            redLow   = Indicators.MovingAverage(Bars.LowPrices, LenSlow, maType);
        }

        public override void Calculate(int index)
        {
            double bH = blueHigh.Result[index];
            double bL = blueLow.Result[index];
            double rH = redHigh.Result[index];
            double rL = redLow.Result[index];

            BlueHighLine[index] = bH;
            BlueLowLine[index]  = bL;
            RedHighLine[index]  = rH;
            RedLowLine[index]   = rL;

            double bRange = bH - bL;
            double gbH = bH + (bRange * (GhostPercent / 100.0));
            double gbL = bL - (bRange * (GhostPercent / 100.0));

            double rRange = rH - rL;
            double grH = rH + (rRange * (GhostPercent / 100.0));
            double grL = rL - (rRange * (GhostPercent / 100.0));

            GhostBlueHighLine[index] = ShowGhostBlue ? gbH : double.NaN;
            GhostBlueLowLine[index]  = ShowGhostBlue ? gbL : double.NaN;

            GhostRedHighLine[index] = ShowGhostRed ? grH : double.NaN;
            GhostRedLowLine[index]  = ShowGhostRed ? grL : double.NaN;
        }

        private MovingAverageType MapMaType(HtsMaMethod method)
        {
            switch (method)
            {
                case HtsMaMethod.SMA:
                    return MovingAverageType.Simple;

                case HtsMaMethod.EMA:
                    return MovingAverageType.Exponential;

                case HtsMaMethod.RMA:
                    return MovingAverageType.WilderSmoothing;

                default:
                    return MovingAverageType.Exponential;
            }
        }
    }
}