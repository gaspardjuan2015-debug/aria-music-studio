$ErrorActionPreference = 'Stop'
trap {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show(('Aria Studio could not start. Please check server-error.log.' + [Environment]::NewLine + $_.Exception.Message), 'Aria Studio') | Out-Null
    exit 1
}
$ariaRoot = $PSScriptRoot
$ariaPython = Join-Path $ariaRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath (Join-Path $ariaRoot '.venv-gpu\aria-ready')) {
    $ariaPython = Join-Path $ariaRoot '.venv-gpu\Scripts\python.exe'
}
$ariaUrl = 'http://127.0.0.1:18749/'
try {
    $ariaSaved = Get-Content -LiteralPath (Join-Path $ariaRoot 'server.pid') -Raw | ConvertFrom-Json
    if ($ariaSaved.url -match '^http://127\.0\.0\.1:[0-9]+/$') { $ariaUrl = $ariaSaved.url }
} catch { }
try {
    $ariaReady = Invoke-RestMethod ($ariaUrl + 'api/config') -TimeoutSec 2
} catch { $ariaReady = $null }
if (-not $ariaReady -or $ariaReady.name -ne 'Aria Studio' -or $ariaReady.python -ne $ariaPython -or $ariaReady.root -ne $ariaRoot) {
    $ariaListener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $ariaListener.Start()
    $ariaPort = $ariaListener.LocalEndpoint.Port
    $ariaListener.Stop()
    $ariaUrl = 'http://127.0.0.1:' + $ariaPort + '/'
    $env:ARIA_PORT = [string]$ariaPort
    if (-not (Test-Path -LiteralPath $ariaPython)) { throw 'Python environment missing. See README.md.' }
    Start-Process -FilePath $ariaPython -ArgumentList @('-u', ('"' + (Join-Path $ariaRoot 'app.py') + '"')) -WorkingDirectory $ariaRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $ariaRoot 'server.log') -RedirectStandardError (Join-Path $ariaRoot 'server-error.log')
    $ariaReady = $null
    for ($ariaTry = 0; $ariaTry -lt 60; $ariaTry++) {
        Start-Sleep -Milliseconds 500
        try { $ariaReady = Invoke-RestMethod ($ariaUrl + 'api/config') -TimeoutSec 2; break } catch { }
    }
    if (-not $ariaReady -or $ariaReady.name -ne 'Aria Studio' -or $ariaReady.python -ne $ariaPython) { throw 'Aria Studio could not start. See server-error.log.' }
}
if ($ariaReady.pid) {
    $ariaProc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + [int]$ariaReady.pid)
    @{pid=$ariaReady.pid;created=$ariaProc.CreationDate.ToUniversalTime().ToString('o');url=$ariaUrl} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $ariaRoot 'server.pid') -Encoding utf8
}
Start-Process $ariaUrl
