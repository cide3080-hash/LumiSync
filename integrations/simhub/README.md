# LumiSync SimHub plugin (preview)

This is the first C# plugin shell for the LumiSync bridge.

## Build on the SimHub PC

SimHub's own assemblies are required and are intentionally not committed.
Open PowerShell in this directory:

```powershell
.\\build.ps1
```

If SimHub is installed elsewhere:

```powershell
.\\build.ps1 -SimHubPath "D:\\SimHub"
```

Target: .NET Framework 4.8, x86. The project references the actual installed
`SimHub.Plugins.dll` and `GameReaderCommon.dll`, not copied SDK assemblies.

## First preview features

- Settings panel inside SimHub.
- Local bridge URL and bearer-token fields.
- Device ID or saved LumiSync group target (`group:Group name`).
- RGB presets and power actions exposed to SimHub input/event mappings.
- Game-running telemetry property, usable in SimHub event rules.
- Network calls run on background tasks, never inside the per-frame callback.

Start the LumiSync bridge separately before using the plugin. The plugin does
not start or stop the LumiSync desktop app or Python process.

This is an early integration preview. It does not yet enumerate devices into a
native SimHub device picker or automatically assign race events to colors.
