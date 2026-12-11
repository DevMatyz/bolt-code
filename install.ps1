# Installs the `bolt` command on Windows by adding this repository's bin folder to your user PATH.
# Run from PowerShell:   powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$bin = Join-Path $PSScriptRoot "bin"

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
if (-not $py) {
    Write-Host "bolt needs Python 3.8+. Install it from https://www.python.org/downloads/ (tick 'Add to PATH')."
    exit 1
}

# A C compiler: clang, gcc or zig. The simplest is zig, installed with pip (about 50 MB, no admin rights).
$hasCC = (Get-Command clang -ErrorAction SilentlyContinue) -or (Get-Command gcc -ErrorAction SilentlyContinue) -or
         (Get-Command zig -ErrorAction SilentlyContinue)
if (-not $hasCC) {
    & $py.Source -c "import ziglang" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "No C compiler found. Installing zig (a self-contained C compiler) with pip..."
        & $py.Source -m pip install --user ziglang
    }
}

$path = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $path) { $path = "" }
if (($path -split ";") -notcontains $bin) {
    [Environment]::SetEnvironmentVariable("Path", ($path.TrimEnd(";") + ";" + $bin).TrimStart(";"), "User")
    Write-Host "Added $bin to your PATH. Open a new terminal to use it."
}
Write-Host "installed: $bin\bolt.cmd"
Write-Host "try:  bolt run examples\hello.bt"
