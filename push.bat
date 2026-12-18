@echo off
REM Push FeeLoop to https://github.com/pughal-prog/Feeloop
REM Double-click this file. Claude leaves the commit message in .commit_message.txt.
cd /d "%~dp0"
where git >nul 2>nul || (echo Git is not installed. Get it from https://git-scm.com/download/win & pause & exit /b 1)
git config user.email >nul 2>nul || (
  echo Git does not know who you are yet. Run these two lines once, then run push.bat again:
  echo   git config --global user.name "Your Name"
  echo   git config --global user.email "you@example.com"
  pause & exit /b 1
)
if not exist ".git" (
  git init
  git symbolic-ref HEAD refs/heads/main
  git remote add origin https://github.com/pughal-prog/Feeloop.git
)
git add -A
if exist ".commit_message.txt" (
  git commit -F ".commit_message.txt"
) else (
  git commit -m "Update FeeLoop"
)
git push -u origin main
if errorlevel 1 (
  echo.
  echo Push failed. Read the message above.
  pause & exit /b 1
)
if exist ".commit_message.txt" del ".commit_message.txt"
echo.
echo Pushed to https://github.com/pughal-prog/Feeloop
pause
