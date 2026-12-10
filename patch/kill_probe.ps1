Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*run_glass*' } | ForEach-Object {
    Write-Output ("killing " + $_.ProcessId)
    Stop-Process -Id $_.ProcessId -Force
}
Write-Output "done"
