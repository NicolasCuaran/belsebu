# Contribuir a Belsebu

¡Gracias por tu interés! Belsebu es un asistente de escritorio por voz para Claude Code.
Toda contribución —código, docs, issues— es bienvenida.

## Requisitos

- Windows 10/11
- Python 3.12
- [Claude Code CLI](https://claude.com/claude-code) autenticado por OAuth (suscripción Pro/Max)
- [AutoHotkey v2](https://www.autohotkey.com/), `ffmpeg` en el PATH
- GPU NVIDIA recomendada para STT (faster-whisper); hay fallback a CPU

## Cómo empezar

1. Haz **fork** y clona tu fork.
2. Levanta el entorno:
   ```powershell
   cd Belsebu
   .\setup\install.ps1     # crea .venv, instala deps, registra tareas
   ```
3. Crea una rama: `git checkout -b feat/mi-cambio`.

## Flujo de Pull Request

1. Asegúrate de que el proyecto arranca (`python -m belsebu run`) y que el smoke test pasa
   (`python setup/smoke_test.py`).
2. Sigue el estilo del código existente (Python tipado, módulos pequeños y enfocados).
3. Usa mensajes de commit descriptivos. Este repo usa
   [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `chore:`...).
4. Abre el PR contra `main` describiendo **qué** cambia y **por qué**.
5. Vincula el issue relacionado si existe.

## Reportar bugs / pedir features

Usa las plantillas de issues. Incluye pasos para reproducir, comportamiento esperado vs
real, y tu entorno (versión de Windows, Python, GPU).

## Nota sobre datos personales

La carpeta `.belsebu/` guarda la **memoria de runtime** del asistente (preferencias
aprendidas, progreso). Está en `.gitignore`: **no la comitees**. Si necesitas un punto de
partida, copia `.belsebu/LongTermMEMORY.example.md`.

## Código de conducta

Al participar aceptas el [Código de Conducta](CODE_OF_CONDUCT.md).
