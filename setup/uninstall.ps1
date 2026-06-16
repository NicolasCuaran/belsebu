<#
.SYNOPSIS
  Unregistra Belsebu scheduled tasks y opcionalmente reactiva Rafael.

.NOTES
  Requiere PowerShell elevado.
#>

[CmdletBinding()]
param(
  [switch]$RestoreRafael,
  [switch]$DeleteVenv,
  [switch]$DeleteLogs
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

Write-Host "── Belsebu uninstaller ────────────────────────" -ForegroundColor Cyan

foreach ($t in @('BelsebuCoord','BelsebuAHK','BelsebuHUD')) {
  try {
    Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $t -Confirm:$false -ErrorAction Stop
    Write-Host "Removed task: $t" -ForegroundColor Green
  } catch {
    Write-Host "Skipping $t (no existe)"
  }
}

if ($RestoreRafael) {
  foreach ($t in @('RafaelCoord','RafaelAHK','RafaelHUD')) {
    try {
      Enable-ScheduledTask -TaskName $t -ErrorAction Stop | Out-Null
      Write-Host "Re-enabled Rafael: $t" -ForegroundColor Yellow
    } catch {}
  }
}

if ($DeleteVenv) {
  $venv = Join-Path $ProjectRoot ".venv"
  if (Test-Path $venv) {
    Write-Host "Deleting venv: $venv"
    Remove-Item -Recurse -Force $venv
  }
}

if ($DeleteLogs) {
  $logs = Join-Path $ProjectRoot "logs"
  Get-ChildItem $logs -Exclude .gitkeep | Remove-Item -Force -ErrorAction SilentlyContinue
}

Write-Host "── Done ────────────────────────────────────────" -ForegroundColor Cyan
