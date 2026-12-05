@echo off
chcp 65001 >nul
setlocal EnableExtensions DisableDelayedExpansion

rem H3ZeroStudio Lab: install / update for Windows.
rem Usage: this.bat [ComfyUI folder or portable root] [python.exe]
rem H3LAB_NO_PAUSE=1 disables the final pause for scripted use.
set "REPO=https://github.com/fater11/H3ZeroStudio-ast.git"
set "NODE_NAME=ComfyUI-H3ZeroStudio-Lab"
set "COMFY_DIR="
set "PYTHON_EXE="
set "NODE_DIR="
set "RC=1"

echo ============================================================
echo           H3ZeroStudio Lab - установка / обновление
echo ============================================================
echo Перед запуском завершите генерацию и закройте ComfyUI.
echo Проекты, модели и пользовательские данные не удаляются.
echo.

where git.exe >nul 2>&1
if errorlevel 1 goto no_git

rem Prefer an explicit path. Otherwise search relative to the BAT, not just CWD.
if not "%~1"=="" goto explicit_comfy
call :find_comfy "%~dp0ComfyUI"
call :find_comfy "%~dp0."
call :find_comfy "%~dp0.."
call :find_comfy "%~dp0..\.."
call :find_comfy "%~dp0..\..\.."
call :find_comfy "%CD%\ComfyUI"
call :find_comfy "%CD%"
if not defined COMFY_DIR goto no_comfy
goto find_node

:explicit_comfy
call :find_comfy "%~f1"
call :find_comfy "%~f1\ComfyUI"
if not defined COMFY_DIR goto no_comfy

:find_node
set "NODE_DIR=%COMFY_DIR%\custom_nodes\%NODE_NAME%"
set "ALT_DIR=%COMFY_DIR%\custom_nodes\H3ZeroStudio-ast"
if exist "%NODE_DIR%\" if exist "%ALT_DIR%\" goto duplicate_nodes
if exist "%ALT_DIR%\" set "NODE_DIR=%ALT_DIR%"

rem Also allow this BAT to be run from an existing, differently named clone.
for %%I in ("%~dp0..") do set "BAT_PARENT=%%~fI"
if /i not "%BAT_PARENT%"=="%COMFY_DIR%\custom_nodes" goto choose_python
if not exist "%~dp0h3s_core.py" goto choose_python
if not exist "%~dp0.git" goto choose_python
for %%I in ("%~dp0.") do set "BAT_NODE=%%~fI"
if /i "%BAT_NODE%"=="%NODE_DIR%" goto choose_python
if exist "%NODE_DIR%\" goto duplicate_nodes
set "NODE_DIR=%BAT_NODE%"

:choose_python
if not "%~2"=="" goto explicit_python
call :find_python "%COMFY_DIR%\..\python_embeded\python.exe"
call :find_python "%COMFY_DIR%\python_embeded\python.exe"
call :find_python "%COMFY_DIR%\.venv\Scripts\python.exe"
call :find_python "%COMFY_DIR%\venv\Scripts\python.exe"
call :find_python "%COMFY_DIR%\..\.venv\Scripts\python.exe"
call :find_python "%COMFY_DIR%\..\venv\Scripts\python.exe"
if not defined PYTHON_EXE goto no_python
goto verify_python

:explicit_python
call :find_python "%~f2"
if not defined PYTHON_EXE goto no_python

:verify_python
"%PYTHON_EXE%" -s -m pip --version >nul 2>&1
if errorlevel 1 goto no_pip
echo ComfyUI: "%COMFY_DIR%"
echo Нода:    "%NODE_DIR%"
echo Python:  "%PYTHON_EXE%"
echo.

if not exist "%NODE_DIR%\" goto install_node
if not exist "%NODE_DIR%\.git" goto not_git_repo
git.exe -C "%NODE_DIR%" rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 goto not_git_repo

rem Never update an unrelated repository, detached HEAD or another branch.
set "ORIGIN="
for /f "delims=" %%I in ('git.exe -C "%NODE_DIR%" config --get remote.origin.url 2^>nul') do set "ORIGIN=%%I"
if /i "%ORIGIN%"=="%REPO%" goto check_branch
if /i "%ORIGIN%"=="https://github.com/fater11/H3ZeroStudio-ast" goto check_branch
if /i "%ORIGIN%"=="git@github.com:fater11/H3ZeroStudio-ast.git" goto check_branch
if /i "%ORIGIN%"=="git@github.com:fater11/H3ZeroStudio-ast" goto check_branch
if /i "%ORIGIN%"=="ssh://git@github.com/fater11/H3ZeroStudio-ast.git" goto check_branch
goto wrong_origin

:check_branch
set "BRANCH="
for /f "delims=" %%I in ('git.exe -C "%NODE_DIR%" symbolic-ref --quiet --short HEAD 2^>nul') do set "BRANCH=%%I"
if not "%BRANCH%"=="main" goto wrong_branch
git.exe -C "%NODE_DIR%" diff --quiet --
if errorlevel 1 goto dirty_tree
git.exe -C "%NODE_DIR%" diff --cached --quiet --
if errorlevel 1 goto dirty_tree

echo [1/2] Получаем последнюю версию из GitHub...
git.exe -C "%NODE_DIR%" fetch origin main
if errorlevel 1 goto git_failed
rem Refuse local commits not present upstream; no reset, stash or force.
git.exe -C "%NODE_DIR%" merge-base --is-ancestor HEAD FETCH_HEAD
if errorlevel 1 goto divergent
git.exe -C "%NODE_DIR%" merge --ff-only --no-overwrite-ignore FETCH_HEAD
if errorlevel 1 goto git_failed
goto install_requirements

:install_node
echo [1/2] Нода не найдена. Устанавливаем H3ZeroStudio Lab...
git.exe clone --branch main --single-branch "%REPO%" "%NODE_DIR%"
if errorlevel 1 goto git_failed

:install_requirements
echo.
echo [2/2] Проверяем зависимости в Python ComfyUI...
if not exist "%NODE_DIR%\requirements.txt" goto no_requirements
"%PYTHON_EXE%" -s -m pip install --disable-pip-version-check -r "%NODE_DIR%\requirements.txt"
if errorlevel 1 goto pip_failed
goto success

:no_requirements
echo requirements.txt отсутствует. Установка зависимостей пропущена.

:success
echo.
echo ============================================================
echo Готово! Нода установлена или обновлена.
git.exe -C "%NODE_DIR%" log -1 --format="Версия Git: %%h"
echo Запустите ComfyUI и обновите страницу браузера.
echo Нода: MiniMax H3 / H3ZeroStudio Lab
echo Модели скачиваются отдельно через интерфейс ноды.
echo ============================================================
set "RC=0"
goto finish

:no_git
echo ОШИБКА: Git не найден в PATH. Установите Git for Windows:
echo https://git-scm.com/download/win
goto finish

:no_comfy
echo ОШИБКА: не найдена папка ComfyUI с main.py и custom_nodes.
echo Поместите BAT в корневую папку portable / Easy-Install или ComfyUI.
echo Можно передать путь к ComfyUI первым аргументом.
goto finish

:no_python
echo ОШИБКА: Python ComfyUI не найден.
echo Поддерживаются python_embeded, .venv и venv.
echo Укажите точный путь к python.exe вторым аргументом.
goto finish

:no_pip
echo ОШИБКА: pip недоступен в выбранном Python ComfyUI.
echo Проверьте окружение. Нода не обновлялась.
goto finish

:duplicate_nodes
echo ОШИБКА: обнаружено несколько копий H3ZeroStudio Lab.
echo Оставьте одну активную копию в custom_nodes. Файлы не изменены.
goto finish

:not_git_repo
echo ОШИБКА: папка ноды существует, но не является Git-клоном.
echo Сохраните её отдельно и повторите установку. Ничего не удалено.
goto finish

:wrong_origin
echo ОШИБКА: origin существующей папки не соответствует репозиторию Lab.
echo Проверьте адрес Git вручную. Файлы не изменены.
goto finish

:wrong_branch
echo ОШИБКА: нода находится не на ветке main или в detached HEAD.
echo Сохраните изменения и переключите ветку вручную.
goto finish

:dirty_tree
echo ОШИБКА: в ноде есть локальные изменения отслеживаемых файлов.
echo Сохраните их вручную перед обновлением. Ничего не перезаписано.
goto finish

:divergent
echo ОШИБКА: локальная история содержит собственные коммиты.
echo Автоматическое обновление остановлено. Согласуйте ветки вручную.
goto finish

:git_failed
echo ОШИБКА: Git не завершил установку или обновление.
echo Проверьте сеть, доступ к GitHub и сообщения Git выше.
goto finish

:pip_failed
echo ОШИБКА: код ноды получен, но зависимости установлены не полностью.
echo Исправьте ошибку pip и повторите запуск BAT.
goto finish

:finish
echo.
if not "%H3LAB_NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%

:find_comfy
if defined COMFY_DIR exit /b 0
if not exist "%~1\main.py" exit /b 0
if not exist "%~1\custom_nodes\" exit /b 0
for %%I in ("%~1\.") do set "COMFY_DIR=%%~fI"
exit /b 0

:find_python
if defined PYTHON_EXE exit /b 0
if not exist "%~1" exit /b 0
for %%I in ("%~1") do set "PYTHON_EXE=%%~fI"
exit /b 0
