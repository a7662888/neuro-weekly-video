param(
    [Parameter(Mandatory=$true)][string]$EncryptedFile,
    [Parameter(Mandatory=$true)][string]$ExpectedSha256
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $EncryptedFile).ProviderPath
if ($ExpectedSha256 -notmatch '^[0-9A-Fa-f]{64}$' -or
    (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne $ExpectedSha256) {
    throw 'SHA256 differs from the GitHub Actions run summary. Do not decrypt.'
}
if ($PSVersionTable.PSEdition -eq 'Desktop') {
    Add-Type -AssemblyName System.Security
} else {
    Add-Type -AssemblyName System.Security.Cryptography.Pkcs
}
$cms = New-Object System.Security.Cryptography.Pkcs.EnvelopedCms
$cms.Decode([IO.File]::ReadAllBytes($source))
$cms.Decrypt()
$target = Join-Path (Split-Path -LiteralPath $source) ('NeuroFrontier-review-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $target | Out-Null
$tar = Join-Path $target 'review.tar'
[IO.File]::WriteAllBytes($tar, $cms.ContentInfo.Content)
tar.exe -xf $tar -C $target
if ($LASTEXITCODE -ne 0) { throw 'Archive extraction failed.' }
Remove-Item -LiteralPath $tar
Get-Item -LiteralPath $target
