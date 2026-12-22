@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

python -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>nul
if errorlevel 1 (
    echo HATA: Python 3.10 veya uzeri gerekli: https://www.python.org/downloads/
    pause
    exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo HATA: ffmpeg bulunamadi. Kurmak icin: winget install ffmpeg
    pause
    exit /b 1
)

if not exist .venv python -m venv .venv
.venv\Scripts\python -m pip install --quiet --upgrade pip
.venv\Scripts\python -m pip install --quiet --only-binary :all: -r requirements.txt
if errorlevel 1 (
    echo HATA: Paketler kurulamadi. Internet baglantisini kontrol edin.
    pause
    exit /b 1
)
echo Kurulum tamamlandi. Baslatmak icin run.bat dosyasini calistirin.
pause
