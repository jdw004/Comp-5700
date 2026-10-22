[CmdletBinding()]
param(
    [string]$Pdf1 = 'docker-cis-v0.pdf',
    [string]$Pdf2 = 'docker-cis-v1.pdf',
    [string]$OutputDirectory = 'outputs/windows-gpu-v0-v1',
    [switch]$Resume
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Project environment missing: create .venv in the repository root and install the CUDA dependencies first.'
}
Push-Location $PSScriptRoot
try {
    & $python -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable in this environment'; print('GPU:', torch.cuda.get_device_name(0), '| PyTorch:', torch.__version__, flush=True)"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $cliArgs = @('-u', '-m', 'src.task1', $Pdf1, $Pdf2,
        '--device', 'cuda', '--cache-dir', '.cache/huggingface',
        '--output-dir', $OutputDirectory)
    if ($Resume) { $cliArgs += '--resume' }
    & $python @cliArgs
    $runExitCode = $LASTEXITCODE
}
finally {
    Pop-Location
}
exit $runExitCode
