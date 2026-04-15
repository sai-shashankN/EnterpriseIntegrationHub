param(
    [Parameter(Mandatory)]
    [string]$Action,

    [Parameter(Mandatory)]
    [string]$EmployeeName,

    [Parameter(Mandatory)]
    [string]$EmployeeEmail,

    [string]$Department = "General"
)

$ErrorActionPreference = "Stop"
$allowedActions = @("Create", "Disable")

function Get-UsernameFromName {
    param(
        [Parameter(Mandatory)]
        [string]$Name
    )

    $parts = $Name.Trim().ToLowerInvariant() -split "\s+"
    if ($parts.Count -ge 2) {
        return ($parts[0] + "." + $parts[$parts.Count - 1]) -replace "[^a-z0-9\.]", ""
    }
    return ($parts[0]) -replace "[^a-z0-9]", ""
}

try {
    if ($allowedActions -notcontains $Action) {
        throw "Unsupported AD action: $Action"
    }

    $username = Get-UsernameFromName -Name $EmployeeName
    $ouPath = "OU=$Department,DC=enterprise,DC=demo"

    if ($Action -eq "Create") {
        [pscustomobject]@{
            action = $Action
            status = "created"
            username = $username
            email = $EmployeeEmail
            department = $Department
            ou = $ouPath
        } | ConvertTo-Json -Compress
        exit 0
    }

    [pscustomobject]@{
        action = $Action
        status = "disabled"
        username = $username
        email = $EmployeeEmail
        department = $Department
        ou = $ouPath
    } | ConvertTo-Json -Compress
} catch {
    [pscustomobject]@{
        success = $false
        action = $Action
        error = $_.Exception.Message
    } | ConvertTo-Json -Compress
    exit 1
}
