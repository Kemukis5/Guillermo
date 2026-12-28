@echo off
title Jarvis
cd /d "%~dp0"
py -3.12 hey_claude.py
if errorlevel 1 pause
