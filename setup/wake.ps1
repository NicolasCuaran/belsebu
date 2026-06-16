<#
.SYNOPSIS
  Despierta Belsebu: vuelve a HABILITAR e iniciar las tareas programadas.
  Es el inverso de sleep.ps1.

.NOTES
  Requiere PowerShell elevado (Ejecutar como administrador).
#>

$ErrorActionPreference = 'Stop'
Write-Host "-- Belsebu: despertando ----------------------------" -ForegroundColor Cyan

foreach ($t in @('BelsebuCoord','BelsebuAHK','BelsebuHUD')) {
  try {
    Enable-ScheduledTask -TaskName $t -ErrorAction Stop | Out-Null
    Start-ScheduledTask  -TaskName $t -ErrorAction SilentlyContinue
    Write-Host "Habilitada e iniciada: $t" -ForegroundColor Green
  } catch {
    Write-Host "Omitida $t ($($_.Exception.Message))" -ForegroundColor Yellow
  }
}

Write-Host "-- Belsebu despierto y activo. ---------------------" -ForegroundColor Cyan
