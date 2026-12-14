Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$proc = Get-Process | Where-Object { $_.Path -like "*WE-Gaming-2.6.14.exe" } | Select-Object -First 1
$main = $proc.MainWindowHandle
$el = [System.Windows.Automation.AutomationElement]::FromHandle($main)
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Button)
$btns = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants,$cond)
$names = @($btns | ForEach-Object { $_.Current.Name })
$names | Out-File -Encoding utf8 "D:\WeGaming 4\_btns.txt"
Write-Output ("count=" + $btns.Count)
