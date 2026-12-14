$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$ariaPython = (Get-Command python -ErrorAction Stop).Source
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    & $ariaPython -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create Python environment.' }
}
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
foreach ($ariaAsset in @('bin\ffmpeg.exe','bin\rubberband.exe','bin\sndfile.dll','models\UVR-MDX-NET-Inst_HQ_3.onnx','models\UVR_MDXNET_KARA_2.onnx','models\download_checks.json','models\mdx_model_data.json','models\vr_model_data.json')) {
    if (-not (Test-Path -LiteralPath $ariaAsset)) { throw ('Required asset missing: ' + $ariaAsset) }
}
Write-Output 'Aria Studio is ready. Double-click Start.vbs.'
