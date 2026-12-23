param(
    [string]$Source = 'D:\Team Share\Weekly Reports',
    [string]$Dest = 'D:\outbox\reports'
)

Invoke-Expression "Copy-Item -Path $Source -Destination $Dest -Recurse"
