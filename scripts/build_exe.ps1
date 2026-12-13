$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "[1/3] Generating oh-mytodesk application icon..." -ForegroundColor Cyan
.\.venv\Scripts\python.exe scripts\generate_icon.py

Write-Host "[2/3] Packaging standalone oh-mytodesk.exe via PyInstaller..." -ForegroundColor Cyan
.\.venv\Scripts\pyinstaller.exe `
    --noconfirm `
    --clean `
    --windowed `
    --name "oh-mytodesk" `
    --icon "assets\oh-mytodesk.ico" `
    --add-data "frontend;frontend" `
    --add-data "assets;assets" `
    --collect-all "webview" `
    --collect-all "winpty" `
    --collect-all "mss" `
    --collect-submodules "PIL" `
    --hidden-import "asyncssh" `
    --hidden-import "uvicorn.logging" `
    --hidden-import "uvicorn.loops.auto" `
    --hidden-import "uvicorn.protocols.http.auto" `
    --hidden-import "uvicorn.protocols.websockets.auto" `
    --hidden-import "uvicorn.lifespan.on" `
    oh_mytodesk_entry.py

Write-Host "[3/3] Build complete: dist\oh-mytodesk\oh-mytodesk.exe" -ForegroundColor Green
