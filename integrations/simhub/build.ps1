param(
  [string]$SimHubPath = "${env:ProgramFiles(x86)}\\SimHub",
  [string]$Configuration = "Release"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path (Join-Path $SimHubPath "SimHub.Plugins.dll"))) {
  throw "SimHub.Plugins.dll introuvable. Indique le chemin de ton installation SimHub avec -SimHubPath."
}
dotnet build (Join-Path $PSScriptRoot "LumiSync.SimHub.csproj") -c $Configuration -p:SimHubPath="$SimHubPath"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Compilation terminée. DLL : $PSScriptRoot\\bin\\$Configuration\\LumiSync.SimHub.dll"
