<#
.SYNOPSIS
  Belsebu installer for Windows 11 + miniconda.

.DESCRIPTION
  Pasos:
    1. Verifica Python 3.12 disponible (miniconda3 o sistema).
    2. Crea venv en .venv/ del proyecto.
    3. Instala requirements.txt.
    4. Copia voz Piper desde Rafael si existe; si no, te dice cómo bajarla.
    5. Registra 3 scheduled tasks: BelsebuCoord, BelsebuAHK, BelsebuHUD.
    6. Deshabilita autostart de Rafael (RafaelCoord, RafaelAHK, RafaelHUD) si existen.

.NOTES
  Requiere PowerShell ejecutado como Administrador (para registrar tasks y
  deshabilitar las de Rafael).

  Re-ejecutable: si las tasks ya existen, las reemplaza. Si la venv ya existe,
  la reusa.
#>

[CmdletBinding()]
param(
  [switch]$SkipDeps,
  [switch]$SkipTasks,
  [switch]$SkipRafaelDisable
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
$VenvPath = Join-Path $ProjectRoot ".venv"
$PythonInVenv = Join-Path $VenvPath "Scripts\python.exe"

Write-Host "── Belsebu installer ──────────────────────────" -ForegroundColor Cyan
Write-Host "Project root: $ProjectRoot"

# ── 1. Locate base Python ────────────────────────────────────────────────
function Resolve-Python {
  $candidates = @(
    "C:\Users\$env:USERNAME\miniconda3\python.exe",
    "C:\Users\$env:USERNAME\anaconda3\python.exe",
    "python.exe"
  )
  foreach ($c in $candidates) {
    try {
      $found = (Get-Command $c -ErrorAction Stop).Source
      if ($found) { return $found }
    } catch {}
  }
  throw "No encontré Python 3.12. Instalá miniconda3 o python.org y reintentá."
}

$BasePython = Resolve-Python
$ver = & $BasePython --version 2>&1
Write-Host "Base Python: $BasePython ($ver)"

# ── 2. Create / reuse venv ───────────────────────────────────────────────
if (-not (Test-Path $PythonInVenv)) {
  Write-Host "Creando venv en $VenvPath ..."
  & $BasePython -m venv $VenvPath
} else {
  Write-Host "venv existente reutilizada."
}

# ── 3. Install requirements ──────────────────────────────────────────────
if (-not $SkipDeps) {
  Write-Host "Instalando requirements.txt ..."
  & $PythonInVenv -m pip install --upgrade pip wheel setuptools | Out-Null
  & $PythonInVenv -m pip install -r (Join-Path $ProjectRoot "requirements.txt")
  Write-Host "Deps instaladas."
} else {
  Write-Host "─ SkipDeps: salteado pip install" -ForegroundColor Yellow
}

# ── 4. Copy Piper voice from Rafael (if available) ──────────────────────
$BelseuVoicesDir = Join-Path $ProjectRoot "voices"
$voiceName = "es_MX-ald-medium"
$voiceOnnx = Join-Path $BelseuVoicesDir "$voiceName.onnx"
if (-not (Test-Path $voiceOnnx)) {
  $rafaelVoice = "C:\Users\$env:USERNAME\OneDrive\Desktop\Personal_Proyects\Rafael\shared\voices\$voiceName.onnx"
  if (Test-Path $rafaelVoice) {
    Write-Host "Copiando voz Piper desde Rafael..."
    Copy-Item $rafaelVoice $voiceOnnx
    Copy-Item "$rafaelVoice.json" "$voiceOnnx.json"
  } else {
    Write-Host "⚠ Voz Piper '$voiceName' no encontrada en ningún lado." -ForegroundColor Yellow
    Write-Host "  Bajala con:" -ForegroundColor Yellow
    Write-Host "    python -m piper.download_voices $voiceName --data-dir `"$BelseuVoicesDir`""
  }
} else {
  Write-Host "Voz Piper ya presente."
}

# ── 5. Disable Rafael autostart ──────────────────────────────────────────
if (-not $SkipRafaelDisable) {
  foreach ($t in @('RafaelCoord','RafaelAHK','RafaelHUD')) {
    try {
      $task = Get-ScheduledTask -TaskName $t -ErrorAction Stop
      Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
      Disable-ScheduledTask -TaskName $t | Out-Null
      Write-Host "Rafael disabled: $t" -ForegroundColor DarkGray
    } catch {}
  }
}

# ── 6. Register Belsebu scheduled tasks ──────────────────────────────────
if (-not $SkipTasks) {
  $logsDir = Join-Path $ProjectRoot "logs"
  if (-not (Test-Path $logsDir)) { New-Item -ItemType Directory $logsDir | Out-Null }

  $tasks = @(
    @{
      Name = 'BelsebuCoord'
      Action = New-ScheduledTaskAction `
        -Execute $PythonInVenv `
        -Argument "-m belsebu run" `
        -WorkingDirectory $ProjectRoot
      Description = 'Belsebu - FastAPI coordinator'
    },
    @{
      Name = 'BelsebuAHK'
      Action = New-ScheduledTaskAction `
        -Execute "C:\Users\$env:USERNAME\AppData\Local\Programs\AutoHotkey\v2\AutoHotkey64.exe" `
        -Argument "`"$ProjectRoot\trigger\belsebu.ahk`"" `
        -WorkingDirectory $ProjectRoot
      Description = 'Belsebu - Win+B hotkey'
    },
    @{
      Name = 'BelsebuHUD'
      Action = New-ScheduledTaskAction `
        -Execute $PythonInVenv `
        -Argument "-m belsebu hud" `
        -WorkingDirectory $ProjectRoot
      Description = 'Belsebu - HUD overlay'
    }
  )

  $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
  $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)

  foreach ($t in $tasks) {
    try { Unregister-ScheduledTask -TaskName $t.Name -Confirm:$false -ErrorAction SilentlyContinue } catch {}
    Register-ScheduledTask `
      -TaskName $t.Name `
      -Action $t.Action `
      -Trigger $trigger `
      -Principal $principal `
      -Settings $settings `
      -Description $t.Description | Out-Null
    Write-Host "Registered task: $($t.Name)" -ForegroundColor Green
  }
}

Write-Host ""
Write-Host "── Done ────────────────────────────────────────" -ForegroundColor Cyan
Write-Host "Arrancá ahora con:" -ForegroundColor White
Write-Host "  Start-ScheduledTask BelsebuCoord ; Start-Sleep 6"
Write-Host "  Start-ScheduledTask BelsebuAHK"
Write-Host "  Start-ScheduledTask BelsebuHUD"
Write-Host ""
Write-Host "O reiniciá la sesión - arrancan solos al login." -ForegroundColor White
