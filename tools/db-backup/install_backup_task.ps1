#requires -Version 5.1
<#
يسجّل مهمة يومية لتشغيل backup_db.py (أو WE-Gaming-Backup.exe لو موجود).
يعمل بحساب المستخدم الحالي فقط عندما يكون مسجلًا للدخول، ولا يحتاج صلاحيات مدير
في الحالة العادية. للتشغيل اليدوي: powershell -ExecutionPolicy Bypass -File install_backup_task.ps1 -RunNow
#>
param(
    [string]$At = "03:00",
    [string]$DbPath = "",
    [string]$BackupDir = "",
    [int]$Keep = 0,
    [switch]$RunNow,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$taskName = "WE Gaming - Daily Backup"
$here = Split-Path -Parent $PSCommandPath

if ($Uninstall) {
    try {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        Write-Host "تم حذف المهمة: $taskName"
    } catch {
        Write-Host "المهمة غير موجودة أصلًا: $taskName"
    }
    return
}

try {
    $runAt = [datetime]::ParseExact($At, "HH:mm", [cultureinfo]::InvariantCulture)
} catch {
    throw "وقت غير صالح: $At — استخدم HH:mm مثل 03:00"
}

$settingsPath = Join-Path $here "backup_settings.json"
if ($DbPath -or $BackupDir -or $Keep -gt 0) {
    $settings = @{}
    if (Test-Path -LiteralPath $settingsPath) {
        $loaded = Get-Content -LiteralPath $settingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($property in $loaded.PSObject.Properties) {
            $settings[$property.Name] = $property.Value
        }
    }
    if ($DbPath) { $settings["db_path"] = $DbPath }
    if ($BackupDir) { $settings["backup_dir"] = $BackupDir }
    if ($Keep -gt 0) { $settings["keep_backups"] = $Keep }
    $settings | ConvertTo-Json | Set-Content -LiteralPath $settingsPath -Encoding UTF8
    Write-Host "تم حفظ الإعدادات: $settingsPath"
}

$exePath = Join-Path $here "WE-Gaming-Backup.exe"
$scriptPath = Join-Path $here "backup_db.py"
if (Test-Path -LiteralPath $exePath) {
    $program = $exePath
    $arguments = ""
} elseif (Test-Path -LiteralPath $scriptPath) {
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "python.exe غير موجود. ضع WE-Gaming-Backup.exe بجوار هذا السكربت أو ثبّت Python."
    }
    $program = $python.Source
    $arguments = "`"$scriptPath`""
} else {
    throw "لم أجد WE-Gaming-Backup.exe ولا backup_db.py بجوار هذا السكربت."
}

if ((Test-Path -LiteralPath $settingsPath) -and $arguments) {
    $arguments = "$arguments --settings `"$settingsPath`""
} elseif (Test-Path -LiteralPath $settingsPath) {
    $arguments = "--settings `"$settingsPath`""
}

$action = New-ScheduledTaskAction -Execute $program -Argument $arguments -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -Daily -At $runAt
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$taskSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)

try {
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
        -Principal $principal -Settings $taskSettings -Force `
        -Description "نسخة احتياطية يومية لقاعدة بيانات WE Gaming" | Out-Null
    Write-Host "تم تسجيل المهمة: $taskName كل يوم الساعة $($runAt.ToString('HH:mm'))"
} catch {
    Write-Host "تعذر التسجيل التلقائي. جرّب الأمر التالي في نافذة مسؤول:" -ForegroundColor Yellow
    $fallback = 'schtasks /Create /TN "{0}" /SC DAILY /ST {1} /TR "\"{2}\" {3}" /F' -f $taskName, $runAt.ToString('HH:mm'), $program, $arguments
    Write-Host $fallback
    throw
}

if ($RunNow) {
    Start-ScheduledTask -TaskName $taskName
    Start-Sleep -Seconds 5
    Get-ScheduledTaskInfo -TaskName $taskName | Select-Object LastRunTime, LastTaskResult | Format-List
}

Write-Host "النسخ تُحفظ في: %USERPROFILE%\WE-Gaming-Backups\daily (أو backup_dir في الإعدادات)"
Write-Host "السجل: backup.log داخل نفس المجلد"
