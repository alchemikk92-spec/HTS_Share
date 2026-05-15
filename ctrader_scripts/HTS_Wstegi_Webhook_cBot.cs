using System;
using System.Net.Http;
using System.Text;
using System.Threading.Tasks;
using cAlgo.API;
using cAlgo.API.Indicators;
using cAlgo.API.Internals;

namespace cAlgo.Robots
{
    public enum HtsMaMethod
    {
        SMA,
        EMA,
        RMA
    }

    [Robot(TimeZone = TimeZones.UTC, AccessRights = AccessRights.FullAccess)]
    public class HTS_Wstegi_PRO_Fixed : Robot
    {
        // --- PARAMETRY WSTĘG ---
        [Parameter("Metoda MA", Group = "Wstęgi", DefaultValue = HtsMaMethod.EMA)]
        public HtsMaMethod MaMethod { get; set; }

        [Parameter("Długość Szybka (Blue)", Group = "Wstęgi", DefaultValue = 66)]
        public int LenFast { get; set; }

        [Parameter("Długość Wolna (Red)", Group = "Wstęgi", DefaultValue = 288)]
        public int LenSlow { get; set; }

        [Parameter("Ghost Width (%)", Group = "Ghost Bands", DefaultValue = 20.0)]
        public double GhostPercent { get; set; }

        // --- WEBHOOK ---
        [Parameter("Webhook URL", Group = "Webhook", DefaultValue = "http://127.0.0.1:8765/webhook?token=HTS_ALCHEMIK")]
        public string WebhookUrl { get; set; }

        [Parameter("Pokaż przycisk testowy", Group = "Webhook", DefaultValue = true)]
        public bool ShowTestButton { get; set; }

        [Parameter("Test Label", Group = "Webhook", DefaultValue = "BLUE_MAIN")]
        public string TestLabel { get; set; }

        [Parameter("Użyj Bid do testu", Group = "Webhook", DefaultValue = true)]
        public bool UseBidForTest { get; set; }

        [Parameter("Ręczna cena testowa", Group = "Webhook", DefaultValue = 105000.12)]
        public double ManualTestPrice { get; set; }

        [Parameter("Heartbeat aktywny", Group = "Heartbeat", DefaultValue = true)]
        public bool EnableHeartbeat { get; set; }

        [Parameter("Heartbeat co (min)", Group = "Heartbeat", DefaultValue = 10)]
        public int HeartbeatMinutes { get; set; }

        // --- COOLDOWNS (MINUTY) ---
        [Parameter("CD BLUE (min)", Group = "Cooldowns", DefaultValue = 5)]
        public int CdBlue { get; set; }

        [Parameter("CD RED (min)", Group = "Cooldowns", DefaultValue = 5)]
        public int CdRed { get; set; }

        [Parameter("CD GHOST BLUE (min)", Group = "Cooldowns", DefaultValue = 5)]
        public int CdGhostBlue { get; set; }

        [Parameter("CD GHOST RED (min)", Group = "Cooldowns", DefaultValue = 5)]
        public int CdGhostRed { get; set; }

        [Parameter("CD CROSS (min)", Group = "Cooldowns", DefaultValue = 5)]
        public int CdCross { get; set; }

        // --- OPCJONALNIE: TYLKO INFORMACYJNIE ---
        [Parameter("Debug log wartości", Group = "Debug", DefaultValue = false)]
        public bool DebugValues { get; set; }

        // Wskaźniki
        private MovingAverage blueHigh;
        private MovingAverage blueLow;
        private MovingAverage redHigh;
        private MovingAverage redLow;

        // Liczniki czasu
        private DateTime lastBlue = DateTime.MinValue;
        private DateTime lastRed = DateTime.MinValue;
        private DateTime lastGBlue = DateTime.MinValue;
        private DateTime lastGRed = DateTime.MinValue;
        private DateTime lastCross = DateTime.MinValue;
        private DateTime lastHeartbeat = DateTime.MinValue;

        // Stan z poprzedniego ticka: czy niebieska i czerwona wstęga się nakładały
        private bool _prevBandsOverlapping = false;

        private static readonly HttpClient client = CreateHttpClient();

        private Button _testButton;

        protected override void OnStart()
        {
            var maType = MapMaType(MaMethod);

            blueHigh = Indicators.MovingAverage(Bars.HighPrices, LenFast, maType);
            blueLow  = Indicators.MovingAverage(Bars.LowPrices, LenFast, maType);
            redHigh  = Indicators.MovingAverage(Bars.HighPrices, LenSlow, maType);
            redLow   = Indicators.MovingAverage(Bars.LowPrices, LenSlow, maType);

            Print("HTS PRO wystartował na {0}", SymbolName);
            Print("Metoda MA: {0}", MaMethod);
            Print("Webhook URL: {0}", WebhookUrl);
            Print("ShowTestButton: {0}", ShowTestButton);
            Print("Interwał webhooka: {0}", GetWebhookInterval());
            Print("Heartbeat: {0} co {1} min", EnableHeartbeat ? "ON" : "OFF", HeartbeatMinutes);

            // Inicjalizacja stanu cross na starcie
            if (Bars.Count > 1)
            {
                double bH = blueHigh.Result.LastValue;
                double bL = blueLow.Result.LastValue;
                double rH = redHigh.Result.LastValue;
                double rL = redLow.Result.LastValue;

                _prevBandsOverlapping = !(bH < rL || rH < bL);
            }

            if (ShowTestButton)
                CreateTestButton();
        }

        protected override void OnTick()
        {
            double bH = blueHigh.Result.LastValue;
            double bL = blueLow.Result.LastValue;
            double rH = redHigh.Result.LastValue;
            double rL = redLow.Result.LastValue;

            double bRange = bH - bL;
            double gbH = bH + (bRange * (GhostPercent / 100.0));
            double gbL = bL - (bRange * (GhostPercent / 100.0));

            double rRange = rH - rL;
            double grH = rH + (rRange * (GhostPercent / 100.0));
            double grL = rL - (rRange * (GhostPercent / 100.0));

            double barHigh = Bars.HighPrices.Last(0);
            double barLow  = Bars.LowPrices.Last(0);

            bool isBlueTouch  = barHigh >= bL  && barLow <= bH;
            bool isRedTouch   = barHigh >= rL  && barLow <= rH;
            bool isGBlueTouch = barHigh >= gbL && barLow <= gbH;
            bool isGRedTouch  = barHigh >= grL && barLow <= grH;

            CheckAndSend(isBlueTouch,  ref lastBlue,  CdBlue,      "BLUE_MAIN");
            CheckAndSend(isRedTouch,   ref lastRed,   CdRed,       "RED_MAIN");
            CheckAndSend(isGBlueTouch, ref lastGBlue, CdGhostBlue, "BLUE_GHOST");
            CheckAndSend(isGRedTouch,  ref lastGRed,  CdGhostRed,  "RED_GHOST");

            // CROSS = poprzednio wstęgi się nakładały, teraz już nie
            bool bandsOverlapping = !(bH < rL || rH < bL);
            if (_prevBandsOverlapping && !bandsOverlapping)
                CheckAndSendCross(ref lastCross, CdCross);

            _prevBandsOverlapping = bandsOverlapping;

            TrySendHeartbeat();

            if (DebugValues)
            {
                Print("bL={0:F5} bH={1:F5} rL={2:F5} rH={3:F5} gbL={4:F5} gbH={5:F5} grL={6:F5} grH={7:F5}",
                    bL, bH, rL, rH, gbL, gbH, grL, grH);
            }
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

        private void CreateTestButton()
        {
            _testButton = new Button
            {
                Text = "WYSLIJ TEST WEBHOOK",
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
                Width = 220,
                Height = 42,
                Opacity = 0.95,
                Margin = 10
            };

            _testButton.Click += TestButton_Click;
            Chart.AddControl(_testButton);

            Print("Przycisk testowy został dodany do wykresu.");
        }

        private async void TestButton_Click(ButtonClickEventArgs args)
        {
            await SendTestWebhook();
        }

        private static HttpClient CreateHttpClient()
        {
            var httpClient = new HttpClient();
            httpClient.Timeout = TimeSpan.FromSeconds(5);
            return httpClient;
        }

        private void CheckAndSend(bool isTouched, ref DateTime lastTime, int cdMinutes, string label)
        {
            if (isTouched && (Server.TimeInUtc - lastTime).TotalMinutes >= cdMinutes)
            {
                lastTime = Server.TimeInUtc;

                string msg = string.Format(
                    "HTS_{0}_TOUCH|{1}|TF:{2}|Price:{3:0.#####}",
                    label,
                    SymbolName,
                    GetWebhookInterval(),
                    Symbol.Bid
                );

                SendWebhook(msg);
                Print("Alert: {0}", msg);
            }
        }

        private void CheckAndSendCross(ref DateTime lastTime, int cdMinutes)
        {
            if ((Server.TimeInUtc - lastTime).TotalMinutes >= cdMinutes)
            {
                lastTime = Server.TimeInUtc;

                string msg = string.Format(
                    "HTS_CROSS|{0}|TF:{1}|Price:{2:0.#####}",
                    SymbolName,
                    GetWebhookInterval(),
                    Symbol.Bid
                );

                SendWebhook(msg);
                Print("Cross alert: {0}", msg);
            }
        }

        private async System.Threading.Tasks.Task SendTestWebhook()
        {
            string label = NormalizeTestLabel(TestLabel);
            double price = UseBidForTest ? Symbol.Bid : ManualTestPrice;

            string msg;
            if (label == "CROSS")
            {
                msg = string.Format(
                    "HTS_CROSS|{0}|TF:{1}|Price:{2:0.#####}",
                    SymbolName,
                    GetWebhookInterval(),
                    price
                );
            }
            else
            {
                msg = string.Format(
                    "HTS_{0}_TOUCH|{1}|TF:{2}|Price:{3:0.#####}",
                    label,
                    SymbolName,
                    GetWebhookInterval(),
                    price
                );
            }

            Print("TEST webhook -> {0}", msg);

            bool ok = await SendWebhookInternal(msg, true);

            if (ok)
            {
                Notifications.ShowPopup(
                    "Webhook test",
                    "Testowy webhook wysłany poprawnie",
                    PopupNotificationState.Success
                );
            }
            else
            {
                Notifications.ShowPopup(
                    "Webhook test",
                    "Błąd podczas wysyłania testowego webhooka. Sprawdź log cBota.",
                    PopupNotificationState.Error
                );
            }
        }

        private void TrySendHeartbeat()
        {
            int heartbeatMinutes = Math.Max(1, HeartbeatMinutes);
            if (!EnableHeartbeat)
                return;

            if ((Server.TimeInUtc - lastHeartbeat).TotalMinutes < heartbeatMinutes)
                return;

            lastHeartbeat = Server.TimeInUtc;

            string msg = string.Format(
                "HTS_HEARTBEAT|{0}|TF:{1}|Price:{2:0.#####}",
                SymbolName,
                GetWebhookInterval(),
                Symbol.Bid
            );

            SendWebhook(msg);

            if (DebugValues)
                Print("Heartbeat: {0}", msg);
        }

        private string NormalizeTestLabel(string label)
        {
            if (string.IsNullOrWhiteSpace(label))
                return "BLUE_MAIN";

            string normalized = label.Trim().ToUpperInvariant();

            switch (normalized)
            {
                case "BLUE_MAIN":
                case "RED_MAIN":
                case "BLUE_GHOST":
                case "RED_GHOST":
                case "CROSS":
                    return normalized;
                default:
                    return "BLUE_MAIN";
            }
        }

        private string GetWebhookInterval()
        {
            if (TimeFrame == TimeFrame.Minute) return "1m";
            if (TimeFrame == TimeFrame.Minute2) return "2m";
            if (TimeFrame == TimeFrame.Minute3) return "3m";
            if (TimeFrame == TimeFrame.Minute4) return "4m";
            if (TimeFrame == TimeFrame.Minute5) return "5m";
            if (TimeFrame == TimeFrame.Minute10) return "10m";
            if (TimeFrame == TimeFrame.Minute15) return "15m";
            if (TimeFrame == TimeFrame.Minute20) return "20m";
            if (TimeFrame == TimeFrame.Minute30) return "30m";
            if (TimeFrame == TimeFrame.Minute45) return "45m";
            if (TimeFrame == TimeFrame.Hour) return "1h";
            if (TimeFrame == TimeFrame.Hour2) return "2h";
            if (TimeFrame == TimeFrame.Hour3) return "3h";
            if (TimeFrame == TimeFrame.Hour4) return "4h";
            if (TimeFrame == TimeFrame.Hour6) return "6h";
            if (TimeFrame == TimeFrame.Hour8) return "8h";
            if (TimeFrame == TimeFrame.Hour12) return "12h";
            if (TimeFrame == TimeFrame.Daily) return "1d";
            if (TimeFrame == TimeFrame.Weekly) return "1w";
            if (TimeFrame == TimeFrame.Monthly) return "1mo";

            return TimeFrame.ToString();
        }

        private void SendWebhook(string message)
        {
            _ = SendWebhookInternal(message, false);
        }

        private async Task<bool> SendWebhookInternal(string message, bool printResponse)
        {
            string json = "{\"text\":\"" + EscapeJson(message) + "\"}";

            for (int attempt = 1; attempt <= 2; attempt++)
            {
                try
                {
                    using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
                    {
                        HttpResponseMessage response = await client.PostAsync(WebhookUrl, content);
                        string responseText = await response.Content.ReadAsStringAsync();

                        if (printResponse)
                        {
                            Print("Webhook status: {0}", (int)response.StatusCode);
                            Print("Webhook body: {0}", responseText);
                        }

                        if (response.IsSuccessStatusCode)
                            return true;

                        Print("Webhook HTTP {0} (proba {1}/2) | body={2}", (int)response.StatusCode, attempt, responseText);
                    }

                    if (attempt < 2)
                        await Task.Delay(400);
                }
                catch (Exception ex)
                {
                    Print("Błąd Webhook (proba {0}/2): {1}", attempt, ex.Message);
                    if (attempt < 2)
                        await Task.Delay(400);
                }
            }

            return false;
        }

        private string EscapeJson(string value)
        {
            if (string.IsNullOrEmpty(value))
                return string.Empty;

            return value
                .Replace("\\", "\\\\")
                .Replace("\"", "\\\"")
                .Replace("\r", "\\r")
                .Replace("\n", "\\n")
                .Replace("\t", "\\t");
        }

        protected override void OnStop()
        {
            Print("HTS PRO zatrzymany na {0}", SymbolName);
        }
    }
}
