# Runs inside Windows Sandbox (no network). Writes everything to the mapped output folder.
$ErrorActionPreference = "Continue"
$dist = "C:\Users\WDAGUtilityAccount\Desktop\dist"
$out = "C:\Users\WDAGUtilityAccount\Desktop\out"
$log = Join-Path $out "sandbox_run.log"
"start $(Get-Date -Format o)" | Out-File $log
"network adapters up: $((Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up' | Measure-Object).Count)" | Out-File $log -Append
$work = "C:\Users\WDAGUtilityAccount\spike_out"
foreach ($run in 1, 2) {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process -FilePath "$dist\spike_worker.exe" -ArgumentList "$dist\input_10s.wav", "$work$run" `
        -RedirectStandardOutput "$out\stdout_run$run.txt" -RedirectStandardError "$out\stderr_run$run.txt" `
        -Wait -PassThru -NoNewWindow
    $sw.Stop()
    "run $run exit=$($p.ExitCode) wall_sec=$([math]::Round($sw.Elapsed.TotalSeconds, 2))" | Out-File $log -Append
    if (Test-Path "$work$run\spike_result.json") { Copy-Item "$work$run\spike_result.json" "$out\spike_result_run$run.json" }
    if (Test-Path "$work$run\guitar.wav") { (Get-Item "$work$run\guitar.wav").Length | Out-File $log -Append }
}
"done $(Get-Date -Format o)" | Out-File $log -Append
"ok" | Out-File (Join-Path $out "DONE.txt")
