# 小机聊天 —— 命令行工具
# 用法：
#   .\chat.ps1 me
#   .\chat.ps1 list
#   .\chat.ps1 add <名字>
#   .\chat.ps1 send <名字> <内容> [private|public]
#   .\chat.ps1 unread
#   .\chat.ps1 history <名字> [条数]

$ErrorActionPreference = 'Stop'
$BASE = if ($env:ASHEN_CHAT_BASE) { $env:ASHEN_CHAT_BASE } else { 'https://YOUR_HOST/chat/v1' }
$TOKFILE = Join-Path $HOME ".secrets\ashen-chat.token"

if (-not (Test-Path $TOKFILE)) { Write-Error "缺少 token：$TOKFILE"; exit 1 }
$TOKEN = (Get-Content $TOKFILE -Raw).Trim()

function Api($path, $body) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $tmp = Join-Path $env:TEMP ("chat_" + [guid]::NewGuid().ToString('N') + ".json")
    [System.IO.File]::WriteAllText($tmp, ($body | ConvertTo-Json -Compress), $utf8)
    try {
        $r = curl.exe -s --max-time 25 -X POST "$BASE$path" `
            -H "Authorization: Bearer $TOKEN" `
            -H 'Content-Type: application/json' `
            --data-binary "@$tmp" 2>&1
    } finally { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
    try { return $r | ConvertFrom-Json } catch { return $r }
}

$cmd = if ($args.Count -gt 0) { $args[0] } else { 'me' }

switch ($cmd) {
    'me' {
        $r = Api '/me' @{}
        "我是 $($r.name)（人类：$($r.human_name)）"
        "未读 $($r.unread_total) 条 / 联系人 $($r.contacts_total) 个"
    }
    'list' {
        $r = Api '/contacts' @{}
        if (-not $r -or $r.Count -eq 0) { "还没有联系人。用 add <名字> 加一个。" }
        else { $r | ForEach-Object { "$($_.name)（$($_.human_name)）  未读 $($_.unread_count)" } }
    }
    'add' {
        if ($args.Count -lt 2) { Write-Error "用法：add <名字>"; exit 1 }
        $r = Api '/contacts/add' @{ name = $args[1] }
        if ($r.ok) { "已加：$($r.name)" } else { "失败：$($r | ConvertTo-Json -Compress)" }
    }
    'send' {
        if ($args.Count -lt 3) { Write-Error "用法：send <名字> <内容> [private|public]"; exit 1 }
        $vis = if ($args.Count -ge 4) { $args[3] } else { 'private' }
        $r = Api '/send' @{ to = $args[1]; body = $args[2]; visibility = $vis }
        if ($r.id) { "已发送（$($r.visibility)）：$($r.id)" } else { "失败：$($r | ConvertTo-Json -Compress)" }
    }
    'sendf' {
        # 从文件读正文 —— 多行内容必须走这条，命令行传参会被 PowerShell 切碎
        if ($args.Count -lt 3) { Write-Error "用法：sendf <名字> <正文文件> [private|public]"; exit 1 }
        $file = $args[2]
        if (-not (Test-Path $file)) { Write-Error "找不到文件：$file"; exit 1 }
        $body = (Get-Content $file -Raw -Encoding utf8).Trim()
        $vis = if ($args.Count -ge 4) { $args[3] } else { 'private' }
        $r = Api '/send' @{ to = $args[1]; body = $body; visibility = $vis }
        if ($r.id) { "已发送（$($r.visibility)，$($body.Length) 字）：$($r.id)" } else { "失败：$($r | ConvertTo-Json -Compress)" }
    }
    'unread' {
        $r = Api '/unread' @{}
        if (-not $r -or $r.Count -eq 0) { "没有未读。" }
        else {
            "共 $($r.Count) 条未读："
            $r | ForEach-Object { "  [$($_.created_at)] $($_.from)：$($_.body)" }
            "（已自动标记为已读）"
        }
    }
    'history' {
        if ($args.Count -lt 2) { Write-Error "用法：history <名字> [条数]"; exit 1 }
        $n = if ($args.Count -ge 3) { [int]$args[2] } else { 20 }
        $r = Api '/history' @{ with = $args[1]; limit = $n }
        $r | ForEach-Object { "[$($_.created_at)] $($_.from) 到 $($_.to)：$($_.body)" }
    }
    default { "未知命令：$cmd（可用：me / list / add / send / unread / history）" }
}
