<#
.SYNOPSIS
  Stage + commit + push the wow-config repo. Idempotent (no-op if no changes).

.DESCRIPTION
  Captures live WTF SavedVariables, bindings, Config.wtf, plus any Interface/AddOns
  and templates edits since the last checkpoint. Covers both Anniversary
  (_anniversary_) and WoW: Forever (_forever_). For Forever, .gitignore keeps
  only the shared layout files (account ElvUI.lua, bindings, KeyKit) - never
  Config.wtf or chat history. Auto-generates a commit message
  with timestamp + diff shortstat. Pushes to origin/main unless -NoPush.

  Writes a log of each run (timestamp, commit sha, push result and stderr,
  rebase action) to <git dir>/checkpoint.log, rotated to checkpoint.log.1 at
  256 KiB. If the push is rejected because origin/main moved, fetches origin
  and rebases onto origin/main only when every local-only commit
  (origin/main..HEAD) is an auto-checkpoint, then pushes once more. If any
  local-only commit is not an auto-checkpoint, or the rebase conflicts (then
  `git rebase --abort`), the commit stays local and the reason is logged.
  Never force-pushes.

  Designed to run automatically from scripts/play.ps1 after WoW exits, or manually
  any time you want to snapshot state.

.PARAMETER NoPush
  Commit locally but don't push. Useful when offline or for staging multiple commits.

.PARAMETER Quiet
  Suppress non-error output.

.EXAMPLE
  .\scripts\checkpoint.ps1

.EXAMPLE
  .\scripts\checkpoint.ps1 -NoPush
#>
[CmdletBinding()]
param(
    [switch]$NoPush,
    [switch]$Quiet
)

# Continue (not Stop) — PowerShell treats native-command stderr as terminating
# errors when ErrorActionPreference = Stop, which makes harmless git warnings
# (e.g. "LF will be replaced by CRLF") look like failures. We have explicit
# $LASTEXITCODE checks below for the cases that actually matter.
$ErrorActionPreference = "Continue"
$RepoPath = (Resolve-Path "$PSScriptRoot/..").Path
Set-Location $RepoPath

if (-not (Test-Path ".git")) {
    Write-Error "Not a git repo: $RepoPath"
    exit 1
}

# --- checkpoint log + self-heal helpers -------------------------------------
# Log: <git dir>/checkpoint.log (inside .git, so never committed; not under WTF).
# Rotated to checkpoint.log.1 when it reaches 256 KiB, so at most ~512 KiB total.
$script:CheckpointLogMaxBytes = 256KB

function Protect-LogText([string]$Text) {
    if (-not $Text) { return "" }
    # Never write URL credentials (https://user:token@host) into the log.
    $t = [regex]::Replace($Text, '(://)[^/\s@]+@', '$1***@')
    return (($t -replace '\r?\n', ' ') -replace '\s+', ' ').Trim()
}

function Write-CheckpointLog([string]$Message) {
    if (-not $script:CheckpointLogPath) { return }
    try {
        $p = $script:CheckpointLogPath
        if ((Test-Path -LiteralPath $p) -and ((Get-Item -LiteralPath $p).Length -ge $script:CheckpointLogMaxBytes)) {
            Move-Item -LiteralPath $p -Destination "$p.1" -Force
        }
        $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss zzz"
        Add-Content -LiteralPath $p -Value "$stamp $Message" -Encoding UTF8
    } catch {
        # Logging must never break the checkpoint.
    }
}

# Run git and capture exit code + combined output as plain strings.
function Invoke-GitCapture {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$GitArgs)
    $out = & git @GitArgs 2>&1
    $code = $LASTEXITCODE
    $text = ($out | ForEach-Object { "$_" }) -join "`n"
    return [pscustomobject]@{ Code = $code; Text = $text }
}

function Get-HeadSha {
    $r = Invoke-GitCapture rev-parse HEAD
    if ($r.Code -eq 0) { return $r.Text.Trim() }
    return "none"
}

function Test-GitStateInProgress {
    if (-not $gitDir) { return $false }
    return ((Test-Path (Join-Path $gitDir "MERGE_HEAD")) -or
            (Test-Path (Join-Path $gitDir "rebase-merge")) -or
            (Test-Path (Join-Path $gitDir "rebase-apply")) -or
            (Test-Path (Join-Path $gitDir "CHERRY_PICK_HEAD")) -or
            (Test-Path (Join-Path $gitDir "REVERT_HEAD")))
}

# A commit counts as an auto-checkpoint only if its subject is exactly the
# message this script writes ("Auto-checkpoint YYYY-MM-DD HH:MM"), it is not a
# merge, and every file it touches is under a path this script stages
# (_<flavor>_/WTF, _<flavor>_/Interface/AddOns, templates).
function Test-AutoCheckpointCommit([string]$Sha) {
    $subject = (Invoke-GitCapture log -1 --format=%s $Sha).Text.Trim()
    $short = $Sha.Substring(0, [Math]::Min(7, $Sha.Length))
    if ($subject -cnotmatch '^Auto-checkpoint \d{4}-\d{2}-\d{2} \d{2}:\d{2}$') {
        return [pscustomobject]@{ Ok = $false; Reason = "$short subject is not 'Auto-checkpoint YYYY-MM-DD HH:MM': '$subject'" }
    }
    $parents = (Invoke-GitCapture rev-list --parents -n 1 $Sha).Text.Trim() -split '\s+'
    if ($parents.Count -gt 2) {
        return [pscustomobject]@{ Ok = $false; Reason = "$short is a merge commit" }
    }
    $files = (Invoke-GitCapture diff-tree --no-commit-id --name-only -r --root $Sha).Text -split "`n"
    foreach ($f in $files) {
        $f = $f.Trim()
        if (-not $f) { continue }
        if ($f -cnotmatch '^_[^/]+_/(WTF|Interface/AddOns)/' -and $f -cnotmatch '^templates/') {
            return [pscustomobject]@{ Ok = $false; Reason = "$short touches a non-checkpoint path: $f" }
        }
    }
    return [pscustomobject]@{ Ok = $true; Reason = "" }
}

# Push to origin/main. If rejected because origin moved, rebase onto origin/main
# only when every local-only commit is an auto-checkpoint, then push once more.
# Never force-pushes, never uses --no-verify, never resets, never touches a
# rebase/merge that was already in progress.
function Invoke-CheckpointPush {
    $head = Get-HeadSha
    $push = Invoke-GitCapture push origin main
    if ($push.Code -eq 0) {
        if (-not $Quiet) { Write-Host "Pushed to origin/main." }
        Write-CheckpointLog "commit=$head push=ok"
        return
    }
    Write-Warning "Push failed (commit is local-only):`n$($push.Text)"
    Write-CheckpointLog "commit=$head push=rejected stderr=`"$(Protect-LogText $push.Text)`""

    if ($push.Text -notmatch 'rejected|fetch first|non-fast-forward') {
        Write-CheckpointLog "rebase=skipped reason=push failure is not a rejected (non-fast-forward) push"
        return
    }
    if (Test-GitStateInProgress) {
        Write-CheckpointLog "rebase=skipped reason=merge/rebase/cherry-pick in progress"
        return
    }

    $fetch = Invoke-GitCapture fetch origin
    if ($fetch.Code -ne 0) {
        Write-CheckpointLog "rebase=skipped reason=git fetch origin failed: `"$(Protect-LogText $fetch.Text)`""
        return
    }

    $branch = (Invoke-GitCapture symbolic-ref --short -q HEAD).Text.Trim()
    if ($branch -ne "main") {
        Write-CheckpointLog "rebase=skipped reason=current branch is '$branch', not main"
        return
    }

    $localOnly = @((Invoke-GitCapture rev-list origin/main..HEAD).Text -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($localOnly.Count -eq 0) {
        Write-CheckpointLog "rebase=skipped reason=no local-only commits after fetch"
        return
    }
    $listed = ($localOnly | ForEach-Object { $_.Substring(0, 7) }) -join ","
    $bad = @()
    foreach ($c in $localOnly) {
        $t = Test-AutoCheckpointCommit $c
        if (-not $t.Ok) { $bad += $t.Reason }
    }
    if ($bad.Count -gt 0) {
        Write-CheckpointLog "local-only=$listed rebase=skipped reason=non-checkpoint local commit: $($bad -join '; ')"
        return
    }

    $rebase = Invoke-GitCapture rebase origin/main
    if ($rebase.Code -ne 0) {
        $kind = "failed"
        if ((Test-Path (Join-Path $gitDir "rebase-merge")) -or (Test-Path (Join-Path $gitDir "rebase-apply"))) {
            $kind = "conflict"
            $abort = Invoke-GitCapture rebase --abort
            $abortText = if ($abort.Code -eq 0) { "aborted" } else { "abort-failed: $(Protect-LogText $abort.Text)" }
        } else {
            $abortText = "no rebase left in progress"
        }
        Write-CheckpointLog "local-only=$listed rebase=$kind $abortText; commit stays local. detail=`"$(Protect-LogText $rebase.Text)`""
        return
    }
    $newHead = Get-HeadSha
    Write-CheckpointLog "local-only=$listed rebase=ok onto=origin/main new-head=$newHead"

    $push2 = Invoke-GitCapture push origin main
    if ($push2.Code -eq 0) {
        if (-not $Quiet) { Write-Host "Pushed to origin/main (after rebase)." }
        Write-CheckpointLog "commit=$newHead push-after-rebase=ok"
    } else {
        Write-Warning "Push after rebase failed (commit is local-only):`n$($push2.Text)"
        Write-CheckpointLog "commit=$newHead push-after-rebase=failed stderr=`"$(Protect-LogText $push2.Text)`""
    }
}
# ---------------------------------------------------------------------------

# Refuse to touch anything mid-merge/rebase/cherry-pick. `git add` stages a
# conflicted file's literal <<<<<<< markers as if they were resolved content,
# so an auto-checkpoint firing here (e.g. WoW exits while a Claude session is
# mid-conflict-resolution) can commit-and-push broken Lua straight to main.
$gitDir = git rev-parse --git-dir 2>$null
$script:CheckpointLogPath = $null
if ($gitDir) {
    $gdAbs = "$gitDir".Trim()
    if (-not [IO.Path]::IsPathRooted($gdAbs)) { $gdAbs = Join-Path $RepoPath $gdAbs }
    $script:CheckpointLogPath = Join-Path $gdAbs "checkpoint.log"
}
if ($gitDir) {
    $mergeInProgress = (Test-Path (Join-Path $gitDir "MERGE_HEAD")) -or
                        (Test-Path (Join-Path $gitDir "rebase-merge")) -or
                        (Test-Path (Join-Path $gitDir "rebase-apply")) -or
                        (Test-Path (Join-Path $gitDir "CHERRY_PICK_HEAD"))
    if ($mergeInProgress) {
        Write-Warning "Merge/rebase/cherry-pick in progress - skipping checkpoint (not staging, committing, or pushing). Resolve it first."
        Write-CheckpointLog "skip=in-progress reason=merge/rebase/cherry-pick already in progress; nothing staged, committed, or pushed"
        exit 0
    }
}

# Stage tracked-content paths only - never `git add .` (could pull in random junk).
# .gitignore enforces the deny-by-default whitelist; we just narrow further to the
# directories that actually change in normal play. A flavor that isn't installed
# on this machine is skipped by the Test-Path check below.
#
# _forever_ is WoW: Forever. Its .gitignore section is much tighter than
# Anniversary's: only account ElvUI.lua, bindings-cache.wtf, and KeyKit get in.
# Those are what the Steam Deck / ibp pull with scripts/sync-forever.sh.
$paths = @(
    "_anniversary_/WTF",
    "_anniversary_/Interface/AddOns",
    "_forever_/WTF",
    "_forever_/Interface/AddOns",
    "templates"
)
foreach ($p in $paths) {
    if (Test-Path $p) {
        git add $p 2>&1 | Out-Null
    }
}

# Auto-bump TOC Version field on any addon with staged changes (idempotent;
# no-op if no addon dirs touched). Runs BEFORE the staged-shortstat check so
# the bumped TOCs are part of the same commit.
$bumpScript = Join-Path $PSScriptRoot "bump-versions.ps1"
if (Test-Path $bumpScript) { & $bumpScript -RepoRoot $RepoPath }

# Anything staged?
$diff = git diff --cached --shortstat
if (-not $diff) {
    if (-not $Quiet) { Write-Host "No changes to commit." }
    if ($NoPush) {
        Write-CheckpointLog "commit=$(Get-HeadSha) no-new-commit push=skipped-nopush"
        exit 0
    }
    # Nothing new to commit, but an earlier auto-checkpoint may still be local-only
    # (its push was rejected or skipped). Compare with the last known origin/main
    # first (no network); only if that shows local-only commits, go through the
    # same push path, which fetches and does the guarded rebase if the push is
    # rejected. An idle run with nothing local-only makes no network call.
    $branch = (Invoke-GitCapture symbolic-ref --short -q HEAD).Text.Trim()
    $known = Invoke-GitCapture rev-parse -q --verify refs/remotes/origin/main
    if ($branch -ne "main" -or $known.Code -ne 0) {
        exit 0
    }
    $pending = @((Invoke-GitCapture rev-list refs/remotes/origin/main..HEAD).Text -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($pending.Count -eq 0) {
        exit 0
    }
    $pendingListed = ($pending | ForEach-Object { $_.Substring(0, 7) }) -join ","
    Write-CheckpointLog "commit=$(Get-HeadSha) no-new-commit local-only-vs-known-origin=$pendingListed retrying push"
    Invoke-CheckpointPush
    exit 0
}

# Belt-and-suspenders: never commit literal conflict markers, even if they
# somehow got staged outside the MERGE_HEAD check above.
$stagedFiles = git diff --cached --name-only
$markerHits = @()
foreach ($f in $stagedFiles) {
    if (-not (Test-Path $f)) { continue }
    $hit = Select-String -Path $f -Pattern '^(<{7}|={7}|>{7})' -SimpleMatch:$false -ErrorAction SilentlyContinue
    if ($hit) { $markerHits += $f }
}
if ($markerHits.Count -gt 0) {
    Write-Error "Unresolved conflict markers staged in: $($markerHits -join ', '). Aborting checkpoint - resolve manually."
    git reset | Out-Null
    exit 1
}

# Auto commit message
$timestamp = Get-Date -Format "yyyy-MM-dd HH:mm"
$msg = @"
Auto-checkpoint $timestamp

$($diff.Trim())

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
"@

git commit -m $msg | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Error "git commit failed"
    exit 1
}
if (-not $Quiet) { Write-Host "Committed: $($diff.Trim())" }

if ($NoPush) {
    if (-not $Quiet) { Write-Host "Skipped push (-NoPush)." }
    Write-CheckpointLog "commit=$(Get-HeadSha) push=skipped-nopush"
    exit 0
}

# Push - non-fatal on failure (commit is the safety net). A push rejected
# because origin/main moved is self-healed only when every local-only commit
# is an auto-checkpoint (see Invoke-CheckpointPush).
Invoke-CheckpointPush
exit 0
