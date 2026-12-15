# SimHub + LumiSync (LSC/Tuya)

This integration is being developed on the `simhub-lsc-integration` branch.
It reuses LumiSync's existing device inventory, Tuya/LSC account sessions,
local-key vault, transport adapters and saved sync groups. It does not copy
credentials or local keys into SimHub.

## Architecture

- **LumiSync bridge**: a small local HTTP process that owns the Python/Tuya
  transport and reads the existing LumiSync settings and credential vault.
- **SimHub plugin**: a .NET Framework 4.8 plugin that reads normalized
  SimHub telemetry and sends only the resulting lighting commands to the
  bridge. It is intentionally kept separate from the Python process.
- **Existing LumiSync app**: remains independent; the bridge does not replace
  or modify its GUI.

The bridge currently exposes a loopback-only, bearer-token-protected API.
The first milestone is inventory and manual RGB/brightness/power commands.
Game-event rules and the SimHub WPF configuration UI are subsequent milestones.

## Start the bridge (developer preview)

Use the same Python environment as LumiSync:

```powershell
$env:LUMISYNC_SIMHUB_TOKEN = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
python -m lumisync.simhub_bridge
```

It listens on `127.0.0.1:17891` only. Keep the token private. The bridge
refuses to start without a token of at least 32 characters and refuses
non-loopback bind addresses.

## API

All requests require `Authorization: Bearer <token>`.

- `GET /api/v1/health`
- `GET /api/v1/inventory` — device names/IDs and saved groups (never local keys,
  account credentials or other secret fields).
- `POST /api/v1/devices/{device-id}/power` — `{"on":true}`
- `POST /api/v1/devices/{device-id}/brightness` — `{"percent":65}`
- `POST /api/v1/devices/{device-id}/color` — `{"r":255,"g":40,"b":0}`

The device ID in the URL is the LumiSync stable identity (MAC when available,
otherwise the device ID/address fallback). Commands use LumiSync's registered
transport adapter, including its Tuya/LSC local-key handling.

## Safety and current limitations

- The bridge binds to loopback only; it is not a LAN service.
- Requests are authenticated and JSON request bodies are size-limited.
- Credentials and local keys are never returned by the inventory endpoint.
- No telemetry-driven automation or SimHub plugin binary is included yet.
  Do not install this developer preview as a finished SimHub plugin.
- Devices must already be configured and controllable in LumiSync.
