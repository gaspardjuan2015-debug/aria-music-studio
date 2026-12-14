$ErrorActionPreference = 'Stop'
$ariaFile = Join-Path $PSScriptRoot 'server.pid'
if (Test-Path -LiteralPath $ariaFile) {
    $ariaInfo = Get-Content -LiteralPath $ariaFile -Raw | ConvertFrom-Json
    $ariaProc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + [int]$ariaInfo.pid) -ErrorAction SilentlyContinue
    if ($ariaProc -and $ariaProc.CreationDate.ToUniversalTime().Ticks -eq ([datetime]$ariaInfo.created).ToUniversalTime().Ticks -and $ariaProc.CommandLine -match 'app.py') {
        & taskkill.exe /PID $ariaInfo.pid /T /F | Out-Null
    }
}
