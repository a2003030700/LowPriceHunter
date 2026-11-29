"""GitHub Releases 更新檢查。"""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.request
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

from . import __version__
from .sslutil import build_ssl_context

API_URL = "https://api.github.com/repos/{repo}/releases/latest"
USER_AGENT = "LowPriceHunter-Updater/1.0"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class UpdateError(RuntimeError):
    pass


def parse_version(value: str) -> tuple[int, ...]:
    parts = [int(x) for x in re.findall(r"\d+", value or "")[:4]]
    return tuple(parts) if parts else (0,)


def is_newer(latest: str, current: str = __version__) -> bool:
    left = parse_version(latest)
    right = parse_version(current)
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) > right + (0,) * (width - len(right))


def choose_zip_asset(assets: list[dict]) -> dict | None:
    zips = [a for a in assets if str(a.get("name", "")).lower().endswith(".zip")]
    for token in ("update", "win", "portable"):
        for asset in zips:
            if token in str(asset.get("name", "")).lower():
                return asset
    return zips[0] if zips else None


@dataclass
class UpdateInfo:
    available: bool
    current: str
    latest: str
    url: str
    notes: str
    published_at: str
    asset_url: str | None
    asset_name: str | None

    def to_dict(self) -> dict:
        return asdict(self)


def check_for_update(repo: str, timeout: int = 15) -> UpdateInfo:
    repo = (repo or "").strip().strip("/")
    if not _REPO_RE.match(repo):
        raise UpdateError("GitHub repo 格式需為 owner/repo")
    request = urllib.request.Request(
        API_URL.format(repo=repo),
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        ctx = build_ssl_context()
        open_kwargs = {"timeout": timeout}
        if ctx is not None:
            open_kwargs["context"] = ctx
        with urllib.request.urlopen(request, **open_kwargs) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("這個 GitHub repo 還沒有 release") from exc
        if exc.code == 403:
            raise UpdateError("GitHub API 暫時被限制，請稍後再試") from exc
        raise UpdateError(f"GitHub 回應錯誤：{exc.code}") from exc
    except urllib.error.URLError as exc:
        raise UpdateError(f"無法連線 GitHub：{exc.reason}") from exc

    tag = str(payload.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    if not latest:
        raise UpdateError("release 沒有版本標籤")
    asset = choose_zip_asset(payload.get("assets") or [])
    return UpdateInfo(
        available=is_newer(latest),
        current=__version__,
        latest=latest,
        url=str(payload.get("html_url") or ""),
        notes=str(payload.get("body") or "")[:4000],
        published_at=str(payload.get("published_at") or ""),
        asset_url=str(asset.get("browser_download_url") or "") if asset else None,
        asset_name=str(asset.get("name") or "") if asset else None,
    )


def _win_long_path(path: Path) -> str:
    """在 Windows 上為超長路徑加上 \\\\?\\ 前綴，避免解壓 Playwright 深層目錄觸及 260 字元上限。"""
    raw = str(path.resolve())
    if len(raw) >= 240 and not raw.startswith("\\\\?\\") and ":" in raw[:3]:
        return "\\\\?\\" + raw
    return raw


def extract_update_package(zip_path: Path, extract_dir: Path) -> Path:
    """安全解壓更新 zip（防路徑穿越、支援 Windows 長路徑），驗證內含 LowPriceHunter.exe 並剝除任何 data/logs。"""
    extract_dir.mkdir(parents=True, exist_ok=True)
    root_resolved = extract_dir.resolve()
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                dest = (extract_dir / info.filename).resolve()
                if root_resolved != dest and root_resolved not in dest.parents:
                    raise UpdateError("更新檔內含不安全路徑")
                if info.is_dir():
                    Path(_win_long_path(dest)).mkdir(parents=True, exist_ok=True)
                    continue
                parent = dest.parent
                Path(_win_long_path(parent)).mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(_win_long_path(dest), "wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"更新壓縮檔無法解壓：{exc}") from exc

    exe_hit = next(extract_dir.rglob("LowPriceHunter.exe"), None)
    if exe_hit is None:
        raise UpdateError("更新壓縮檔缺少 LowPriceHunter.exe")
    app_dir = exe_hit.parent
    # 防呆：更新檔絕不覆蓋使用者的 data 與 logs
    for protected in ("data", "logs"):
        p = app_dir / protected
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    return app_dir


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_apply_update_script(
    app_dir: Path,
    new_app_dir: Path,
    stage_dir: Path,
    pid: int,
    desktop_dir: Path | None = None,
    host_pid: int | None = None,
) -> str:
    """產生脫離主程式執行的 PowerShell 更新腳本：
    1. 精準終止主程式、WebView2 視窗（含子行程樹）與殘留 handle
    2. 同磁碟區帶重試原地備份並切換新版（避免跨槽 Move-Item 與 260 字元 Copy-Item 上限）
    3. 全程寫入 data\\update_apply.log，失敗自動回滾並重啟舊版
    4. 成功後啟動新版並清理暫存目錄
    """
    app_q = _ps_quote(str(app_dir))
    new_q = _ps_quote(str(new_app_dir))
    stage_q = _ps_quote(str(stage_dir))
    desk_q = _ps_quote(str(desktop_dir)) if desktop_dir else "''"
    host_pid_int = int(host_pid) if host_pid else 0
    return f"""$ErrorActionPreference = 'Stop'
$AppDir   = {app_q}
$NewDir   = {new_q}
$StageDir = {stage_q}
$DeskDir  = {desk_q}
$OldPid   = {int(pid)}
$HostPid  = {host_pid_int}
$LogDir   = Join-Path $AppDir 'data'
$LogFile  = Join-Path $LogDir 'update_apply.log'
$Backup   = Join-Path $AppDir '_update_backup'

New-Item -ItemType Directory -Path $LogDir -Force -ErrorAction SilentlyContinue | Out-Null
function Write-UpdLog([string]$msg) {{
    try {{
        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
        Add-Content -Path $LogFile -Value "$ts  $msg" -Encoding UTF8 -ErrorAction SilentlyContinue
    }} catch {{}}
}}

Write-UpdLog "=== 開始自動更新：AppDir=$AppDir OldPid=$OldPid HostPid=$HostPid ==="

# 1. 等待原本的 LowPriceHunter 結束，並強制關閉 WebView2 視窗及其子行程樹（釋放 _internal 檔案鎖）
for ($i = 0; $i -lt 16; $i++) {{
    if (-not (Get-Process -Id $OldPid -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Milliseconds 300
}}
if (Get-Process -Id $OldPid -ErrorAction SilentlyContinue) {{
    Write-UpdLog "強制終止舊後端行程 PID=$OldPid"
    & taskkill.exe /F /T /PID $OldPid *> $null
}}
if ($HostPid -gt 0 -and (Get-Process -Id $HostPid -ErrorAction SilentlyContinue)) {{
    Write-UpdLog "終止 WebView2 視窗與子行程樹 HostPid=$HostPid"
    & taskkill.exe /F /T /PID $HostPid *> $null
}}
$appNorm = [System.IO.Path]::GetFullPath($AppDir).TrimEnd('\\')
Get-Process LowPriceHunter, LowPriceHunterHost -ErrorAction SilentlyContinue | ForEach-Object {{
    try {{
        $p = $_.Path
        $match = (-not $p) -or ([System.IO.Path]::GetFullPath($p).StartsWith($appNorm, [System.StringComparison]::OrdinalIgnoreCase))
        if ($match) {{
            Write-UpdLog "清理同目錄殘留行程：$($_.ProcessName) (PID=$($_.Id))"
            & taskkill.exe /F /T /PID $_.Id *> $null
        }}
    }} catch {{}}
}}
# 釋放指向本程式 data\\webview_profile 的 msedgewebview2 殘留子行程
try {{
    Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" -ErrorAction SilentlyContinue | ForEach-Object {{
        if ($_.CommandLine -and $_.CommandLine.IndexOf($appNorm, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {{
            Write-UpdLog "清理 WebView2 子行程 PID=$($_.ProcessId)"
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }}
    }}
}} catch {{}}
Start-Sleep -Seconds 2

function Invoke-Retry([string]$label, [scriptblock]$action, [int]$tries = 12) {{
    for ($t = 1; $t -le $tries; $t++) {{
        try {{
            & $action
            return
        }} catch {{
            Write-UpdLog "$label 失敗（第 $t/$tries 次）：$($_.Exception.Message)"
            if ($t -eq $tries) {{ throw }}
            Start-Sleep -Seconds 1
        }}
    }}
}}

function Move-Or-Robocopy([string]$src, [string]$dst) {{
    $sameRoot = [System.IO.Path]::GetPathRoot($src).Equals([System.IO.Path]::GetPathRoot($dst), [System.StringComparison]::OrdinalIgnoreCase)
    if ($sameRoot) {{
        Move-Item -LiteralPath $src -Destination $dst -Force
    }} else {{
        New-Item -ItemType Directory -Path $dst -Force | Out-Null
        & robocopy.exe $src $dst /E /MOVE /R:3 /W:1 /NFL /NDL /NJH /NJS *> $null
        if ($LASTEXITCODE -ge 8) {{ throw "robocopy 失敗 (exit=$LASTEXITCODE)" }}
    }}
}}

# 2. 同磁碟區備份舊版並切換新版（完全不動 data 與 logs）
if (Test-Path $Backup) {{ Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction SilentlyContinue }}
New-Item -ItemType Directory -Path $Backup -Force | Out-Null
$updated = $false
try {{
    $oldExe = Join-Path $AppDir 'LowPriceHunter.exe'
    $oldInt = Join-Path $AppDir '_internal'
    $newExe = Join-Path $NewDir 'LowPriceHunter.exe'
    $newInt = Join-Path $NewDir '_internal'

    if (Test-Path $oldExe) {{
        Invoke-Retry '備份舊版 exe' {{ Move-Item -LiteralPath $oldExe -Destination (Join-Path $Backup 'LowPriceHunter.exe') -Force }}
    }}
    if (Test-Path $oldInt) {{
        Invoke-Retry '備份舊版 _internal' {{ Move-Item -LiteralPath $oldInt -Destination (Join-Path $Backup '_internal') -Force }}
    }}

    Invoke-Retry '安裝新版 exe' {{ Copy-Item -LiteralPath $newExe -Destination $oldExe -Force }}
    if (Test-Path $newInt) {{
        Invoke-Retry '安裝新版 _internal' {{ Move-Or-Robocopy $newInt $oldInt }}
    }}
    $updated = $true
    Write-UpdLog "覆蓋新版完成！"
}} catch {{
    Write-UpdLog "更新失敗，開始回滾舊版：$($_.Exception.Message)"
    if (Test-Path (Join-Path $Backup 'LowPriceHunter.exe')) {{
        Move-Item -LiteralPath (Join-Path $Backup 'LowPriceHunter.exe') -Destination (Join-Path $AppDir 'LowPriceHunter.exe') -Force -ErrorAction SilentlyContinue
    }}
    if (Test-Path (Join-Path $Backup '_internal')) {{
        if (Test-Path (Join-Path $AppDir '_internal')) {{
            Remove-Item -LiteralPath (Join-Path $AppDir '_internal') -Recurse -Force -ErrorAction SilentlyContinue
        }}
        Move-Item -LiteralPath (Join-Path $Backup '_internal') -Destination (Join-Path $AppDir '_internal') -Force -ErrorAction SilentlyContinue
    }}
}}

# 3. 清理桌面舊更新包與備份目錄
if ($DeskDir -and (Test-Path $DeskDir)) {{
    Get-ChildItem -Path $DeskDir -Filter 'LowPriceHunter-update*.zip' -File -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
}}
if ($updated -and (Test-Path $Backup)) {{
    Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction SilentlyContinue
}}

# 4. 無論成功或回滾皆自動重啟 LowPriceHunter，避免視窗消失卡死
$exeToLaunch = Join-Path $AppDir 'LowPriceHunter.exe'
if (Test-Path $exeToLaunch) {{
    Write-UpdLog "重新啟動 $exeToLaunch"
    Start-Process -FilePath $exeToLaunch -WorkingDirectory $AppDir
}}

# 5. 離開暫存目錄後背景清理暫存（若自己在 StageDir 內也能安全清乾淨）
Set-Location -LiteralPath $AppDir -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
if (Test-Path $StageDir) {{
    Remove-Item -LiteralPath $StageDir -Recurse -Force -ErrorAction SilentlyContinue
}}
Write-UpdLog "=== 更新腳本結束（updated=$updated） ==="
"""
