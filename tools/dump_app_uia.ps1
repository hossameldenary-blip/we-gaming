param([string]$Proc = 'WE-Gaming-2.6.8', [int]$Max = 120)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::RootElement
$procIds = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
if (-not $procIds) { throw "process not found: $Proc" }
$cond = New-Object System.Windows.Automation.PropertyCondition(
  [System.Windows.Automation.AutomationElement]::ProcessIdProperty, $procIds[0])
$windows = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)
Write-Output ("windows: {0}" -f $windows.Count)
foreach ($win in $windows) {
  Write-Output ("WINDOW name='{0}' class='{1}' hwnd={2}" -f $win.Current.Name, $win.Current.ClassName, $win.Current.NativeWindowHandle)
  try {
    $all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  } catch {
    Write-Output ("  UIA descend failed: {0}" -f $_.Exception.Message)
    continue
  }
  Write-Output ("  descendants: {0}" -f $all.Count)
  $i = 0
  foreach ($el in $all) {
    if ($i -ge $Max) { break }
    $c = $el.Current
    if ($c.Name -or $c.ControlType.ProgrammaticName -match 'Button|Edit|Text|List|Table|Menu') {
      Write-Output ("  [{0}] {1} | name='{2}' | id='{3}' | rect={4}" -f $i, $c.ControlType.ProgrammaticName, $c.Name, $c.AutomationId, $c.BoundingRectangle)
    }
    $i++
  }
}
