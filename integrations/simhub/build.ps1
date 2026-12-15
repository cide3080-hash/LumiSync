param(
  [string]$SimHubPath = "${env:ProgramFiles(x86)}\\SimHub",
  [string]$Configuration = "Release"
)
$ErrorActionPreference = "Stop"
foreach ($assembly in @("SimHub.Plugins.dll", "GameReaderCommon.dll", "SimHub.Plugins.SimuLight.dll")) {
  if (-not (Test-Path (Join-Path $SimHubPath $assembly))) {
    throw "$assembly introuvable dans $SimHubPath. Indique le chemin de ton installation SimHub avec -SimHubPath."
  }
}
dotnet build (Join-Path $PSScriptRoot "LumiSync.SimHub.csproj") -c $Configuration -p:SimHubPath="$SimHubPath"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Compilation terminée. DLL : $PSScriptRoot\\bin\\$Configuration\\LumiSync.SimHub.dll"
