[CmdletBinding()]
param(
  [ValidateSet('all','backend','unit','integration','functional','edge','browser','system','regression','checks')]
  [string]$Category = 'all',
  [string]$Case = '',
  [switch]$FullRegression,
  [switch]$ApproveLive,
  [switch]$CheckLiveStartup,
  [string]$LiveEnvFile = '',
  [switch]$Detailed
)
$ErrorActionPreference = 'Stop'
$testRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$runId = 'docker-thesis-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ').ToLowerInvariant() + '-' + [Guid]::NewGuid().ToString('N').Substring(0,6)
$projectId = 'cai-thesis-' + [Guid]::NewGuid().ToString('N').Substring(0,12)
if ($projectId -notmatch '^cai-thesis-[a-f0-9]{12}$') { throw 'Unsafe test project identity.' }
$previousRunId = $env:THESIS_RUN_ID
$env:THESIS_RUN_ID = $runId
$composeArgs = @('compose','--project-directory',$testRoot,'--env-file',(Join-Path $testRoot 'fixtures\empty.env'),'-f',(Join-Path $testRoot 'compose.docker.yaml'),'-p',$projectId)
$started = $false
$testExitCode = 1
$reportDirectory = Join-Path $testRoot ('reports\' + $runId)
New-Item -ItemType Directory -Path $reportDirectory -Force -ErrorAction Stop | Out-Null
$consoleLog = Join-Path $reportDirectory 'docker-output.log'
$failureMessage = $null

function Invoke-VerificationDocker {
  param([string[]]$DockerArguments, [string]$LogPath = $consoleLog)
  # PowerShell 5.1 treats redirected native stderr as ErrorRecords. Docker also
  # uses stderr for successful progress; retain everything and check its exit code.
  $script:dockerCommandExitCode = $null
  & {
    $ErrorActionPreference = 'Continue'
    & docker @DockerArguments 2>&1
    $script:dockerCommandExitCode = $LASTEXITCODE
  } | ForEach-Object { $_.ToString() } | Tee-Object -FilePath $LogPath -Append | ForEach-Object {
    if ($Detailed) { Write-Host $_ }
  }
  if ($null -eq $script:dockerCommandExitCode) { throw 'Docker did not return an exit code.' }
  return [int]$script:dockerCommandExitCode
}

try {
  if ($ApproveLive -and $CheckLiveStartup) { throw 'Choose either offline startup verification or paid execution.' }
  if ($ApproveLive) {
    if (-not $LiveEnvFile) { throw 'Live tests need an explicitly supplied private environment file.' }
    $privatePath = (Resolve-Path -LiteralPath $LiveEnvFile -ErrorAction Stop).Path
    $composeArgs[4] = $privatePath
    $composeArgs += @('-f',(Join-Path $testRoot 'compose.docker.live.yaml'))
    if ($Detailed) { Write-Host 'Explicit live mode: paid requests allowed only within the existing test budget; SDK retries are zero.' }
  }
  $dockerCode = Invoke-VerificationDocker -DockerArguments @('info','--format','{{.ServerVersion}}')
  if ($dockerCode -ne 0) { throw 'Start Docker Desktop with Linux containers first.' }
  $dockerCode = Invoke-VerificationDocker -DockerArguments ($composeArgs + @('config','--quiet'))
  if ($dockerCode -ne 0) { throw 'Test Compose configuration is invalid.' }
  $dockerCode = Invoke-VerificationDocker -DockerArguments ($composeArgs + @('build','verifier')) -LogPath (Join-Path $reportDirectory 'image-build.log')
  if ($dockerCode -ne 0) { throw 'The test image build failed.' }
  $started = $true
  $dockerCode = Invoke-VerificationDocker -DockerArguments ($composeArgs + @('up','-d','--wait','--wait-timeout','120','db'))
  if ($dockerCode -ne 0) { throw 'The disposable database did not become healthy.' }
  $scope = if ($FullRegression) { 'all' } else { 'thesis' }
  $runnerArgs = @('run','--rm','--no-deps','verifier','--scope',$scope,'--category',$Category)
  if ($Case) { $runnerArgs += @('--case',$Case) }
  if ($ApproveLive) { $runnerArgs += '--approve-live' }
  if ($CheckLiveStartup) { $runnerArgs += '--check-live-startup' }
  $testExitCode = Invoke-VerificationDocker -DockerArguments ($composeArgs + $runnerArgs)
} catch {
  $failureMessage = $_.Exception.Message
  $testExitCode = 1
  $_ | Out-String | Add-Content -LiteralPath $consoleLog
} finally {
  if ($started) {
    # The guarded unique test project owns only tmpfs database containers; no app volumes.
    try {
      $dockerCode = Invoke-VerificationDocker -DockerArguments ($composeArgs + @('down','--remove-orphans'))
      if ($dockerCode -ne 0) { throw "Cleanup needs review for $projectId." }
    } catch {
      $testExitCode = 1
      $failureMessage = $_.Exception.Message
      $_ | Out-String | Add-Content -LiteralPath $consoleLog
    }
  }
  $env:THESIS_RUN_ID = $previousRunId
}

# Display actual selected-case results, omitting unrelated NOT_EXECUTED cases.
# Detailed setup/test output remains in the report directory even in concise mode.
$summaryPath = Join-Path $reportDirectory 'results\summary.json'
$label = if ($CheckLiveStartup) { 'OFFLINE STARTUP' } else { $Category.ToUpperInvariant() }
if (Test-Path -LiteralPath $summaryPath) {
  try {
    $summary = Get-Content -LiteralPath $summaryPath -Raw | ConvertFrom-Json
    if ($summary.run_id -ne $runId) { throw 'Result identity does not match this invocation.' }
    $categoryNames = @{unit='unit_test';integration='integration_test';functional='functional_test';edge='edge_case_test';browser='browser_test';system='system_test'}
    $selectedCases = @($summary.cases | Where-Object {
      if ($Case) { $_.id -eq $Case }
      elseif ($Category -eq 'all') { $true }
      elseif ($Category -eq 'backend') { $_.checks.Count -gt 0 }
      elseif ($categoryNames.ContainsKey($Category)) { $_.category -eq $categoryNames[$Category] }
      else { $false }
    })
    if ($selectedCases.Count -gt 0 -and -not $CheckLiveStartup) {
      $passed = @($selectedCases | Where-Object status -eq 'PASS').Count
      $failed = @($selectedCases | Where-Object status -eq 'FAIL').Count
      $resultLine = "${label}: $passed passed, $failed failed"
      foreach ($status in @('SKIP','BLOCKED','NOT_EXECUTED')) {
        $statusCount = @($selectedCases | Where-Object status -eq $status).Count
        if ($statusCount) { $resultLine += ", $statusCount $($status.ToLowerInvariant().Replace('_',' '))" }
      }
    } else {
      $resultLine = "${label}: execution completed"
    }
  } catch {
    $testExitCode = 1
    $failureMessage = $_.Exception.Message
    $resultLine = "${label}: ERROR reading this run's results"
  }
} else {
  $testExitCode = 1
  $resultLine = "${label}: ERROR; tests did not complete"
}
if ($testExitCode -ne 0) {
  $resultLine += "; RUN FAILED"
  if ($failureMessage) { $resultLine += " ($failureMessage)" }
  $resultLine += "; logs: $reportDirectory"
}
Write-Host $resultLine
if ($Detailed) { Write-Host "Evidence: $reportDirectory" }
exit $testExitCode
