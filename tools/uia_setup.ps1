param([switch]$InvokeX)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::RootElement
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'Setup - WE Gaming 2.6.8')
$win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if (-not $win) { throw 'setup window not found in UI Automation' }
"window=$($win.Current.BoundingRectangle)"
$all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
foreach ($e in $all) {
  $c = $e.Current
  "name=[$($c.Name)] type=$($c.ControlType.ProgrammaticName) rect=$($c.BoundingRectangle) enabled=$($c.IsEnabled) offscreen=$($c.IsOffscreen)"
}
if ($InvokeX) {
  $btn = $all | Where-Object { $_.Current.Name -eq 'X' -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' } | Select-Object -First 1
  if (-not $btn) { throw 'X button not found' }
  $p = $btn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
  $p.Invoke()
  Start-Sleep -Seconds 2
  $still = Get-Process | Where-Object { $_.ProcessName -like 'WE-Gaming-Setup-TEST*' }
  if ($still) { 'STILL RUNNING' } else { 'CLOSED' }
}
