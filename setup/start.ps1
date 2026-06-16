<#
.SYNOPSIS
  Arranca las 3 tasks de Belsebu en orden. NO requiere admin.

.NOTES
  Útil para iniciar manualmente sin esperar al próximo login.
#>

$ErrorActionPreference = 'Continue'

Write-Host "Starting BelsebuCoord..." -ForegroundColor Cyan
schtasks.exe /Run /TN BelsebuCoord | Out-Null
Start-Sleep -Seconds 6

Write-Host "Health check..."
try {
  $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8766/health" -TimeoutSec 3
  Write-Host "  Coordinator: $($resp | ConvertTo-Json -Compress)" -ForegroundColor Green
} catch {
  Write-Host "  Coordinator no responde aún. Mirá los logs en logs/" -ForegroundColor Yellow
}

Write-Host "Starting BelsebuAHK..." -ForegroundColor Cyan
schtasks.exe /Run /TN BelsebuAHK | Out-Null

Write-Host "Starting BelsebuHUD..." -ForegroundColor Cyan
schtasks.exe /Run /TN BelsebuHUD | Out-Null

Write-Host ""
Write-Host "Belsebu vivo. Apretá Win+B y hablá." -ForegroundColor Green
