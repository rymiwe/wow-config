<#
.SYNOPSIS
  Tests for scripts/checkpoint.ps1 logging and self-heal rebase after a rejected push.

.DESCRIPTION
  Each case builds throwaway git repos under a temp dir: a bare "origin" plus a
  "BLD" clone that holds this repo's scripts/checkpoint.ps1, and a second clone
  ("box") that pushes competing commits to origin. Nothing outside the temp dir
  is touched and no network remote is used.

  Cases:
    a  plain push succeeds
    b  push rejected, every local-only commit is an auto-checkpoint -> clean rebase, push once
    c  push rejected, a local-only commit is not an auto-checkpoint -> skip rebase
    d  push rejected, rebase hits a conflict -> git rebase --abort, commit stays local
    e  a rebase is already in progress -> log and exit, touch nothing
    f  -NoPush still commits locally and never pushes
    g  log rotation keeps the log bounded
  h  an earlier rejected checkpoint gets pushed on a later no-change run

  Exit code: 0 all passed, 1 otherwise.
#>
[CmdletBinding()]
param(
    [string]$CheckpointScript = (Join-Path $PSScriptRoot "checkpoint.ps1"),
    [string]$WorkRoot = (Join-Path ([IO.Path]::GetTempPath()) ("checkpoint-selfheal-" + [guid]::NewGuid().ToString("N").Substring(0, 8))),
    [switch]$KeepWork
)

$ErrorActionPreference = "Continue"
$PwshExe = (Get-Process -Id $PID).Path
$HookDir = Join-Path $WorkRoot "no-hooks"
New-Item -ItemType Directory -Force -Path $HookDir | Out-Null
$script:Results = @()

$WtfA = "_forever_/WTF/Account/RYMIWE/SavedVariables/ElvUI.lua"
$WtfB = "_forever_/WTF/Account/RYMIWE/91/Wesso-Back/SavedVariables/KeyKit.lua"

function Invoke-GitRepo {
    param([string]$Repo, [Parameter(ValueFromRemainingArguments = $true)][string[]]$GitArgs)
    $out = & git -C $Repo -c core.hooksPath=$HookDir -c user.name="Test User" -c user.email="test@example.invalid" -c commit.gpgsign=false -c init.defaultBranch=main @GitArgs 2>&1
    return ($out | ForEach-Object { "$_" }) -join "`n"
}

function Write-RepoFile([string]$Repo, [string]$Rel, [string]$Text) {
    $p = Join-Path $Repo $Rel
    New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null
    Set-Content -LiteralPath $p -Value $Text -NoNewline
}

function New-Fixture([string]$Name) {
    $base = Join-Path $WorkRoot $Name
    $origin = Join-Path $base "origin.git"
    $bld = Join-Path $base "bld"
    $box = Join-Path $base "box"
    New-Item -ItemType Directory -Force -Path $base | Out-Null
    Invoke-GitRepo $base init --bare -q $origin | Out-Null
    Invoke-GitRepo $base clone -q $origin $bld | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $bld "scripts") | Out-Null
    Copy-Item -LiteralPath $CheckpointScript -Destination (Join-Path $bld "scripts/checkpoint.ps1")
    Write-RepoFile $bld $WtfA "ElvUI = {`n  base`n}`n"
    Write-RepoFile $bld $WtfB "KeyKit = {`n  base`n}`n"
    Write-RepoFile $bld "tools/code.txt" "code base`n"
    Invoke-GitRepo $bld add -A | Out-Null
    Invoke-GitRepo $bld commit -q -m "seed" | Out-Null
    Invoke-GitRepo $bld push -q origin main | Out-Null
    Invoke-GitRepo $base clone -q $origin $box | Out-Null
    return [pscustomobject]@{ Base = $base; Origin = $origin; Bld = $bld; Box = $box }
}

function Invoke-Checkpoint($Fixture, [string[]]$ExtraArgs = @()) {
    $s = Join-Path $Fixture.Bld "scripts/checkpoint.ps1"
    $out = & $PwshExe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $s @ExtraArgs 2>&1
    $code = $LASTEXITCODE
    return [pscustomobject]@{ Output = (($out | ForEach-Object { "$_" }) -join "`n"); ExitCode = $code }
}

function Get-Log($Fixture) {
    $gd = Invoke-GitRepo $Fixture.Bld rev-parse --absolute-git-dir
    $p = Join-Path $gd "checkpoint.log"
    if (Test-Path -LiteralPath $p) { return (Get-Content -LiteralPath $p -Raw) }
    return ""
}

function Get-LogPath($Fixture) {
    return (Join-Path (Invoke-GitRepo $Fixture.Bld rev-parse --absolute-git-dir) "checkpoint.log")
}

function Sha([string]$Repo, [string]$Ref = "HEAD") { return (Invoke-GitRepo $Repo rev-parse --short $Ref).Trim() }

function Test-InProgress($Fixture) {
    $gd = Invoke-GitRepo $Fixture.Bld rev-parse --absolute-git-dir
    foreach ($f in "rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD") {
        if (Test-Path (Join-Path $gd $f)) { return $true }
    }
    return $false
}

function Assert($Cond, [string]$Msg) {
    if ($Cond) { Write-Host "    PASS  $Msg" } else { Write-Host "    FAIL  $Msg"; $script:CaseFailed = $true }
}

function Start-Case([string]$Name) { $script:CaseFailed = $false; Write-Host "`n=== $Name ===" }
function End-Case([string]$Name) {
    $script:Results += [pscustomobject]@{ Case = $Name; Passed = -not $script:CaseFailed }
}

function Show-State($Fixture, [string]$Label) {
    Write-Host "  [$Label] bld HEAD=$(Sha $Fixture.Bld)  origin/main(remote)=$((Invoke-GitRepo $Fixture.Origin rev-parse --short main).Trim())  bld status: $(Invoke-GitRepo $Fixture.Bld status -sb | Select-Object -First 1)"
    Write-Host "  [$Label] origin main log:"; (Invoke-GitRepo $Fixture.Origin log --format='    %h %s' main) -split "`n" | ForEach-Object { Write-Host "  $_" }
    Write-Host "  [$Label] bld HEAD log:"; (Invoke-GitRepo $Fixture.Bld log --format='    %h %s' HEAD) -split "`n" | ForEach-Object { Write-Host "  $_" }
}

function Show-Log($Fixture) {
    Write-Host "  [checkpoint log] $(Get-LogPath $Fixture)"
    $l = Get-Log $Fixture
    if ($l) { $l -split "`n" | ForEach-Object { if ($_ -ne "") { if ($_.Length -gt 400) { Write-Host ("    | " + $_.Substring(0, 200) + " ...[" + $_.Length + " chars]") } else { Write-Host "    | $_" } } } } else { Write-Host "    | (no log file)" }
}

# ---------------------------------------------------------------- a
Start-Case "a: plain push succeeds"
$f = New-Fixture "a"
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  changed on bld`n}`n"
$r = Invoke-Checkpoint $f
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after"; Show-Log $f
Assert ($r.ExitCode -eq 0) "exit 0"
Assert ((Sha $f.Origin main) -eq (Sha $f.Bld)) "origin main == bld HEAD (pushed)"
Assert ((Invoke-GitRepo $f.Bld log -1 --format=%s) -match '^Auto-checkpoint \d{4}-\d{2}-\d{2} \d{2}:\d{2}$') "HEAD is an auto-checkpoint commit"
Assert ((Get-Log $f) -match 'push=ok') "log records push=ok"
Assert ((Get-Log $f) -match [regex]::Escape("commit=$(Invoke-GitRepo $f.Bld rev-parse HEAD)")) "log records the commit sha"
End-Case "a"

# ---------------------------------------------------------------- b
Start-Case "b: rejected, local-only commits all auto-checkpoints -> clean rebase and push"
$f = New-Fixture "b"
Write-RepoFile $f.Box "tools/code.txt" "code from box`n"
Invoke-GitRepo $f.Box commit -qam "box: code change" | Out-Null
Invoke-GitRepo $f.Box push -q origin main | Out-Null
$originBefore = Sha $f.Origin main
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  bld checkpoint`n}`n"
$r = Invoke-Checkpoint $f
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after"; Show-Log $f
Assert ($r.ExitCode -eq 0) "exit 0"
Assert ((Sha $f.Origin main) -eq (Sha $f.Bld)) "origin main == bld HEAD (rebased checkpoint pushed)"
Assert ((Invoke-GitRepo $f.Origin log -1 --format=%s main) -match '^Auto-checkpoint ') "origin tip is the auto-checkpoint"
Assert ((Invoke-GitRepo $f.Origin rev-parse --short 'main~1') -eq $originBefore) "checkpoint sits on the box commit (linear, no merge)"
$log = Get-Log $f
Assert ($log -match 'push=rejected') "log records push=rejected"
Assert ($log -match 'rejected|fetch first|non-fast-forward') "log carries the push stderr"
Assert ($log -match 'rebase=ok') "log records rebase=ok"
Assert ($log -match 'push-after-rebase=ok') "log records the second push ok"
Assert (-not (Test-InProgress $f)) "no rebase left in progress"
End-Case "b"

# ---------------------------------------------------------------- c
Start-Case "c: rejected, a local-only commit is not an auto-checkpoint -> skip rebase"
$f = New-Fixture "c"
Write-RepoFile $f.Bld "tools/code.txt" "manual local work`n"
Invoke-GitRepo $f.Bld commit -qam "manual: local work not pushed" | Out-Null
$manual = Sha $f.Bld
Write-RepoFile $f.Box "README.txt" "box`n"
Invoke-GitRepo $f.Box add -A | Out-Null
Invoke-GitRepo $f.Box commit -qm "box: other change" | Out-Null
Invoke-GitRepo $f.Box push -q origin main | Out-Null
$originBefore = Sha $f.Origin main
Write-RepoFile $f.Bld $WtfB "KeyKit = {`n  bld checkpoint`n}`n"
$r = Invoke-Checkpoint $f
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after"; Show-Log $f
Assert ($r.ExitCode -eq 0) "exit 0"
Assert ((Sha $f.Origin main) -eq $originBefore) "origin main unchanged"
Invoke-GitRepo $f.Bld merge-base --is-ancestor $manual HEAD | Out-Null
Assert ($LASTEXITCODE -eq 0) "manual commit still in bld history (not rebased)"
Assert ((Invoke-GitRepo $f.Bld log -1 --format=%s) -match '^Auto-checkpoint ') "bld HEAD is the new auto-checkpoint"
$log = Get-Log $f
Assert ($log -match 'push=rejected') "log records push=rejected"
Assert ($log -match 'rebase=skipped') "log records rebase=skipped"
Assert ($log -match 'manual: local work not pushed') "log names the non-checkpoint commit"
Assert (-not (Test-InProgress $f)) "no rebase left in progress"
Assert ((Invoke-GitRepo $f.Bld status --porcelain) -eq "") "working tree clean"
End-Case "c"

# ---------------------------------------------------------------- d
Start-Case "d: rejected, rebase conflict -> abort, commit stays local"
$f = New-Fixture "d"
Write-RepoFile $f.Box $WtfA "ElvUI = {`n  box version`n}`n"
Invoke-GitRepo $f.Box commit -qam "box: ElvUI change" | Out-Null
Invoke-GitRepo $f.Box push -q origin main | Out-Null
$originBefore = Sha $f.Origin main
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  bld version`n}`n"
$r = Invoke-Checkpoint $f
$bldHead = Sha $f.Bld
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after"; Show-Log $f
Assert ($r.ExitCode -eq 0) "exit 0"
Assert ((Sha $f.Origin main) -eq $originBefore) "origin main unchanged"
Assert ((Invoke-GitRepo $f.Bld log -1 --format=%s) -match '^Auto-checkpoint ') "bld HEAD is still the auto-checkpoint"
Assert ((Invoke-GitRepo $f.Bld show "HEAD:$WtfA") -match 'bld version') "bld keeps its own WTF content"
$log = Get-Log $f
Assert ($log -match 'push=rejected') "log records push=rejected"
Assert ($log -match 'rebase=conflict') "log records rebase=conflict"
Assert ($log -match 'abort') "log records the abort"
Assert (-not (Test-InProgress $f)) "rebase aborted (nothing in progress)"
Assert ((Invoke-GitRepo $f.Bld status --porcelain) -eq "") "working tree clean after abort"
End-Case "d"

# ---------------------------------------------------------------- e
Start-Case "e: rebase already in progress -> log and exit, touch nothing"
$f = New-Fixture "e"
Write-RepoFile $f.Box $WtfA "ElvUI = {`n  box version`n}`n"
Invoke-GitRepo $f.Box commit -qam "box: ElvUI change" | Out-Null
Invoke-GitRepo $f.Box push -q origin main | Out-Null
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  bld manual`n}`n"
Invoke-GitRepo $f.Bld commit -qam "manual: bld ElvUI" | Out-Null
Invoke-GitRepo $f.Bld fetch -q origin | Out-Null
Invoke-GitRepo $f.Bld rebase origin/main | Out-Null   # stops on conflict; someone else's rebase
$headBefore = Sha $f.Bld
$originBefore = Sha $f.Origin main
$gd = Invoke-GitRepo $f.Bld rev-parse --absolute-git-dir
$stateBefore = (Get-ChildItem -Force (Join-Path $gd "rebase-merge") -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }) -join ","
Write-RepoFile $f.Bld $WtfB "KeyKit = {`n  new session`n}`n"
$r = Invoke-Checkpoint $f
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after"; Show-Log $f
$stateAfter = (Get-ChildItem -Force (Join-Path $gd "rebase-merge") -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }) -join ","
Assert (Test-InProgress $f) "precondition: rebase in progress"
Assert ($r.ExitCode -eq 0) "exit 0"
Assert ($stateBefore -ne "" -and $stateBefore -eq $stateAfter) "rebase-merge state untouched"
Assert ((Sha $f.Bld) -eq $headBefore) "HEAD unchanged"
Assert ((Sha $f.Origin main) -eq $originBefore) "origin unchanged"
Assert ((Get-Log $f) -match 'skip=in-progress') "log records skip=in-progress"
End-Case "e"

# ---------------------------------------------------------------- f
Start-Case "f: -NoPush commits locally, never pushes"
$f = New-Fixture "f"
$originBefore = Sha $f.Origin main
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  nopush`n}`n"
$r = Invoke-Checkpoint $f @("-NoPush")
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after"; Show-Log $f
Assert ($r.ExitCode -eq 0) "exit 0"
Assert ((Sha $f.Origin main) -eq $originBefore) "origin unchanged"
Assert ((Sha $f.Bld) -ne $originBefore) "local commit created"
Assert ((Get-Log $f) -match 'push=skipped-nopush') "log records push=skipped-nopush"
End-Case "f"

# ---------------------------------------------------------------- g
Start-Case "g: log rotation keeps the log bounded"
$f = New-Fixture "g"
$lp = Get-LogPath $f
Set-Content -LiteralPath $lp -Value ("x" * 300000) -NoNewline
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  rotate`n}`n"
$r = Invoke-Checkpoint $f
$sz = (Get-Item -LiteralPath $lp).Length
$rot = "$lp.1"
$rotSz = if (Test-Path -LiteralPath $rot) { (Get-Item -LiteralPath $rot).Length } else { -1 }
Write-Host "  checkpoint exit=$($r.ExitCode)"; $r.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Write-Host "  log size=$sz  rotated(.1) size=$rotSz"
Show-Log $f
Assert ($sz -lt 262144) "current log under 256 KiB"
Assert ($rotSz -eq 300000) "previous log rotated to .1"
Assert ((Get-Log $f) -match 'push=ok') "new log has the run"
End-Case "g"

# ---------------------------------------------------------------- h
Start-Case "h: earlier rejected/unpushed checkpoint is pushed on a later no-change run"
$f = New-Fixture "h"
# Run 1 on bld: WTF changed, committed locally with -NoPush (stands in for an earlier failed push).
Write-RepoFile $f.Bld $WtfA "ElvUI = {`n  bld earlier checkpoint`n}`n"
$r1 = Invoke-Checkpoint $f @("-NoPush")
$earlier = Sha $f.Bld
# Meanwhile origin moves (box pushes a code change that does not touch WTF).
Write-RepoFile $f.Box "tools/code.txt" "code from box`n"
Invoke-GitRepo $f.Box commit -qam "box: code change" | Out-Null
Invoke-GitRepo $f.Box push -q origin main | Out-Null
$originBefore = Sha $f.Origin main
Write-Host "  run 1 (-NoPush) exit=$($r1.ExitCode); bld HEAD=$earlier; origin main=$originBefore"
# Run 2 on bld: nothing new to commit.
$r2 = Invoke-Checkpoint $f
Write-Host "  run 2 (no changes) exit=$($r2.ExitCode)"; $r2.Output -split "`n" | ForEach-Object { Write-Host "    > $_" }
Show-State $f "after run 2"; Show-Log $f
Assert ($r2.ExitCode -eq 0) "run 2 exit 0"
Assert ((Invoke-GitRepo $f.Origin log --format=%s main) -match 'Auto-checkpoint \d{4}-\d{2}-\d{2} \d{2}:\d{2}') "origin main contains the earlier auto-checkpoint"
Assert ((Sha $f.Origin main) -eq (Sha $f.Bld)) "origin main == bld HEAD"
Assert ((Invoke-GitRepo $f.Origin rev-parse --short 'main~1') -eq $originBefore) "checkpoint rebased on top of the box commit"
Assert ($r2.Output -match 'No changes to commit') "run 2 made no new commit"
$log = Get-Log $f
Assert ($log -match 'no-new-commit') "log records the no-new-commit retry"
Assert ($log -match 'rebase=ok') "log records rebase=ok"
Assert ($log -match 'push(-after-rebase)?=ok') "log records a successful push"
Assert (-not (Test-InProgress $f)) "no rebase left in progress"
End-Case "h"

Write-Host "`n=== summary ==="
foreach ($x in $script:Results) { Write-Host ("  {0}  {1}" -f ($(if ($x.Passed) { "PASS" } else { "FAIL" })), $x.Case) }
if (-not $KeepWork) { Remove-Item -Recurse -Force -LiteralPath $WorkRoot -ErrorAction SilentlyContinue } else { Write-Host "  work dir kept: $WorkRoot" }
if ($script:Results | Where-Object { -not $_.Passed }) { exit 1 } else { exit 0 }
