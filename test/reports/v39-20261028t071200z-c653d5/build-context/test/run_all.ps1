[CmdletBinding()]
param(
  [ValidateSet('all','backend','unit','integration','functional','edge','browser','system','regression','checks')]
  [string]$Category = 'all',
  [string]$Case = '',
  [string]$Python = 'python',
  [switch]$ApproveLive,
  [string]$LiveEnvFile = ''
)
$ErrorActionPreference = 'Stop'
$arguments = @((Join-Path $PSScriptRoot 'helpers/run_suite.py'), '--category', $Category)
if ($Case) { $arguments += @('--case', $Case) }
if ($ApproveLive) { $arguments += '--approve-live' }
if ($LiveEnvFile) { $arguments += @('--live-env-file', $LiveEnvFile) }
& $Python @arguments
exit $LASTEXITCODE
