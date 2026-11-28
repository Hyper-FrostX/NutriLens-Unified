$labelPython = $env:LABELLENS_LABEL_PYTHON
if ($labelPython) {
    if (![IO.Path]::IsPathRooted($labelPython)) { $labelPython = Join-Path $PSScriptRoot $labelPython }
} else {
    $labelPython = Join-Path $PSScriptRoot '.runtime/label/Scripts/python.exe'
}
if (!(Test-Path -LiteralPath $labelPython -PathType Leaf)) {
    throw 'The LabelLens Python environment is missing. Run setup_windows.ps1 first.'
}
& $labelPython (Join-Path $PSScriptRoot 'runtime/launch.py') @args
exit $LASTEXITCODE
