[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$repository = Split-Path -Parent $PSScriptRoot

function Invoke-CheckedGit {
    param([string[]]$GitArguments)
    & git @GitArguments
    if ($LASTEXITCODE -ne 0) {
        throw ('Git command failed: git ' + ($GitArguments -join ' '))
    }
}

Push-Location $repository
try {
    $branch = & git branch --show-current
    if ($LASTEXITCODE -ne 0 -or $branch -ne 'main') {
        throw 'This publisher expects the reviewed main checkout.'
    }
    & git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        throw 'Existing staged changes found. Review or unstage them before publishing Task 1.'
    }
    $python = Join-Path $repository '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        throw 'The verified project .venv is missing.'
    }
    $testTemp = Join-Path $repository ('.cache\publish-tests-' + [guid]::NewGuid().ToString('N'))
    & $python -m pytest -q -p no:cacheprovider --basetemp $testTemp
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed; nothing was committed or pushed.' }

    Invoke-CheckedGit -GitArguments @('fetch', 'origin')
    $localHead = & git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read local HEAD.' }
    $remoteHead = & git rev-parse origin/main
    if ($LASTEXITCODE -ne 0 -or $localHead -ne $remoteHead) {
        throw 'main and origin/main differ. Review those commits before publishing; no force push is used.'
    }
    # Identity explicitly approved by the repository owner in this chat.
    Invoke-CheckedGit -GitArguments @('config', '--local', 'user.name', 'John Welch')
    Invoke-CheckedGit -GitArguments @('config', '--local', 'user.email', 'johndwelch004@gmail.com')
    $paths = @(
        'README.md',
        'Task-1-Extractor/README.md',
        'Task-1-Extractor/docs/ACCURACY_REVIEW.md',
        'Task-1-Extractor/docs/COMPLETED_RUN_REVIEW.md',
        'Task-1-Extractor/docs/FINAL_VERIFICATION.md',
        'Task-1-Extractor/docs/FULL_DOCUMENT_RUN.md',
        'Task-1-Extractor/docs/QUALITY_VALIDATION.md',
        'Task-1-Extractor/requirements-windows-gpu.txt',
        'Task-1-Extractor/run-gpu.ps1',
        'Task-1-Extractor/publish-task1.ps1',
        'Task-1-Extractor/scripts/review_run.py',
        'Task-1-Extractor/src/task1/extractor.py',
        'Task-1-Extractor/src/task1/outputs.py',
        'Task-1-Extractor/src/task1/quality.py',
        'Task-1-Extractor/tests/test_extractor.py',
        'Task-1-Extractor/tests/test_pdf.py',
        'Task-1-Extractor/tests/test_quality.py',
        'Task-1-Extractor/submission/v0-v1/README.md',
        'Task-1-Extractor/submission/v0-v1/docker-cis-v0-kdes.yaml',
        'Task-1-Extractor/submission/v0-v1/docker-cis-v1-kdes.yaml',
        'Task-1-Extractor/submission/v0-v1/llm_outputs.txt',
        'Task-1-Extractor/submission/v0-v1/review.json'
    )
    Invoke-CheckedGit -GitArguments (@('add', '--') + $paths)
    Invoke-CheckedGit -GitArguments @('diff', '--cached', '--check')
    Invoke-CheckedGit -GitArguments @('diff', '--cached', '--stat')
    Invoke-CheckedGit -GitArguments @('commit', '-m', 'Complete Task 1 extraction and reviewed deliverables')
    Invoke-CheckedGit -GitArguments @('push', 'origin', 'main')
    Write-Host 'Task 1 committed and pushed successfully.'
}
finally {
    Pop-Location
}
