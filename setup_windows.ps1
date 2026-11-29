param(
    [ValidateSet('cpu', 'cuda')][string]$Torch = 'cpu',
    [string]$Models
)
$setupArgs = @('--torch', $Torch)
if ($Models) { $setupArgs += @('--models', $Models) }
& py -3.14 (Join-Path $PSScriptRoot 'runtime/setup.py') @setupArgs
exit $LASTEXITCODE
