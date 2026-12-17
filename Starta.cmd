@echo off
if not exist "%~dp0dist\SSHWorkflow.exe" (
    echo SSHWorkflow.exe was not found. See README.md for build instructions.
    pause
    exit /b 1
)
start "" "%~dp0dist\SSHWorkflow.exe"
