param(
    [ValidateSet('cpu', 'cuda')][string]$Torch = 'cpu',
    [string]$Models = 'release/nutriai-inference-private.zip'
)
& py -3.14 (Join-Path $PSScriptRoot 'runtime/setup.py') --torch $Torch --models $Models
exit $LASTEXITCODE
