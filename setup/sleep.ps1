<#
.SYNOPSIS
  Pone Belsebu a dormir: detiene y DESHABILITA las tareas programadas para que
  NO se vuelvan a iniciar al arrancar el PC. No borra nada: es reversible con wake.ps1.

.NOTES
  Requiere PowerShell elevado (Ejecutar como administrador).
#>

$ErrorActionPreference = 'Stop'
Write-Host "-- Belsebu: durmiendo ------------------------------" -ForegroundColor Cyan

foreach ($t in @('BelsebuCoord','BelsebuAHK','BelsebuHUD')) {
  try {
    Stop-ScheduledTask    -TaskName $t -ErrorAction SilentlyContinue
    Disable-ScheduledTask -TaskName $t -ErrorAction Stop | Out-Null
    Write-Host "Detenida y deshabilitada: $t" -ForegroundColor Green
  } catch {
    Write-Host "Omitida $t ($($_.Exception.Message))" -ForegroundColor Yellow
  }
}

# Mata procesos residuales por si quedaron vivos
Get-Process AutoHotkey64 -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -match 'belsebu' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Write-Host "-- Belsebu duerme. No arrancara al iniciar el PC. --" -ForegroundColor Cyan
Write-Host "Para despertarlo: setup\wake.ps1 (PowerShell elevado)" -ForegroundColor DarkGray
