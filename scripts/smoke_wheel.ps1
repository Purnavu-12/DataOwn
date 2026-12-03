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
$names = cmd /c "`"$py`" -c `"import zipfile,sys; print(sorted(n.rsplit('/',1)[-1] for n in zipfile.ZipFile(sys.argv[1]).namelist() if n.endswith(('LICENSE','NOTICE','app.js','app.css','index.html'))))`" `"$wheel`" 2>&1"
"shipped files:  $names"

$data = "$work\data"; New-Item -ItemType Directory $data | Out-Null
Set-Content "$data\t.csv" "id,amount`n1,10`n2,20`n3,30"
$json = cmd /c "`"$exe`" analyze `"$data`" --output-root `"$work`" --json 2>&1" | Out-String
$run = ($json | ConvertFrom-Json)
"analyze:        status=$($run.status) findings=$($run.findings)"
"verify:         " + ((cmd /c "`"$exe`" verify `"$($run.run_dir)`" --json 2>&1" | Out-String | ConvertFrom-Json).ok)
"approve (pipe): " + (cmd /c "echo ABCDEF | `"$exe`" approve `"$($run.run_dir)`" act:0000000000000000 2>&1")
"mcp --help:     " + ((cmd /c "`"$exe`" mcp --help 2>&1" | Select-String 'root' | Select-Object -First 1).Line.Trim())

# The Studio as a separate process: start it, open the printed link, read the run list.
$out = "$work\studio.out"
$proc = Start-Process -FilePath $exe -ArgumentList @('studio', '--root', "`"$work`"") `
    -RedirectStandardOutput $out -RedirectStandardError "$work\studio.err" -PassThru -WindowStyle Hidden
$link = $null
for ($i = 0; $i -lt 50 -and -not $link; $i++) {
    Start-Sleep -Milliseconds 200
    if (Test-Path $out) { $m = Select-String -Path $out -Pattern '^Open: (\S+)' ; if ($m) { $link = $m.Matches[0].Groups[1].Value } }
}
try {
    $noToken = try { (Invoke-WebRequest "http://127.0.0.1:$(([uri]$link).Port)/api/runs" -UseBasicParsing).StatusCode } catch { $_.Exception.Response.StatusCode.value__ }
    $null = Invoke-WebRequest $link -SessionVariable s -UseBasicParsing
    $base = "http://127.0.0.1:$(([uri]$link).Port)"
    $runs = (Invoke-WebRequest "$base/api/runs" -WebSession $s -UseBasicParsing).Content | ConvertFrom-Json
    $page = (Invoke-WebRequest "$base/" -WebSession $s -UseBasicParsing).Content
    "studio:         no token -> $noToken; with link -> $($runs.runs.Count) run(s); page ok -> $($page -match 'DataOwn Studio')"
} finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
}
