#Requires AutoHotkey v2.0
#SingleInstance Force

; Belsebu — Win+B hold-to-talk con device default del sistema
;
; Comportamiento:
;   - Keydown → POST /record/start (el coord usa sounddevice + default mic actual)
;   - Keyup   → POST /record/stop con metadata; el coord dispara el pipeline
;
; Sin ffmpeg local. La grabación corre en el coord, así que cambiar el mic default
; en Windows (Sound settings) o desconectar el USB del Corsair → el siguiente
; recording usa el nuevo default sin tocar nada.

A_MenuMaskKey := "vkE8"

; ── Constants ───────────────────────────────────────────────────────────────
PYTHON := "C:\Users\Ncuar\miniconda3\python.exe"
PROJECT_DIR := "C:\Users\Ncuar\OneDrive\Desktop\Personal_Proyects\Belsebu"
CAPTURE_PY := PROJECT_DIR "\trigger\capture.py"
SHARED_DIR := PROJECT_DIR "\tmp"
LOG_FILE := PROJECT_DIR "\logs\ahk.log"

START_URL := "http://127.0.0.1:8766/record/start"
STOP_URL  := "http://127.0.0.1:8766/record/stop"

SENSITIVE_KEYWORDS := ["1password", "bitwarden", "keepass", "signal"]

; ── Estado global ────────────────────────────────────────────────────────────
global g_recording := false
global g_ts := 0
global g_downAt := 0
global g_imgPath := ""
global g_activeTitle := ""
global g_activeProcess := ""
global g_activeClass := ""

; ── Hotkey ──────────────────────────────────────────────────────────────────
#InputLevel 1
#b::OnKeyDown()
#b up::OnKeyUp()

OnKeyDown() {
    global g_recording, g_ts, g_downAt, g_imgPath
    global g_activeTitle, g_activeProcess, g_activeClass

    if (g_recording)
        return  ; autorepeat — ignorar
    g_recording := true
    g_ts := A_TickCount
    g_downAt := A_TickCount

    ; Active window metadata
    try {
        g_activeTitle   := WinGetTitle("A")
        g_activeProcess := WinGetProcessName("A")
        g_activeClass   := WinGetClass("A")
    } catch {
        g_activeTitle   := ""
        g_activeProcess := ""
        g_activeClass   := ""
    }

    isSensitive := false
    for kw in SENSITIVE_KEYWORDS {
        if (InStr(g_activeTitle, kw, false) || InStr(g_activeProcess, kw, false)) {
            isSensitive := true
            break
        }
    }
    g_imgPath := isSensitive ? "" : (SHARED_DIR "\" g_ts "_screen.png")

    try FileAppend("[" A_Now "] DOWN ts=" g_ts " process=" g_activeProcess " sensitive=" isSensitive "`n", LOG_FILE)

    ; 1) Screenshot async (no bloqueante)
    if (!isSensitive) {
        Run('"' PYTHON '" "' CAPTURE_PY '" "' g_imgPath '"', , "Hide")
    }

    ; 2) POST /record/start (coord cancela pipeline activo + arranca recording)
    whr := ComObject("WinHttp.WinHttpRequest.5.1")
    whr.Open("POST", START_URL, false)
    whr.SetTimeouts(0, 500, 500, 500)
    try {
        whr.Send("")
    } catch as e {
        try FileAppend("[" A_Now "] /record/start failed: " e.Message "`n", LOG_FILE)
    }
}

OnKeyUp() {
    global g_recording, g_ts, g_downAt, g_imgPath
    global g_activeTitle, g_activeProcess, g_activeClass

    if (!g_recording)
        return
    g_recording := false

    elapsed := A_TickCount - g_downAt
    try FileAppend("[" A_Now "] UP ts=" g_ts " duration_ms=" elapsed "`n", LOG_FILE)

    ; POST /record/stop con metadata; el coord decide si descartar o procesar
    whr := ComObject("WinHttp.WinHttpRequest.5.1")
    whr.Open("POST", STOP_URL, false)
    whr.SetRequestHeader("Content-Type", "application/json")
    whr.SetTimeouts(0, 2000, 2000, 2000)

    safeImg := StrReplace(g_imgPath, "\", "\\")
    safeTitle := StrReplace(StrReplace(g_activeTitle, "\", "\\"), '"', '\"')
    safeProcess := StrReplace(StrReplace(g_activeProcess, "\", "\\"), '"', '\"')
    safeClass := StrReplace(StrReplace(g_activeClass, "\", "\\"), '"', '\"')

    body := '{"ts":' g_ts ',"screen_path":"' safeImg '","active_window":{"title":"' safeTitle '","process":"' safeProcess '","class":"' safeClass '"}}'

    try {
        whr.Send(body)
    } catch as e {
        try FileAppend("[" A_Now "] /record/stop failed: " e.Message "`n", LOG_FILE)
    }
}
#InputLevel 0
