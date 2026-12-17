param([string]$Python="python",[string]$BuildDir="build")
$ErrorActionPreference="Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$BuildDir=[IO.Path]::GetFullPath((Join-Path (Get-Location).Path $BuildDir))
New-Item -ItemType Directory -Force $BuildDir | Out-Null
& $Python -m PyInstaller --noconfirm --windowed --onedir --noupx --name GovPDF --distpath "$BuildDir/dist" --specpath "$BuildDir" --workpath "$BuildDir/temp" --paths "$PWD/backend" --add-data "$PWD/frontend/dist;frontend/dist" --add-data "$PWD/backend/ocr_worker.py;." --collect-all docx --collect-all pymupdf --hidden-import sqlalchemy.dialects.sqlite --hidden-import uvicorn.logging --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.lifespan.on --exclude-module pytest --exclude-module tkinter.test backend/desktop.py
if($LASTEXITCODE -ne 0){throw "Build failed"}
$dst="$BuildDir/dist/GovPDF"
Copy-Item examples $dst -Recurse -Force
Copy-Item frontend/*LICENSE* $dst -Force
if(Test-Path "使用手册.html"){Copy-Item "使用手册.html" $dst -Force}
Rename-Item -LiteralPath "$dst/GovPDF.exe" -NewName '公文解析台.exe'

& $Python scripts/licenses.py $dst
if($LASTEXITCODE -ne 0){throw "License collection failed"}
