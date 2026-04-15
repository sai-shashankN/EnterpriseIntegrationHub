param(
    [string]$LogName = "System",
    [int]$MaxEvents = 50,
    [string]$Level = "Error"
)

$ErrorActionPreference = "Stop"
$allowedLevels = @("Critical", "Error", "Warning")

try {
    if ($allowedLevels -notcontains $Level) {
        throw "Unsupported log level: $Level"
    }

    $events = @(Get-WinEvent -LogName $LogName -MaxEvents $MaxEvents -ErrorAction Stop |
        Where-Object { $_.LevelDisplayName -eq $Level } |
        Select-Object -First $MaxEvents |
        ForEach-Object {
            [pscustomobject]@{
                time_created = if ($_.TimeCreated) { $_.TimeCreated.ToUniversalTime().ToString("o") } else { $null }
                id = $_.Id
                level = $_.LevelDisplayName
                message = $_.Message
                provider_name = $_.ProviderName
            }
        })

    @($events) | ConvertTo-Json -Depth 5 -Compress
} catch {
    @() | ConvertTo-Json -Compress
    exit 1
}
