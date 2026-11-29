param([switch]$Startup)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
if (!(Test-Path -LiteralPath $python)) {
    throw 'Create the Python environment and install the requirements first.'
}

$targetScript = Join-Path $PSScriptRoot 'bot_control.pyw'
$shell = New-Object -ComObject WScript.Shell

function Install-Shortcut([string]$Folder, [string]$Arguments) {
    $link = $shell.CreateShortcut((Join-Path $Folder 'DiscordAudioBot.lnk'))
    $link.TargetPath = $python
    $link.Arguments = '"' + $targetScript + '" ' + $Arguments
    $link.WorkingDirectory = $PSScriptRoot
    $link.Description = 'Stream Windows audio to a Discord voice channel'
    $link.IconLocation = "$env:SystemRoot\System32\mmsys.cpl,0"
    $link.Save()
}

Install-Shortcut ([Environment]::GetFolderPath('DesktopDirectory')) '--start'
if ($Startup) {
    Install-Shortcut ([Environment]::GetFolderPath('Startup')) '--background --start'
}
