$ErrorActionPreference = "Stop"

$ProjectDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$MainScript = Join-Path $ProjectDirectory "main.py"
$PythonCommand = Get-Command python -ErrorAction Stop
$Desktop = [Environment]::GetFolderPath("DesktopDirectory")
$ShortcutPath = Join-Path $Desktop "JARVIS (Ctrl+Alt+J).lnk"

if (-not (Test-Path -LiteralPath $MainScript)) {
    throw "Could not find main.py in $ProjectDirectory"
}

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonCommand.Source
$Shortcut.Arguments = "`"$MainScript`""
$Shortcut.WorkingDirectory = $ProjectDirectory
$Shortcut.Description = "Start the JARVIS voice assistant"
$Shortcut.Hotkey = "CTRL+ALT+J"
$Shortcut.Save()

Write-Host "Created desktop shortcut: $ShortcutPath"
Write-Host "Press Ctrl+Alt+J to start JARVIS without opening VS Code."
