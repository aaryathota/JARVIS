# Creates the desktop shortcut that opens the JARVIS robot. Once he is open, the same key wakes him or puts him to sleep.
$ErrorActionPreference = "Stop"

$ProjectDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $ProjectDirectory "JARVIS.pyw"
$Pythonw = Join-Path (Split-Path -Parent (Get-Command python -ErrorAction Stop).Source) "pythonw.exe"
$ShortcutPath = Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "JARVIS (Ctrl+Alt+J).lnk"

foreach ($File in $App, $Pythonw) {
    if (-not (Test-Path -LiteralPath $File)) { throw "Could not find $File" }
}

$Shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Pythonw
$Shortcut.Arguments = "`"$App`""
$Shortcut.WorkingDirectory = $ProjectDirectory
$Shortcut.IconLocation = Join-Path $ProjectDirectory "companion\icon.ico"
$Shortcut.Description = "JARVIS desktop robot"
$Shortcut.Hotkey = "CTRL+ALT+J"
$Shortcut.Save()

Write-Host "Ready: $ShortcutPath"
Write-Host "Ctrl+Alt+J opens JARVIS. Press it again to put him to sleep or wake him."
