@echo off
chcp 65001 >nul
title 暗区突围收益OCR服务
echo ========================================
echo   暗区突围收益记录 - OCR后端服务
echo ========================================
echo.
echo 正在启动服务...
echo.

cd /d "%~dp0"
start "" http://127.0.0.1:5000/health
python aq_ocr_server.py

pause
