$ErrorActionPreference='Stop'
$ariaRelease=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\release'))
$ariaCurrent=[IO.Path]::GetFullPath((Join-Path $ariaRelease 'Aria Studio Portable'))
$ariaStage=[IO.Path]::GetFullPath((Join-Path $ariaRelease 'Aria Studio GPU Portable'))
$ariaBackup=[IO.Path]::GetFullPath((Join-Path $ariaCurrent 'backup-1.1-stems-20260916'))
foreach($ariaPath in @($ariaCurrent,$ariaStage,$ariaBackup)){
    if(-not $ariaPath.StartsWith($ariaRelease+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Unexpected upgrade path'}
}
if(Test-Path -LiteralPath $ariaBackup){throw 'Backup already exists; inspect before repeating'}
$ariaRecord=Get-Content -LiteralPath (Join-Path $ariaCurrent 'runtime-cache\instance.json') -Raw | ConvertFrom-Json
$ariaUrl='http://127.0.0.1:'+$ariaRecord.port
$ariaConfig=Invoke-RestMethod ($ariaUrl+'/api/config')
if($ariaConfig.root -ne $ariaCurrent -or $ariaConfig.version -ne '1.1.0'){throw 'Unexpected running version or folder'}
$ariaJobs=Invoke-RestMethod ($ariaUrl+'/api/jobs')
if(@($ariaJobs | Where-Object {$_.state -in @('running','starting')}).Count){throw 'Active user job; postpone update'}
# No dependency changed. Require the manifests to agree on every runtime file.
$ariaOldManifest=Get-Content -LiteralPath (Join-Path $ariaCurrent 'portable-manifest.json') -Raw | ConvertFrom-Json
$ariaNewManifest=Get-Content -LiteralPath (Join-Path $ariaStage 'portable-manifest.json') -Raw | ConvertFrom-Json
foreach($ariaEntry in $ariaNewManifest.files.PSObject.Properties){
    if($ariaEntry.Name.StartsWith('runtime/') -and $ariaOldManifest.files.($ariaEntry.Name) -ne $ariaEntry.Value){throw 'Runtime differs: full dependency upgrade required'}
}
function Get-AriaInventory {
    @(Get-ChildItem -LiteralPath (Join-Path $ariaCurrent 'data') -Recurse -File | Sort-Object FullName | ForEach-Object {
        [pscustomobject]@{path=$_.FullName;bytes=$_.Length;modified=$_.LastWriteTimeUtc.Ticks}
    }) | ConvertTo-Json -Compress
}
$ariaBefore=Get-AriaInventory
Start-Process -FilePath (Join-Path $ariaCurrent 'Stop Aria Studio.exe') -WindowStyle Hidden -Wait
if(Get-Process -Id $ariaConfig.pid -ErrorAction SilentlyContinue){throw 'Service has not stopped'}
New-Item -ItemType Directory -Path $ariaBackup | Out-Null
$ariaBefore | Set-Content -LiteralPath (Join-Path $ariaBackup 'data-inventory.json') -Encoding utf8
Get-ChildItem -LiteralPath $ariaCurrent -File | Copy-Item -Destination $ariaBackup
foreach($ariaFolder in @('web','licenses','source')){Copy-Item -LiteralPath (Join-Path $ariaCurrent $ariaFolder) -Destination $ariaBackup -Recurse}
try {
    Get-ChildItem -LiteralPath $ariaStage -File | Copy-Item -Destination $ariaCurrent -Force
    foreach($ariaFolder in @('web','licenses','source')){Copy-Item -LiteralPath (Join-Path $ariaStage $ariaFolder) -Destination $ariaCurrent -Recurse -Force}
    Copy-Item -LiteralPath (Join-Path $ariaStage 'vendor_scnet') -Destination $ariaCurrent -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $ariaStage 'models\scnet_xl_ihf') -Destination (Join-Path $ariaCurrent 'models') -Recurse
    if((Get-AriaInventory) -ne $ariaBefore){throw 'Data inventory changed unexpectedly'}
} catch {
    Get-ChildItem -LiteralPath $ariaBackup -File | Where-Object {$_.Name -ne 'data-inventory.json'} | Copy-Item -Destination $ariaCurrent -Force
    foreach($ariaFolder in @('web','licenses','source')){Copy-Item -LiteralPath (Join-Path $ariaBackup $ariaFolder) -Destination $ariaCurrent -Recurse -Force}
    Start-Process -FilePath (Join-Path $ariaCurrent 'Aria Studio.exe') -ArgumentList '--no-browser' -WindowStyle Hidden
    throw
}
'Rollback: stop Aria, copy backed-up root files/web/licenses/source over the installation. Runtime and user data were never changed. Additional instrument model files may remain.' | Set-Content -LiteralPath (Join-Path $ariaBackup 'ROLLBACK.txt')
Start-Process -FilePath (Join-Path $ariaCurrent 'Aria Studio.exe') -ArgumentList '--no-browser' -WindowStyle Hidden
@{root=$ariaCurrent;backup=$ariaBackup;user_data_unchanged=$true;runtime_unchanged=$true} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot '..\tests\stems-current-upgrade.json') -Encoding utf8
Write-Output 'Upgrade copied; verify service health and new model before delivery.'
