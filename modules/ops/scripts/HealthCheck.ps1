$ErrorActionPreference = "Stop"

function Get-SafeCimInstances {
    param(
        [Parameter(Mandatory)]
        [string]$ClassName,

        [string]$Filter
    )

    try {
        if ([string]::IsNullOrWhiteSpace($Filter)) {
            return @(Get-CimInstance -ClassName $ClassName -ErrorAction Stop)
        }
        return @(Get-CimInstance -ClassName $ClassName -Filter $Filter -ErrorAction Stop)
    } catch {
        return @()
    }
}

try {
    $processors = Get-SafeCimInstances -ClassName "Win32_Processor"
    $primaryProcessor = $processors | Select-Object -First 1
    $cpuLoad = 0
    if ($processors) {
        $cpuLoad = [math]::Round((($processors | Measure-Object -Property LoadPercentage -Average).Average), 2)
    }

    $os = (Get-SafeCimInstances -ClassName "Win32_OperatingSystem" | Select-Object -First 1)
    $computerSystem = (Get-SafeCimInstances -ClassName "Win32_ComputerSystem" | Select-Object -First 1)
    $hostname = if ($null -ne $computerSystem -and -not [string]::IsNullOrWhiteSpace($computerSystem.Name)) {
        $computerSystem.Name
    } elseif (-not [string]::IsNullOrWhiteSpace($env:COMPUTERNAME)) {
        $env:COMPUTERNAME
    } else {
        [System.Net.Dns]::GetHostName()
    }
    $totalMemoryBytes = if ($null -ne $computerSystem) { [double]$computerSystem.TotalPhysicalMemory } else { 0 }
    $freeMemoryBytes = if ($null -ne $os) { [double]$os.FreePhysicalMemory * 1KB } else { 0 }
    $usedMemoryBytes = $totalMemoryBytes - $freeMemoryBytes
    $memoryUsedPercent = if ($totalMemoryBytes -gt 0) {
        [math]::Round(($usedMemoryBytes / $totalMemoryBytes) * 100, 2)
    } else {
        0
    }

    $disks = Get-SafeCimInstances -ClassName "Win32_LogicalDisk" -Filter "DriveType=3" | ForEach-Object {
        $freeBytes = [double]$_.FreeSpace
        $sizeBytes = [double]$_.Size
        $usedPercent = if ($sizeBytes -gt 0) {
            [math]::Round((($sizeBytes - $freeBytes) / $sizeBytes) * 100, 2)
        } else {
            0
        }
        [pscustomobject]@{
            drive = $_.DeviceID
            volume_name = $_.VolumeName
            size_gb = [math]::Round($sizeBytes / 1GB, 2)
            free_gb = [math]::Round($freeBytes / 1GB, 2)
            used_percent = $usedPercent
        }
    }

    $topProcesses = Get-Process |
        Sort-Object -Property WorkingSet64 -Descending |
        Select-Object -First 5 |
        ForEach-Object {
            [pscustomobject]@{
                process_name = $_.ProcessName
                id = $_.Id
                working_set_mb = [math]::Round($_.WorkingSet64 / 1MB, 2)
                cpu_seconds = if ($null -ne $_.CPU) { [math]::Round($_.CPU, 2) } else { 0 }
            }
        }

    $servicesToCheck = @("wuauserv", "Spooler", "W32Time", "EventLog")
    $serviceStatus = foreach ($serviceName in $servicesToCheck) {
        $service = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
        [pscustomobject]@{
            name = $serviceName
            status = if ($null -ne $service) { $service.Status.ToString() } else { "NotFound" }
            start_type = if ($null -ne $service) { $service.StartType.ToString() } else { "Unknown" }
        }
    }

    $result = [pscustomobject]@{
        hostname = $hostname
        generated_at = (Get-Date).ToUniversalTime().ToString("o")
        cpu = [pscustomobject]@{
            usage_percent = $cpuLoad
            logical_processors = ($processors | Measure-Object).Count
            model = if ($null -ne $primaryProcessor) { $primaryProcessor.Name } else { "" }
        }
        memory = [pscustomobject]@{
            total_gb = [math]::Round($totalMemoryBytes / 1GB, 2)
            free_gb = [math]::Round($freeMemoryBytes / 1GB, 2)
            used_gb = [math]::Round($usedMemoryBytes / 1GB, 2)
            used_percent = $memoryUsedPercent
        }
        disks = @($disks)
        top_processes = $topProcesses
        services = $serviceStatus
    }

    $result | ConvertTo-Json -Depth 6 -Compress
} catch {
    [pscustomobject]@{
        success = $false
        error = $_.Exception.Message
        hostname = [System.Net.Dns]::GetHostName()
    } | ConvertTo-Json -Compress
    exit 1
}
