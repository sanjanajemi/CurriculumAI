[CmdletBinding()]
param(
  [ValidateSet('all','backend','unit','integration','functional','edge','browser','system','regression','checks')]
  [string]$Category = 'all',
  [ValidateSet('all','thesis')]
  [string]$Scope = 'all',
  [string]$Case = '',
  [string]$Python = 'python',
  [switch]$ApproveLive,
  [string]$LiveEnvFile = '',
  [string]$ResumeBudget = ''
)
$ErrorActionPreference = 'Stop'
$arguments = @((Join-Path $PSScriptRoot 'helpers/run_suite.py'), '--category', $Category, '--scope', $Scope)
if ($Case) { $arguments += @('--case', $Case) }
if ($ApproveLive) { $arguments += '--approve-live' }
if ($LiveEnvFile) { $arguments += @('--live-env-file', $LiveEnvFile) }
if ($ResumeBudget) { $arguments += @('--resume-budget', $ResumeBudget) }
& $Python @arguments
exit $LASTEXITCODE
