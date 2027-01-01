# Puts JARVIS in the Start Menu with Ctrl+Alt+J, and a plain icon on the desktop.
# The key sits on the Start Menu one because desktop files get moved and deleted, and Windows then says the shortcut is no longer available.
# Once he is open, the same key wakes him or puts him to sleep.
param([string]$App = (Join-Path $PSScriptRoot "JARVIS.pyw"))
$ErrorActionPreference = "Stop"

$Pythonw = Join-Path (Split-Path -Parent (Get-Command python -ErrorAction Stop).Source) "pythonw.exe"
foreach ($File in $App, $Pythonw) {
    if (-not (Test-Path -LiteralPath $File)) { throw "Could not find $File" }
}

function Save-Link($Path, $Key) {
    $Link = (New-Object -ComObject WScript.Shell).CreateShortcut($Path)
    $Link.TargetPath = $Pythonw
    $Link.Arguments = "`"$App`""
    $Link.WorkingDirectory = $PSScriptRoot
    $Link.IconLocation = Join-Path $PSScriptRoot "companion\icon.ico"
    $Link.Description = "JARVIS desktop robot"
    $Link.Hotkey = $Key
    $Link.Save()
    Write-Host "Ready: $Path"
}

# the desktop one keeps its old name, so a key Windows still remembers for it works again at once
Save-Link (Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "JARVIS (Ctrl+Alt+J).lnk") ""
Save-Link (Join-Path ([Environment]::GetFolderPath("Programs")) "JARVIS.lnk") "CTRL+ALT+J"
Write-Host "Ctrl+Alt+J opens JARVIS. Press it again to put him to sleep or wake him."
