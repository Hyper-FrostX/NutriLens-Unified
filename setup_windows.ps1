param(
    [ValidateSet('cpu', 'cuda')][string]$Torch = 'cpu',
    [string]$Models,
    [switch]$LabelOcrModels
)
$setupArgs = @('--torch', $Torch)
if ($Models) { $setupArgs += @('--models', $Models) }
if ($LabelOcrModels) { $setupArgs += '--label-ocr-models' }
& py -3.14 (Join-Path $PSScriptRoot 'runtime/setup.py') @setupArgs
exit $LASTEXITCODE
