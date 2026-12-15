using System;
using System.Collections.Generic;
using System.Drawing;
using SimHub.Plugins.SimuLight.Models;
using SimHub.Plugins.SimuLight.Core.Colors;

namespace LumiSync.SimHub
{
    /// <summary>
    /// Runtime Ambient Lighting endpoint. SimHub serializes ILightDevice as
    /// AssociatedBTDevice, so this instance is reconstructed by LumiSync on
    /// each startup while its area profile/Id are retained.
    /// </summary>
    internal sealed class LumiSyncAmbientLightDevice : AssociatedBTDevice
    {
        private readonly Action<string, Color> sendColor;
        internal readonly string LumiSyncDeviceId;

        internal const string DeviceNamePrefix = "LumiSync LSC - ";

        internal LumiSyncAmbientLightDevice(string deviceId, string deviceName, Action<string, Color> sender)
        {
            LumiSyncDeviceId = deviceId ?? throw new ArgumentNullException(nameof(deviceId));
            sendColor = sender ?? throw new ArgumentNullException(nameof(sender));
            Name = DeviceNamePrefix + (string.IsNullOrWhiteSpace(deviceName) ? deviceId : deviceName);
        }

        public override void SetColors(IList<ColorResult> colors)
        {
            if (colors == null || colors.Count == 0) return;

            // A standard LSC bulb is a single RGB output. Blend the areas
            // assigned to this Ambient Lighting device into one representative
            // color; SimHub has already applied its capture/effect processing.
            long r = 0, g = 0, b = 0;
            int count = 0;
            foreach (var item in colors)
            {
                if (item == null) continue;
                r += item.Color.R;
                g += item.Color.G;
                b += item.Color.B;
                count++;
            }
            if (count == 0) return;

            sendColor(LumiSyncDeviceId, Color.FromArgb((int)(r / count), (int)(g / count), (int)(b / count)));
        }

        public override void Stop() { }
        public override void Dispose() { }
    }
}