#!/usr/bin/env pwsh
# gitsync — PowerShell 入口
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
py -3 (Join-Path $scriptDir "src\gitsync.py") @args
