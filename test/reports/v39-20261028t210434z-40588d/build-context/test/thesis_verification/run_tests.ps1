[CmdletBinding()]
param(
  [ValidateSet('all','backend','unit','integration','functional','edge','browser','system','checks')]
  [string]$Category = 'all',
  [string]$Case = '',
  [string]$Python = 'python',
  [switch]$ApproveLive,
  [string]$LiveEnvFile = '',
  [string]$ResumeBudget = ''
)
# The common runner owns isolation/reporting; actual thesis assertions live here.
& (Join-Path $PSScriptRoot '..\run_all.ps1') @PSBoundParameters -Scope thesis
exit $LASTEXITCODE
