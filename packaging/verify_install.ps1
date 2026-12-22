# Shows how TURBEX is registered in Windows after running Setup.exe.
$id = '{6E0C2B7A-5D7E-4C1B-9A4F-7B7C1D2E9A10}_is1'
$keys = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\$id", "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\$id"
$entry = Get-ItemProperty $keys -ErrorAction SilentlyContinue | Select-Object -First 1
if ($entry) {
    Write-Host "Installed apps entry : $($entry.DisplayName) $($entry.DisplayVersion) by $($entry.Publisher)"
    Write-Host "Install folder       : $($entry.InstallLocation)"
    Write-Host "Uninstaller          : $($entry.UninstallString)"
} else { Write-Host "Installed apps entry : NOT FOUND (installer cancelled?)" }
$start = Get-StartApps | Where-Object Name -like 'TURBEX*'
Write-Host "Start menu           : $(if ($start) { "$($start.Name) [$($start.AppID)]" } else { 'NOT FOUND' })"
$lang = (Get-ItemProperty 'HKCU:\Software\TURBEX' -ErrorAction SilentlyContinue).Language
Write-Host "Installer language   : $lang"
$path = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\TURBEX.exe', 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\TURBEX.exe' -ErrorAction SilentlyContinue | Select-Object -First 1).'(default)'
Write-Host "Win+R 'turbex'       : $path"
Write-Host "Running now          : $([bool](Get-Process TURBEX -ErrorAction SilentlyContinue))"
