# Build the wheel, install it into a fresh venv, and exercise the installed entry points.
# Usage: pwsh scripts/smoke_wheel.ps1   (Windows PowerShell 5.1 works too)
$ErrorActionPreference = 'Continue'
$work = Join-Path ([IO.Path]::GetTempPath()) ("dataown-smoke-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory $work | Out-Null
cmd /c "uv build --wheel -o `"$work`" > `"$work\build.log`" 2>&1"
$wheel = (Get-ChildItem "$work\*.whl").FullName
cmd /c "uv venv `"$work\venv`" -q > nul 2>&1"
cmd /c "uv pip install -q --python `"$work\venv\Scripts\python.exe`" `"$wheel`" > `"$work\install.log`" 2>&1"
$py = "$work\venv\Scripts\python.exe"
$exe = "$work\venv\Scripts\dataown.exe"

"version:        " + (cmd /c "`"$exe`" --version 2>&1")
$names = cmd /c "`"$py`" -c `"import zipfile,sys; print(sorted(n.rsplit('/',1)[-1] for n in zipfile.ZipFile(sys.argv[1]).namelist() if n.endswith(('LICENSE','NOTICE'))))`" `"$wheel`" 2>&1"
"license files:  $names"

$data = "$work\data"; New-Item -ItemType Directory $data | Out-Null
Set-Content "$data\t.csv" "id,amount`n1,10`n2,20`n3,30"
$json = cmd /c "`"$exe`" analyze `"$data`" --output-root `"$work`" --json 2>&1" | Out-String
$run = ($json | ConvertFrom-Json)
"analyze:        status=$($run.status) findings=$($run.findings)"
"verify:         " + ((cmd /c "`"$exe`" verify `"$($run.run_dir)`" --json 2>&1" | Out-String | ConvertFrom-Json).ok)
"approve (pipe): " + (cmd /c "echo ABCDEF | `"$exe`" approve `"$($run.run_dir)`" act:0000000000000000 2>&1")
"mcp --help:     " + ((cmd /c "`"$exe`" mcp --help 2>&1" | Select-String 'root' | Select-Object -First 1).Line.Trim())
