$ErrorActionPreference = 'Stop'
$bat = Join-Path $PSScriptRoot 'AnyFile.bat'
try {
    # Launch the signed cmd.exe elevated, not the .bat itself. This avoids a
    # second "Open File - Security Warning" for the batch file.
    Start-Process -FilePath $env:ComSpec `
        -ArgumentList '/c', ('"' + $bat + '"') `
        -Verb RunAs
} catch {
    Write-Error $_
    exit 1
}
