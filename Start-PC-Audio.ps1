param([switch]$Configure, [switch]$RegisterToken, [switch]$ConfigureOnly)

$ErrorActionPreference = 'Stop'
$configDir = Join-Path $env:LOCALAPPDATA 'DiscordPcAudioBridge'
$configPath = Join-Path $configDir 'config.json'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$broker = Join-Path $PSScriptRoot 'broker_launch.py'
$previousOutputEncoding = [Console]::OutputEncoding

function Read-DiscordId([string]$Prompt) {
    do {
        $id = (Read-Host $Prompt).Trim()
    } until ($id -match '^\d{17,20}$')
    return $id
}

try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    if ($RegisterToken) {
        & $python $broker register
        exit $LASTEXITCODE
    }
    if ($Configure -or !(Test-Path -LiteralPath $configPath)) {
        & $python $broker ensure
        if ($LASTEXITCODE -ne 0) { throw 'Could not register the bot token.' }
        $invite = & $python $broker invite
        if ($LASTEXITCODE -ne 0 -or $invite -notmatch '^https://discord\.com/oauth2/authorize\?') {
            throw "Could not verify the bot token. $invite"
        }
        Start-Process $invite
        Write-Host 'Add the bot to the server that contains your voice channel.'
        Write-Host 'In that channel, add the bot and allow View Channel, Connect, and Speak.'
        $channelId = Read-DiscordId 'Voice channel ID'
        New-Item -ItemType Directory -Path $configDir -Force | Out-Null
        @{
            channelId = $channelId
        } | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding UTF8
    }

    if ($ConfigureOnly) { return }

    $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    $env:PC_AUDIO_CHANNEL_ID = $config.channelId
    & $python $broker run
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    [Console]::OutputEncoding = $previousOutputEncoding
    Remove-Item Env:PC_AUDIO_CHANNEL_ID -ErrorAction SilentlyContinue
}
