[CmdletBinding()]
param(
    [string]$Python = 'python'
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$entryPoint = Join-Path $root 'src\app.py'
$distribution = Join-Path $root 'dist'
$icon = Join-Path $root 'src\ssh-connect.ico'
$fonts = Join-Path $root 'src\fonts'
$translations = Join-Path $root 'src\en.json'
$guide = Join-Path $root 'guide'
$exeName = 'SSHWorkflow.exe'
$destination = Join-Path $distribution $exeName

$buildName = 'sshcs-build-' + [guid]::NewGuid().ToString('N')
$tempRoot = Get-Item -LiteralPath ([IO.Path]::GetTempPath())
$buildRoot = New-Item -ItemType Directory -Path (Join-Path $tempRoot.FullName $buildName)
$candidate = $null
try {
    $options = @(
        '--noconfirm', '--onefile', '--windowed', '--noupx',
        '--name', 'SSHWorkflow',
        '--icon', $icon, '--add-data', ($icon + ':.'),
        '--add-data', ($fonts + ':fonts'),
        '--add-data', ($translations + ':.'),
        '--add-data', ((Join-Path $guide 'sv.md') + ':guide'),
        '--add-data', ((Join-Path $guide 'en.md') + ':guide'),
        '--add-data', ((Join-Path $guide 'images\*.png') + ':guide/images'),
        '--distpath', (Join-Path $buildRoot.FullName 'output'),
        '--workpath', (Join-Path $buildRoot.FullName 'work'),
        '--specpath', $buildRoot.FullName,
        $entryPoint
    )
    & $Python -m PyInstaller @options
    if ($LASTEXITCODE -ne 0) {
        throw 'PyInstaller failed. Install the build version from README.md and try again.'
    }

    $output = Get-Item -LiteralPath (Join-Path $buildRoot.FullName ('output\' + $exeName))
    if ($output.Length -eq 0) {
        throw 'PyInstaller produced an empty executable.'
    }
    if (-not (Test-Path -LiteralPath $distribution)) {
        New-Item -ItemType Directory -Path $distribution | Out-Null
    }
    $distributionItem = Get-Item -LiteralPath $distribution
    if (-not $distributionItem.PSIsContainer -or ($distributionItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'dist must be a regular directory in this project.'
    }
    $candidate = Join-Path $distribution ('.' + $buildName + '.tmp')
    Copy-Item -LiteralPath $output.FullName -Destination $candidate

    if (Test-Path -LiteralPath $destination) {
        $current = Get-Item -LiteralPath $destination
        if ($current.PSIsContainer -or ($current.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The output must be a regular file.'
        }
        try {
            [IO.File]::Replace($candidate, $destination, [NullString]::Value)
        }
        catch [IO.IOException] {
            throw "Could not replace $destination. Close the app if it is running, then retry. $($_.Exception.Message)"
        }
    }
    else {
        [IO.File]::Move($candidate, $destination)
    }

    Write-Output $destination
}
finally {
    if ($candidate -and (Test-Path -LiteralPath $candidate)) {
        Remove-Item -LiteralPath $candidate
    }
    $resolved = Get-Item -LiteralPath $buildRoot.FullName
    if ($resolved.Name -eq $buildName -and $resolved.Parent.FullName -eq $tempRoot.FullName -and
        -not ($resolved.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        Remove-Item -LiteralPath $resolved.FullName -Recurse
    }
}
