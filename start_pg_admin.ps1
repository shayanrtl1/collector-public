$id=[Security.Principal.WindowsIdentity]::GetCurrent()
$pr=New-Object Security.Principal.WindowsPrincipal($id)
"user  : " + $id.Name
"admin : " + $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
""
"--- starting service ---"
try { Start-Service postgresql-x64-17 -ErrorAction Stop; "START OK" }
catch { "START FAILED: " + $_.Exception.Message }
""
Get-Service postgresql-x64-17 | Select-Object Name,Status,StartType | Format-Table -AutoSize
"--- listening on 5432 ---"
Get-NetTCPConnection -LocalPort 5432 -State Listen -ErrorAction SilentlyContinue |
  Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table -AutoSize
"--- last 30 log lines ---"
Get-ChildItem "E:\Program Files\PostgreSQL\17\data\log" -Filter *.log -ErrorAction SilentlyContinue |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1 |
  ForEach-Object { Get-Content $_.FullName -Tail 30 }
