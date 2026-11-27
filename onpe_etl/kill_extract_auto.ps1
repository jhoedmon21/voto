Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*extract_auto*' } |
  ForEach-Object {
    Write-Output ("PID=" + $_.ProcessId)
    Stop-Process -Id $_.ProcessId -Force
    Write-Output ("KILLED " + $_.ProcessId)
  }