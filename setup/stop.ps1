<#
.SYNOPSIS
  Apaga las 3 tasks de Belsebu sin desregistrarlas.
#>

foreach ($t in @('BelsebuAHK','BelsebuHUD','BelsebuCoord')) {
  schtasks.exe /End /TN $t | Out-Null
  Write-Host "Stopped: $t" -ForegroundColor DarkGray
}
taskkill.exe /F /IM ffmpeg.exe 2>$null | Out-Null
Write-Host "All Belsebu services stopped." -ForegroundColor Green
