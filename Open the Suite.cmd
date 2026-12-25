@echo off
rem Opens every editing and utility tool on one page. Leave this window open while you use it.
title The Suite
cd /d "%~dp0"
py -3 -m pipeline_bridges.suite open
if errorlevel 1 pause
