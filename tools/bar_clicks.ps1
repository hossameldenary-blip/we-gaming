param([string]$Proc = 'WE-Gaming-2.6.14')
$ErrorActionPreference = 'Stop'
$log = 'D:/WeGaming 4/release/bar-clicks.txt'
Remove-Item $log -ErrorAction SilentlyContinue
function W($m) { Add-Content -Path $log -Value $m -Encoding UTF8 }

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$root = [System.Windows.Automation.AutomationElement]::RootElement
$procObj = Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | Select-Object -First 1
if (-not $procObj) { throw "process $Proc not found" }
$pidValue = $procObj.Id
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, $pidValue)
$sidebarId = 'QApplication.MainWindow.GlassHolder.GlassRoot.GlassCard.QWidget.Sidebar'

function Get-Main {
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)) {
    try {
      $condId = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty, $sidebarId)
      $hit = $w.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condId)
      if ($hit) { return $w }
    } catch { }
  }
  return $null
}

function Get-Others($mainHandle) {
  $names = @()
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)) {
    try {
      if ($w.Current.NativeWindowHandle -eq $mainHandle) { continue }
      $names += ('[' + $w.Current.Name + ']')
    } catch { }
  }
  return $names
}

function Close-Others($mainHandle) {
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)) {
    try {
      if ($w.Current.NativeWindowHandle -eq $mainHandle) { continue }
      $p = $null
      if ($w.TryGetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern, [ref]$p)) { $p.Close() }
    } catch { }
  }
}

function Find-All($main, $suffix) {
  try {
    $all = $main.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    return @($all | Where-Object { $_.Current.AutomationId -like "*$suffix" })
  } catch {
    return @()
  }
}

for ($k = 0; $k -lt 5; $k++) {
  $clicked = $false
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)) {
    try {
      $desc = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
      $btns = @($desc | Where-Object { $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' })
      if ($btns.Count -eq 0) { continue }
      $inv = $null
      if ($btns[$btns.Count - 1].TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
        $inv.Invoke()
        $clicked = $true
        break
      }
    } catch { }
  }
  if (-not $clicked) { break }
  Start-Sleep -Milliseconds 1600
}

$main = Get-Main
if (-not $main) { throw 'main window not found' }
$handle = $main.Current.NativeWindowHandle

$texts = @(
  @{ Label = 'page title'; Id = 'TopBarTitle' },
  @{ Label = 'user chip'; Id = 'TopChip' },
  @{ Label = 'clock'; Id = 'ClockLabel' },
  @{ Label = 'stamp'; Id = 'PageHint' }
)
foreach ($t in $texts) {
  $found = Find-All $main $t.Id
  if (-not $found -or $found.Count -eq 0) { W ("{0}: MISSING" -f $t.Label); continue }
  W ("{0}: '{1}' onscreen={2}" -f $t.Label, $found[0].Current.Name, (-not $found[0].Current.IsOffscreen))
}

$buttons = @(
  @{ Label = 'سلفة'; Id = 'QuickEmployeeAdvance' },
  @{ Label = 'سحب صنف'; Id = 'QuickProductWithdrawal' },
  @{ Label = 'تسجيل الخروج'; Id = 'LogoutButton' }
)
$disabled = @()
foreach ($b in $buttons) {
  $found = Find-All $main $b.Id
  if (-not $found -or $found.Count -eq 0) { W ("{0}: MISSING" -f $b.Label); continue }
  try {
    $inv = $null
    if (-not $found[0].TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) { W ("{0}: no invoke" -f $b.Label); continue }
    $inv.Invoke()
  } catch {
    W ("{0}: invoke error {1}" -f $b.Label, $_.Exception.Message); continue
  }
  Start-Sleep -Milliseconds 2000
  $after = Get-Others $handle
  if ($after.Count -gt 0) { W ("{0}: opened {1}" -f $b.Label, ($after -join ' ')) }
  else { W ("{0}: clicked, no window opened" -f $b.Label) }
  Close-Others $handle
  Start-Sleep -Milliseconds 1200
}

$tools = Find-All $main 'PremiumToolbarButton'
W ("tools: {0}" -f $tools.Count)
$i = 0
foreach ($tool in $tools) {
  $i++
  $name = ''
  try { $name = $tool.Current.Name } catch { }
  try {
    $inv = $null
    if (-not $tool.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) { W ("tool {0} '{1}': no invoke" -f $i, $name); continue }
    $inv.Invoke()
  } catch {
    W ("tool {0} '{1}': invoke error" -f $i, $name); continue
  }
  Start-Sleep -Milliseconds 1700
  $after = Get-Others $handle
  if ($after.Count -gt 0) { W ("tool {0} '{1}': opened {2}" -f $i, $name, ($after -join ' ')) }
  else { W ("tool {0} '{1}': clicked, no window opened" -f $i, $name) }
  Close-Others $handle
  Start-Sleep -Milliseconds 1100
}
W 'done'
