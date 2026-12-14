$ErrorActionPreference = 'Stop'
$ariaRoot = $PSScriptRoot
$ariaGpuPython = Join-Path $ariaRoot '.venv-gpu\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $ariaGpuPython)) {
    & (Join-Path $ariaRoot '.venv\Scripts\python.exe') -m venv (Join-Path $ariaRoot '.venv-gpu')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create GPU environment.' }
}
& $ariaGpuPython -m pip install -r (Join-Path $ariaRoot 'requirements-gpu-lock.txt') --extra-index-url https://download.pytorch.org/whl/cu128
if ($LASTEXITCODE -ne 0) { throw 'GPU dependency installation failed.' }
& $ariaGpuPython (Join-Path $ariaRoot 'packaging\patch_gpu_dependencies.py')
if ($LASTEXITCODE -ne 0) { throw 'GPU diagnostics patch failed.' }
& $ariaGpuPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'GPU dependency check failed.' }
& $ariaGpuPython (Join-Path $ariaRoot 'hardware.py')
Set-Content -LiteralPath (Join-Path $ariaRoot '.venv-gpu\aria-ready') -Value '1.1' -Encoding ascii
