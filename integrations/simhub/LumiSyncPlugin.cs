using System.Collections.Generic;
using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Controls;
using GameReaderCommon;
using SimHub.Plugins;
using SimHub.Plugins.SimuLight;
using SimHub.Plugins.SimuLight.Models;

namespace LumiSync.SimHub
{
    [PluginName("LumiSync LSC")]
    [PluginDescription("Connects LumiSync LSC/Tuya lights to SimHub racing events.")]
    [PluginAuthor("LumiSync")]
    public sealed class LumiSyncPlugin : IPlugin, IDataPlugin, IWPFSettingsV2
    {
        private readonly object gate = new object();
        private readonly JavaScriptSerializer json = new JavaScriptSerializer();
        private PluginManager manager;
        private Settings settings;
        private DateTime lastTelemetry = DateTime.MinValue;
        private int busy;
        private string status = "Bridge not tested";
        private bool previousGameRunning;
        private DateTime lastAmbientAttach = DateTime.MinValue;
        private DateTime lastInventoryRefresh = DateTime.MinValue;

        public PluginManager PluginManager { get; set; }
        public string LeftMenuTitle { get { return "LumiSync LSC"; } }
        public System.Windows.Media.ImageSource PictureIcon { get { return null; } }

        public void Init(PluginManager pluginManager)
        {
            manager = pluginManager;
            settings = LoadSettings();
            pluginManager.AddProperty("LumiSync.Status", GetType(), status);
            pluginManager.AddProperty("LumiSync.GameRunning", GetType(), false);
            pluginManager.AddProperty("LumiSync.Target", GetType(), settings.Target);
            pluginManager.AddAction("LumiSync.SetGreen", GetType(), (a, b) => QueueColor(settings.Green));
            pluginManager.AddAction("LumiSync.SetRed", GetType(), (a, b) => QueueColor(settings.Red));
            pluginManager.AddAction("LumiSync.SetBlue", GetType(), (a, b) => QueueColor(settings.Blue));
            pluginManager.AddAction("LumiSync.LightsOff", GetType(), (a, b) => QueuePower(false));
            pluginManager.AddAction("LumiSync.LightsOn", GetType(), (a, b) => QueuePower(true));
            pluginManager.AddAction("LumiSync.TestConnection", GetType(), (a, b) => Task.Run(TestConnection));
        }

        public void DataUpdate(PluginManager pluginManager, ref GameData data)
        {
            if ((DateTime.UtcNow - lastTelemetry).TotalMilliseconds < 250) return;
            lastTelemetry = DateTime.UtcNow;
            bool running = data.GameRunning;
            EnsureAmbientLightingDevice(pluginManager);
            pluginManager.SetPropertyValue("LumiSync.GameRunning", GetType(), running);
            if (running != previousGameRunning)
            {
                previousGameRunning = running;
                // The game-state transition is exposed for SimHub event mappings.
                pluginManager.SetPropertyValue("LumiSync.Status", GetType(), running ? "Game running" : "Game stopped");
            }
        }

        private void EnsureAmbientLightingDevice(PluginManager pluginManager)
        {
            // Refresh inventory periodically so bulbs added in LumiSync appear
            // in SimHub without restarting either application.
            if ((DateTime.UtcNow - lastInventoryRefresh).TotalSeconds < 5) return;
            lastInventoryRefresh = DateTime.UtcNow;

            try
            {
                var ambient = pluginManager.GetPlugin<SimuLightPlugin>();
                var bluetooth = ambient == null ? null : ambient.Settings?.BluetoothSettings;
                if (bluetooth == null) return;

                var inventory = json.Deserialize<Inventory>(Request("GET", "/api/v1/inventory", null));
                var discovered = inventory == null ? new Device[0] : (inventory.devices ?? new Device[0]);
                var devices = bluetooth.Devices;

                // Remove the previous single virtual endpoint and any bulbs no
                // longer present in LumiSync. Keep SimHub profiles for matching
                // devices by preserving their Id and area settings on replacement.
                var discoveredNames = new HashSet<string>(discovered
                    .Where(x => x != null && !string.IsNullOrWhiteSpace(x.id))
                    .Select(x => LumiSyncAmbientLightDevice.DeviceNamePrefix +
                        (string.IsNullOrWhiteSpace(x.name) ? x.id : x.name)), StringComparer.Ordinal);

                foreach (var obsolete in devices.Where(d =>
                    string.Equals(d.Name, "LumiSync LSC (Ambient Lighting)", StringComparison.Ordinal) ||
                    ((d.Name ?? "").StartsWith(LumiSyncAmbientLightDevice.DeviceNamePrefix, StringComparison.Ordinal) &&
                     !discoveredNames.Contains(d.Name))).ToArray())
                {
                    devices.Remove(obsolete);
                    obsolete.Dispose();
                }

                foreach (var item in discovered)
                {
                    if (item == null || string.IsNullOrWhiteSpace(item.id)) continue;
                    var replacement = new LumiSyncAmbientLightDevice(item.id, item.name, ApplyAmbientColor);
                    var saved = devices.FirstOrDefault(d =>
                        string.Equals(d.Name, replacement.Name, StringComparison.Ordinal));
                    if (saved is LumiSyncAmbientLightDevice)
                    {
                        if (((LumiSyncAmbientLightDevice)saved).LumiSyncDeviceId == item.id) continue;
                    }
                    if (saved != null)
                    {
                        var idProperty = typeof(LightDeviceBase).GetProperty("Id");
                        var setter = idProperty?.GetSetMethod(true);
                        var existingIdProperty = saved.GetType().GetProperty("Id");
                        var existingId = existingIdProperty == null ? null : existingIdProperty.GetValue(saved, null);
                        if (setter != null && existingId != null) setter.Invoke(replacement, new[] { existingId });
                        replacement.AreaProfile = saved.AreaProfile;
                        replacement.IsEnabled = saved.IsEnabled;
                        replacement.RelativeBrightness = saved.RelativeBrightness;
                        replacement.UseWhite = saved.UseWhite;
                        devices.Remove(saved);
                        saved.Dispose();
                    }
                    devices.Add(replacement);
                }

                status = "Ambient Lighting devices attached: " + discovered.Length;
                pluginManager.SetPropertyValue("LumiSync.Status", GetType(), status);
            }
            catch (Exception ex)
            {
                status = "Ambient Lighting integration error: " + ex.Message;
                try { pluginManager.SetPropertyValue("LumiSync.Status", GetType(), status); } catch { }
            }
        }

        private void ApplyAmbientColor(string deviceId, System.Drawing.Color color)
        {
            string hex = "#" + color.R.ToString("X2") + color.G.ToString("X2") + color.B.ToString("X2");
            var rgb = ParseRgb(hex);
            Task.Run(() =>
            {
                try
                {
                    string escaped = Uri.EscapeDataString(deviceId);
                    Request("POST", "/api/v1/devices/" + escaped + "/color",
                        json.Serialize(new { r = rgb[0], g = rgb[1], b = rgb[2] }));
                }
                catch (Exception ex)
                {
                    status = "Device color command failed: " + ex.Message;
                    try { manager.SetPropertyValue("LumiSync.Status", GetType(), status); } catch { }
                }
            });
        }

        public Control GetWPFSettingsControl(PluginManager pluginManager)
        {
            return new SettingsView(this);
        }

        public void End(PluginManager pluginManager)
        {
            SaveSettings();
        }

        internal Settings CurrentSettings { get { lock (gate) return settings.Clone(); } }

        internal void SaveFromUi(string url, string token, string target, string green, string red, string blue)
        {
            lock (gate)
            {
                settings.BaseUrl = (url ?? "").Trim().TrimEnd('/');
                settings.Token = (token ?? "").Trim();
                settings.Target = (target ?? "").Trim();
                settings.Green = ParseColor(green, "#00FF40");
                settings.Red = ParseColor(red, "#FF0000");
                settings.Blue = ParseColor(blue, "#0080FF");
                SaveSettings();
            }
            status = "Settings saved";
            manager.SetPropertyValue("LumiSync.Target", GetType(), settings.Target);
            manager.SetPropertyValue("LumiSync.Status", GetType(), status);
        }

        internal string CheckBridge()
        {
            try
            {
                var response = Request("GET", "/api/v1/health", null);
                var health = json.Deserialize<System.Collections.Generic.Dictionary<string, object>>(response);
                status = health != null && health.ContainsKey("ok") && Convert.ToBoolean(health["ok"]) ? "Connected to LumiSync" : "Unexpected bridge response";
            }
            catch (Exception ex) { status = "Bridge error: " + ex.Message; }
            manager.SetPropertyValue("LumiSync.Status", GetType(), status);
            return status;
        }

        private void TestConnection() { CheckBridge(); }

        private void QueueColor(string hex)
        {
            var c = ParseRgb(hex);
            Task.Run(() => ApplyToTarget("color", new { r = c[0], g = c[1], b = c[2] }));
        }

        private void QueuePower(bool on)
        {
            Task.Run(() => ApplyToTarget("power", new { on = on }));
        }

        private void ApplyToTarget(string action, object payload)
        {
            if (Interlocked.Exchange(ref busy, 1) != 0) return;
            try
            {
                var inventory = json.Deserialize<Inventory>(Request("GET", "/api/v1/inventory", null));
                string target = CurrentSettings.Target;
                string[] ids;
                if (target.StartsWith("group:", StringComparison.OrdinalIgnoreCase))
                {
                    string groupName = target.Substring(6);
                    var group = Array.Find(inventory.groups ?? new Group[0],
                        g => string.Equals(g.name, groupName, StringComparison.OrdinalIgnoreCase));
                    ids = group == null ? new string[0] : group.devices;
                }
                else ids = new[] { target };
                if (ids.Length == 0) throw new InvalidOperationException("No target device/group selected.");
                foreach (string id in ids)
                {
                    string escaped = Uri.EscapeDataString(id);
                    Request("POST", "/api/v1/devices/" + escaped + "/" + action, json.Serialize(payload));
                }
                status = "Command sent";
            }
            catch (Exception ex) { status = "Command failed: " + ex.Message; }
            finally
            {
                Interlocked.Exchange(ref busy, 0);
                try { manager.SetPropertyValue("LumiSync.Status", GetType(), status); } catch { }
            }
        }

        private string Request(string method, string path, string body)
        {
            var s = CurrentSettings;
            var request = (HttpWebRequest)WebRequest.Create(s.BaseUrl + path);
            request.Method = method;
            request.Timeout = 1800;
            request.ReadWriteTimeout = 1800;
            // LumiSync may be launched after SimHub. Re-read its shared token
            // for every request so the plugin can connect without restarting.
            string accessToken = s.Token;
            if (string.IsNullOrWhiteSpace(accessToken))
            {
                string tokenPath = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "LumiSync", "simhub-token.txt");
                try
                {
                    if (File.Exists(tokenPath)) accessToken = File.ReadAllText(tokenPath).Trim();
                }
                catch { }
            }
            if (string.IsNullOrWhiteSpace(accessToken))
                throw new InvalidOperationException("Access token not found. Start LumiSync first.");
            request.Headers[HttpRequestHeader.Authorization] = "Bearer " + accessToken;
            if (body != null)
            {
                byte[] bytes = Encoding.UTF8.GetBytes(body);
                request.ContentType = "application/json";
                request.ContentLength = bytes.Length;
                using (var stream = request.GetRequestStream()) stream.Write(bytes, 0, bytes.Length);
            }
            using (var response = (HttpWebResponse)request.GetResponse())
            using (var reader = new StreamReader(response.GetResponseStream()))
                return reader.ReadToEnd();
        }

        private Settings LoadSettings()
        {
            try
            {
                string path = SettingsPath;
                var loaded = File.Exists(path)
                    ? (json.Deserialize<Settings>(File.ReadAllText(path)) ?? new Settings())
                    : new Settings();
                if (string.IsNullOrWhiteSpace(loaded.Token))
                {
                    string tokenPath = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                        "LumiSync", "simhub-token.txt");
                    if (File.Exists(tokenPath)) loaded.Token = File.ReadAllText(tokenPath).Trim();
                }
                return loaded;
            }
            catch { return new Settings(); }
        }

        private void SaveSettings()
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(SettingsPath));
                File.WriteAllText(SettingsPath, json.Serialize(settings), Encoding.UTF8);
            }
            catch (Exception ex) { status = "Could not save settings: " + ex.Message; }
        }

        private static string SettingsPath
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "LumiSync", "simhub-plugin.json"); }
        }

        private static string ParseColor(string value, string fallback)
        {
            return !string.IsNullOrWhiteSpace(value) && value.Length == 7 && value[0] == '#' ? value.ToUpperInvariant() : fallback;
        }

        private static int[] ParseRgb(string value)
        {
            string c = ParseColor(value, "#FFFFFF");
            return new[] { Convert.ToInt32(c.Substring(1, 2), 16), Convert.ToInt32(c.Substring(3, 2), 16), Convert.ToInt32(c.Substring(5, 2), 16) };
        }

        public sealed class Settings
        {
            public string BaseUrl = "http://127.0.0.1:17891";
            public string Token = "";
            public string Target = "";
            public string Green = "#00FF40";
            public string Red = "#FF0000";
            public string Blue = "#0080FF";
            public Settings Clone() { return (Settings)MemberwiseClone(); }
        }

        public sealed class Inventory { public Device[] devices; public Group[] groups; }
        public sealed class Device { public string id; public string name; }
        public sealed class Group { public string name; public string[] devices; }
    }

    internal sealed class SettingsView : UserControl
    {
        private readonly LumiSyncPlugin plugin;
        private readonly TextBox url = new TextBox();
        private readonly PasswordBox token = new PasswordBox();
        private readonly TextBox target = new TextBox();
        private readonly TextBox green = new TextBox();
        private readonly TextBox red = new TextBox();
        private readonly TextBox blue = new TextBox();
        private readonly TextBlock result = new TextBlock();

        public SettingsView(LumiSyncPlugin owner)
        {
            plugin = owner;
            var s = owner.CurrentSettings;
            url.Text = s.BaseUrl; token.Password = s.Token; target.Text = s.Target;
            green.Text = s.Green; red.Text = s.Red; blue.Text = s.Blue;
            var panel = new StackPanel { Margin = new System.Windows.Thickness(12) };
            panel.Children.Add(new TextBlock { Text = "LumiSync bridge", FontSize = 18, FontWeight = System.Windows.FontWeights.SemiBold });
            AddField(panel, "Adresse locale", url);
            AddField(panel, "Jeton d'accès", token);
            AddField(panel, "Appareil ID ou groupe (groupe : group:Nom)", target);
            AddField(panel, "Couleur verte", green);
            AddField(panel, "Couleur rouge", red);
            AddField(panel, "Couleur bleue", blue);
            var buttons = new StackPanel { Orientation = Orientation.Horizontal, Margin = new System.Windows.Thickness(0, 10, 0, 6) };
            var save = new Button { Content = "Enregistrer", Padding = new System.Windows.Thickness(12, 6, 12, 6), Margin = new System.Windows.Thickness(0, 0, 8, 0) };
            save.Click += (a, b) => { plugin.SaveFromUi(url.Text, token.Password, target.Text, green.Text, red.Text, blue.Text); result.Text = "Paramètres enregistrés."; };
            var test = new Button { Content = "Tester la connexion", Padding = new System.Windows.Thickness(12, 6, 12, 6) };
            test.Click += (a, b) => { result.Text = "Test en cours…"; Task.Run(() => { var text = plugin.CheckBridge(); Dispatcher.BeginInvoke(new Action(() => result.Text = text)); }); };
            buttons.Children.Add(save); buttons.Children.Add(test);
            panel.Children.Add(buttons); panel.Children.Add(result);
            panel.Children.Add(new TextBlock { Text = "Actions SimHub disponibles : LumiSync.SetGreen, SetRed, SetBlue, LightsOn et LightsOff. Elles peuvent être associées aux événements ou boutons SimHub.", TextWrapping = System.Windows.TextWrapping.Wrap, Margin = new System.Windows.Thickness(0, 12, 0, 0) });
            Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        }

        private static void AddField(Panel panel, string label, Control input)
        {
            panel.Children.Add(new TextBlock { Text = label, Margin = new System.Windows.Thickness(0, 8, 0, 3) });
            input.Margin = new System.Windows.Thickness(0, 0, 0, 4);
            panel.Children.Add(input);
        }
    }
}
