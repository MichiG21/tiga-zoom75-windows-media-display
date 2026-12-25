$taskName = "TIGA Windows Media Display"

# Ask the BLE uploader to finish any upload, disconnect and exit, then fall back to the
# old force-kill (docs/design/CLEAN_STOP.md). The logic is in tiga_supervisor_common.ps1
# so tests/test_supervisor_retry.ps1 can run it against dummy processes.
$Logs = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$SupervisorLog = Join-Path $Logs "startup_supervisor.log"
. (Join-Path $PSScriptRoot "tiga_supervisor_common.ps1")

[void](Invoke-StackStop `
    -StreamPath (Join-Path $PSScriptRoot "extracted\session_01_bulk_stream.bin") `
    -GetUploaderProcessIds { Get-UploaderProcessIds } `
    -HaltFile (Join-Path $Logs "uploader_halted.json") `
    -StopTask { Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue } `
    -ForceKillAll { Stop-ProcessesMatching "tiga_startup_supervisor|tiga_windows_nowplaying_v2.py|tiga_bar.py|tiga_stream_watch_flow" })
Write-Host "TIGA stack stopped."
