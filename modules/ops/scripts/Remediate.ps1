param(
    [Parameter(Mandatory)]
    [string]$Action,

    [string]$ServiceName
)

$ErrorActionPreference = "Stop"
$allowedActions = @("restart_service", "clear_temp", "flush_dns", "restart_spooler")
$allowedServices = @("Spooler", "W32Time", "wuauserv")

try {
    if ($allowedActions -notcontains $Action) {
        throw "Unsupported remediation action: $Action"
    }

    $details = ""
    switch ($Action) {
        "restart_service" {
            if ([string]::IsNullOrWhiteSpace($ServiceName)) {
                throw "ServiceName is required when Action=restart_service."
            }
            if ($allowedServices -notcontains $ServiceName) {
                throw "ServiceName is not in the allowlist."
            }
            Restart-Service -Name $ServiceName -ErrorAction Stop
            $details = "Restarted service $ServiceName."
        }
        "clear_temp" {
            $cutoff = (Get-Date).AddDays(-7)
            $items = Get-ChildItem -Path $env:TEMP -Force -ErrorAction SilentlyContinue
            $staleItems = $items | Where-Object { $_.LastWriteTime -lt $cutoff }
            $deletedCount = 0
            foreach ($item in $staleItems) {
                try {
                    Remove-Item -Path $item.FullName -Force -Recurse -ErrorAction Stop
                    $deletedCount += 1
                } catch {
                }
            }
            $details = "Removed $deletedCount stale items from $env:TEMP."
        }
        "flush_dns" {
            Clear-DnsClientCache -ErrorAction Stop
            $details = "Flushed the DNS client cache."
        }
        "restart_spooler" {
            Restart-Service -Name "Spooler" -ErrorAction Stop
            $details = "Restarted the Print Spooler service."
        }
    }

    [pscustomobject]@{
        success = $true
        action = $Action
        service_name = $ServiceName
        details = $details
        executed_at = (Get-Date).ToUniversalTime().ToString("o")
    } | ConvertTo-Json -Compress
} catch {
    [pscustomobject]@{
        success = $false
        action = $Action
        service_name = $ServiceName
        details = $_.Exception.Message
        executed_at = (Get-Date).ToUniversalTime().ToString("o")
    } | ConvertTo-Json -Compress
    exit 1
}
