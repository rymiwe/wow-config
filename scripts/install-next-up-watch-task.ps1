<#
.SYNOPSIS
  Register scripts/next-up-watch.py as a hidden Scheduled Task that runs at logon.

.DESCRIPTION
  Sibling of install-watch-task.ps1 (which keeps the git checkpoint watcher). This one regenerates
  NextUpData.lua after the game saves GearSnap and AI Quest Helper (see the header of next-up-watch.py).
  Runs as the current user, at logon, hidden. Idempotent: re-registers cleanly and stops an older copy first.

.PARAMETER TaskName
  Scheduled task name. Default "wow-config-nextup-watch".

.PARAMETER Cooldown
  Seconds between regenerations. Default 600 (10 minutes).

.PARAMETER Account
  Account folder name under _forever_/WTF/Account. Needed when more than one folder is there (the watcher then
  refuses to guess). Passed to the watcher as --account.

.PARAMETER Python
  python.exe to run. Default: the first python on PATH.

.PARAMETER Uninstall
  Remove the task instead of installing.

.EXAMPLE
  .\scripts\install-next-up-watch-task.ps1

.EXAMPLE
  .\scripts\install-next-up-watch-task.ps1 -Uninstall
#>
[CmdletBinding()]
param(
    [string]$TaskName = "wow-config-nextup-watch",
    [int]$Cooldown = 600,
    [string]$Account,
    [string]$Python,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

function Stop-NextUpWatcher {
    Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -and $_.CommandLine -like '*next-up-watch.py*' } |
        ForEach-Object {
            Write-Host "Stopping existing NextUp watcher PID $($_.ProcessId)"
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
}

if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Unregistered scheduled task: $TaskName"
    } else {
        Write-Host "No task named '$TaskName' found."
    }
    Stop-NextUpWatcher
    exit 0
}

if (-not $Python) {
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "python.exe not found on PATH; pass -Python <path>" }
    $Python = $cmd.Source
}
$Python = (Resolve-Path $Python).Path
$vbsPath = (Resolve-Path "$PSScriptRoot/next-up-watch-hidden.vbs").Path
$workDir = (Resolve-Path "$PSScriptRoot/..").Path

& $Python -c "import sys; assert sys.version_info >= (3, 10), sys.version"
if ($LASTEXITCODE -ne 0) { throw "$Python is older than Python 3.10" }

Stop-NextUpWatcher

$accountArg = ""
if ($Account) { $accountArg = " --account `"$Account`"" }
$action = New-ScheduledTaskAction `
    -Execute "wscript.exe" `
    -Argument "`"$vbsPath`" `"$Python`" --cooldown $Cooldown$accountArg" `
    -WorkingDirectory $workDir

$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([System.TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 5)

$principal = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

$task = New-ScheduledTask `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "Regenerate NextUpData.lua when GearSnap / AI Quest Helper are saved (runs scripts/next-up-watch.py hidden)"

Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null
Write-Host "Registered scheduled task: $TaskName"

Start-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 1
Write-Host "Started task. State: $((Get-ScheduledTask -TaskName $TaskName).State)"
Write-Host ""
Write-Host "Log: $env:USERPROFILE\.cache\next-up\watch.log"
Write-Host "Disable with: .\scripts\install-next-up-watch-task.ps1 -Uninstall"
