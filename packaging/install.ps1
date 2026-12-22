# Installs Zizo Hub for the current user (no administrator rights): program folder, Start menu, desktop, and "Installed apps".
#   install.ps1                       install or update
#   install.ps1 -DataDir D:\MyHub     keep the data in a folder of your choice
#   install.ps1 -Uninstall            remove the program. Your data folder is never touched
param([string]$DataDir, [switch]$NoDesktop, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$name = 'Zizo Hub'
$target = Join-Path $env:LOCALAPPDATA 'Programs\ZizoHub'
$exe = Join-Path $target 'ZizoHub.exe'
$links = @((Join-Path ([Environment]::GetFolderPath('Programs')) "$name.lnk"), (Join-Path ([Environment]::GetFolderPath('Desktop')) "$name.lnk"))
$registry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ZizoHub'

# Ask the running copy to close, the same way the X button does. Never kill it.
$running = @(Get-Process -Name ZizoHub -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe })
foreach ($p in $running) { [void]$p.CloseMainWindow() }
foreach ($p in $running) { if (-not $p.WaitForExit(15000)) { throw "$name is still open. Close it and try again." } }
if (Get-Process -Name zizo-hub-mcp -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$target\*" }) {
    throw 'An AI editor is using the connector (zizo-hub-mcp.exe). Close the editor and try again.'
}
Set-Location $env:TEMP

if ($Uninstall) {
    foreach ($l in $links) { if (Test-Path $l) { Remove-Item $l } }
    if (Test-Path $registry) { Remove-Item $registry }
    if (Test-Path $exe) { Remove-Item $target -Recurse -Force }
    Write-Output "$name was removed. Your data folder was not touched."
    return
}

if (-not (Test-Path (Join-Path $PSScriptRoot 'ZizoHub.exe'))) { throw 'ZizoHub.exe is not next to this script. Run packaging\build.ps1 first, then dist\ZizoHub\install.cmd.' }
if ($PSScriptRoot -ne $target) {
    # Copy beside the old version, then swap, so a failure half way leaves the old version working.
    $new = "$target.new"; $old = "$target.old"
    foreach ($d in $new, $old) { if (Test-Path $d) { Remove-Item $d -Recurse -Force } }
    Copy-Item $PSScriptRoot $new -Recurse
    if (Test-Path (Join-Path $target 'config.json')) { Copy-Item (Join-Path $target 'config.json') $new }
    if (Test-Path $target) { Rename-Item $target $old }
    Rename-Item $new $target
    if (Test-Path $old) { Remove-Item $old -Recurse -Force }
}
if ($DataDir) {
    $json = @{ data_dir = [IO.Path]::GetFullPath($DataDir) } | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $target 'config.json'), $json, (New-Object Text.UTF8Encoding $false))
}

# A shortcut carries the same application id as the window, so Windows shows them as one app on the taskbar.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class ZizoShortcut {
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink {}
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
    interface IShellLinkW {
        void GetPath(IntPtr f, int n, IntPtr d, uint o); void GetIDList(out IntPtr p); void SetIDList(IntPtr p);
        void GetDescription(IntPtr s, int n); void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string s);
        void GetWorkingDirectory(IntPtr s, int n); void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string s);
        void GetArguments(IntPtr s, int n); void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string s);
        void GetHotkey(out short h); void SetHotkey(short h); void GetShowCmd(out int c); void SetShowCmd(int c);
        void GetIconLocation(IntPtr s, int n, out int i); void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string s, int i);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string s, uint r); void Resolve(IntPtr h, uint f);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string s);
    }
    [StructLayout(LayoutKind.Sequential, Pack = 4)] struct Key { public Guid Set; public uint Id; }
    [StructLayout(LayoutKind.Sequential)] struct Value { public ushort Type; public ushort R1, R2, R3; public IntPtr Data; public IntPtr More; }
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
    interface IPropertyStore { void GetCount(out uint c); void GetAt(uint i, out Key k); void GetValue(ref Key k, out Value v); void SetValue(ref Key k, ref Value v); void Commit(); }
    public static void Save(string file, string exe, string folder, string text, string id) {
        var link = (IShellLinkW)new ShellLink();
        link.SetPath(exe); link.SetWorkingDirectory(folder); link.SetDescription(text); link.SetIconLocation(exe, 0);
        var key = new Key { Set = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), Id = 5 };
        var value = new Value { Type = 31, Data = Marshal.StringToCoTaskMemUni(id) };
        try { var store = (IPropertyStore)link; store.SetValue(ref key, ref value); store.Commit(); }
        finally { Marshal.FreeCoTaskMem(value.Data); }
        ((IPersistFile)link).Save(file, true);
    }
}
'@
foreach ($l in $links) {
    if ($NoDesktop -and $l -eq $links[1]) { continue }
    [ZizoShortcut]::Save($l, $exe, $target, 'Zizo Hub', 'ZizoHub.Desktop')
}

$version = (Get-Item $exe).VersionInfo.ProductVersion
$size = [int]((Get-ChildItem $target -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
if (-not (Test-Path $registry)) { [void](New-Item $registry) }
@{ DisplayName = $name; DisplayVersion = $version; Publisher = 'Zizo Hub contributors'; DisplayIcon = $exe; InstallLocation = $target
   UninstallString = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$target\install.ps1`" -Uninstall" }.GetEnumerator() | ForEach-Object { Set-ItemProperty $registry $_.Key $_.Value }
@{ EstimatedSize = $size; NoModify = 1; NoRepair = 1 }.GetEnumerator() | ForEach-Object { Set-ItemProperty $registry $_.Key $_.Value -Type DWord }
Write-Output "$name $version is installed. Open it from the Start menu or the desktop."
