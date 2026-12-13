@echo off
setlocal
set "PY=%LOCALAPPDATA%\FaceUpHarness"
set "PYTHONPATH=%PY%;%PYTHONPATH%"
py -3 -m faceup %*
endlocal
