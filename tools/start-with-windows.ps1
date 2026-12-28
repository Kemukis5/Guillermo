# Makes Jarvis start, minimized, when the user signs in to Windows. To undo it, delete Jarvis.lnk from the Startup folder.
$folder = Split-Path $PSScriptRoot
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Jarvis.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = Join-Path $folder 'Start Jarvis.bat'
$s.WorkingDirectory = $folder
$s.WindowStyle = 7
$s.IconLocation = "$env:SystemRoot\System32\SndVolSSO.dll,0"
$s.Save()
Get-Item $link | Select-Object FullName, Length
