param([switch]$Startup)

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    throw 'Create the Python environment and install the requirements first.'
}

$options = @()
if ($Startup) { $options += '--startup' }
& $python (Join-Path $PSScriptRoot 'broker_launch.py') shortcuts @options
exit $LASTEXITCODE
