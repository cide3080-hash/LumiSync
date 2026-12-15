# LumiSync SimHub Ambient Lighting integration (preview)

This branch adds a runtime LumiSync device to SimHub's existing **Ambient Lighting**
Bluetooth-device collection. SimHub processes its capture areas and Color Effects
first; the adapter receives the final `ColorResult` values through
`ILightDevice.SetColors()` and forwards the blended RGB color to the selected
LumiSync device or group.

## Build on the SimHub PC

SimHub assemblies are not committed. Build on the PC where SimHub is installed:

```powershell
.\build.ps1
```

For a non-default installation:

```powershell
.\build.ps1 -SimHubPath "D:\SimHub"
```

Target: .NET Framework 4.8, x86. The project references the installed
`SimHub.Plugins.dll`, `GameReaderCommon.dll`, and
`SimHub.Plugins.SimuLight.dll`.

## Setup

1. Start LumiSync and start its local SimHub bridge with a bearer token of at
   least 32 characters (`LUMISYNC_SIMHUB_TOKEN`).
2. Build the plugin on the SimHub PC.
3. Install `LumiSync.SimHub.dll` using SimHub's normal third-party plugin
   installation method, then restart SimHub.
4. In the LumiSync LSC plugin settings, set the bridge URL, token, and target:
   either one LumiSync device ID or `group:Group name`.
5. In Ambient Lighting, enable the Bluetooth/other-lights output and enable
   **LumiSync LSC (Ambient Lighting)** in its device list. Configure its capture
   area and Effects like any other Ambient Lighting device.

The adapter is reattached at runtime on startup. Ambient Lighting serializes
`ILightDevice` using its built-in `AssociatedBTDevice` converter, so the
runtime adapter itself is not serialized as a custom .NET type. Its saved
device identity and area profile are retained and the adapter is reconstructed
by LumiSync when SimHub starts.

## Current preview limits

- A regular LSC RGB bulb is a single-color output. If several capture areas are
  assigned to this virtual device, their final colors are averaged before being
  sent to the selected LumiSync device/group.
- All selected devices in a LumiSync group receive the same resulting color.
- This is not yet a per-bulb, per-area mapping UI.
- The plugin does not launch or close LumiSync or its Python bridge.
- Compilation and runtime validation must be performed on the target SimHub PC,
  because the required SimHub assemblies are not distributed in this repository.
