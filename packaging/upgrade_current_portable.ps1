$ErrorActionPreference = 'Stop'
$ariaRelease = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\release'))
$ariaOld = [IO.Path]::GetFullPath((Join-Path $ariaRelease 'Aria Studio Portable'))
$ariaNew = [IO.Path]::GetFullPath((Join-Path $ariaRelease 'Aria Studio GPU Portable'))
$ariaBackup = [IO.Path]::GetFullPath((Join-Path $ariaOld 'backup-1.0-20260916'))
foreach ($ariaPath in @($ariaOld,$ariaNew,$ariaBackup)) {
    if (-not $ariaPath.StartsWith($ariaRelease + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected update path.' }
}
if (Test-Path -LiteralPath $ariaBackup) { throw 'Backup already exists; do not repeat an upgrade blindly.' }
$ariaRecord = Get-Content -LiteralPath (Join-Path $ariaOld 'runtime-cache\instance.json') -Raw | ConvertFrom-Json
$ariaOldUrl = 'http://127.0.0.1:' + $ariaRecord.port
$ariaConfig = Invoke-RestMethod ($ariaOldUrl+'/api/config')
if ($ariaConfig.root -ne $ariaOld) { throw 'Service folder does not match.' }
$ariaJobs = Invoke-RestMethod ($ariaOldUrl+'/api/jobs')
if (@($ariaJobs | Where-Object { $_.state -in @('running','starting') }).Count) { throw 'A song is being processed; wait before upgrading.' }
foreach ($ariaModel in Get-ChildItem -LiteralPath (Join-Path $ariaNew 'models') -File) {
    if ((Get-FileHash -LiteralPath $ariaModel.FullName).Hash -ne (Get-FileHash -LiteralPath (Join-Path $ariaOld ('models\'+$ariaModel.Name))).Hash) { throw 'Model files differ; preserve and review before upgrade.' }
}
function Get-AriaDataInventory {
    @(Get-ChildItem -LiteralPath (Join-Path $ariaOld 'data') -Recurse -File | Sort-Object FullName | ForEach-Object {
        [pscustomobject]@{path=$_.FullName;bytes=$_.Length;modified=$_.LastWriteTimeUtc.Ticks}
    }) | ConvertTo-Json -Compress
}
$ariaBefore = Get-AriaDataInventory
Start-Process -FilePath (Join-Path $ariaOld 'Stop Aria Studio.exe') -WindowStyle Hidden -Wait
for ($ariaAttempt=0;$ariaAttempt -lt 60;$ariaAttempt++) {
    if (-not (Get-Process -Id $ariaConfig.pid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 200
}
if (Get-Process -Id $ariaConfig.pid -ErrorAction SilentlyContinue) { throw 'Old service is still running.' }
New-Item -ItemType Directory -Path $ariaBackup | Out-Null
$ariaBefore | Set-Content -LiteralPath (Join-Path $ariaBackup 'data-inventory.json') -Encoding utf8
Get-ChildItem -LiteralPath $ariaOld -File | Copy-Item -Destination $ariaBackup
foreach ($ariaFolder in @('web','licenses','source')) {
    Copy-Item -LiteralPath (Join-Path $ariaOld $ariaFolder) -Destination $ariaBackup -Recurse
}
$ariaRuntime = [IO.Path]::GetFullPath((Join-Path $ariaOld 'runtime'))
if ($ariaRuntime -ne ($ariaOld+'\runtime')) { throw 'Unexpected runtime move target.' }
Move-Item -LiteralPath $ariaRuntime -Destination (Join-Path $ariaBackup 'runtime')
Copy-Item -LiteralPath (Join-Path $ariaNew 'runtime') -Destination $ariaOld -Recurse
Get-ChildItem -LiteralPath $ariaNew -File | Copy-Item -Destination $ariaOld -Force
foreach ($ariaFolder in @('web','licenses','source')) {
    Copy-Item -LiteralPath (Join-Path $ariaNew $ariaFolder) -Destination $ariaOld -Recurse -Force
}
if ((Get-AriaDataInventory) -ne $ariaBefore) { throw 'Unexpected data inventory change.' }
Start-Process -FilePath (Join-Path $ariaOld 'Aria Studio.exe') -ArgumentList '--no-browser' -WindowStyle Hidden
for ($ariaAttempt=0;$ariaAttempt -lt 150;$ariaAttempt++) {
    try {
        $ariaNewRecord=Get-Content -LiteralPath (Join-Path $ariaOld 'runtime-cache\instance.json') -Raw | ConvertFrom-Json
        $ariaNewUrl='http://127.0.0.1:'+$ariaNewRecord.port
        $ariaNewConfig=Invoke-RestMethod ($ariaNewUrl+'/api/config') -TimeoutSec 1
        if ($ariaNewConfig.root -eq $ariaOld -and $ariaNewConfig.hardware.mode -eq 'cuda') { break }
    } catch { }
    Start-Sleep -Milliseconds 200
}
if (-not $ariaNewConfig -or $ariaNewConfig.hardware.mode -ne 'cuda') { throw 'GPU startup did not pass; inspect runtime-cache logs. Original runtime is preserved in backup.' }
@{root=$ariaOld;backup=$ariaBackup;url=$ariaNewUrl;hardware=$ariaNewConfig.hardware;user_data_unchanged=$true} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $PSScriptRoot '..\tests\gpu-current-upgrade.json') -Encoding utf8
Write-Output ('GPU ready: '+$ariaNewUrl)
