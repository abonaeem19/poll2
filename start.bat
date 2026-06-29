@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   تشغيل نظام الاستبيان + الحضور
echo ============================================
echo.
echo [1/2] تثبيت المتطلبات...
pip install -r requirements.txt
echo.
echo [2/2] تشغيل الخادم...
echo.
python app.py
pause
