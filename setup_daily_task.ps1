# Registers the JARVIS daily automation in Windows Task Scheduler (current user, no admin needed).
#
#   JARVIS Daily Clips         - every day at $RunAt: trending scan -> clip -> schedule YouTube
#                                uploads across the peak windows in .env (DAILY_PUBLISH_WINDOWS)
#   JARVIS Instagram Publisher - every 30 min: posts queued Reels whose peak time has come
#                                (only if -WithInstagram is given; needs the Instagram setup)
#
# Usage:   powershell -ExecutionPolicy Bypass -File setup_daily_task.ps1 [-RunAt 07:00] [-WithInstagram]
# Remove:  Unregister-ScheduledTask -TaskName "JARVIS Daily Clips" -Confirm:$false
param(
    [string]$RunAt = "07:00",
    [switch]$WithInstagram
)
$ErrorActionPreference = "Stop"

$Project = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = (Get-Command python -ErrorAction Stop).Source
# pythonw runs without a console window; everything is logged to logs\daily.log instead
$PythonW = Join-Path (Split-Path -Parent $Python) "pythonw.exe"
if (-not (Test-Path -LiteralPath $PythonW)) { $PythonW = $Python }

$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 4) `
    -MultipleInstances IgnoreNew

$Action = New-ScheduledTaskAction -Execute $PythonW -Argument "`"$Project\daily.py`"" -WorkingDirectory $Project
$Trigger = New-ScheduledTaskTrigger -Daily -At $RunAt
Register-ScheduledTask -TaskName "JARVIS Daily Clips" -Action $Action -Trigger $Trigger -Settings $Settings `
    -Description "JARVIS: clip trending/new videos from enabled channels, schedule Shorts at peak times" -Force | Out-Null
Write-Host "Registered 'JARVIS Daily Clips' daily at $RunAt (missed runs start when the PC is next on)."

if ($WithInstagram) {
    $IgAction = New-ScheduledTaskAction -Execute $PythonW -Argument "`"$Project\instagram_publisher.py`"" -WorkingDirectory $Project
    $IgTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddHours(8) `
        -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Days 3650)
    Register-ScheduledTask -TaskName "JARVIS Instagram Publisher" -Action $IgAction -Trigger $IgTrigger `
        -Settings $Settings -Description "JARVIS: publish queued Reels at their peak time" -Force | Out-Null
    Write-Host "Registered 'JARVIS Instagram Publisher' every 30 minutes."
}
Write-Host "Logs: $Project\logs\daily.log"
