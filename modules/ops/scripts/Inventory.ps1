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

function Get-SafeHotFixes {
    try {
        return @(Get-HotFix -ErrorAction Stop)
    } catch {
        return @()
    }
}

try {
    $os = Get-SafeCimInstances -ClassName "Win32_OperatingSystem" | Select-Object -First 1
    $processor = Get-SafeCimInstances -ClassName "Win32_Processor" | Select-Object -First 1
    $computerSystem = Get-SafeCimInstances -ClassName "Win32_ComputerSystem" | Select-Object -First 1
    $hostname = if ($null -ne $computerSystem -and -not [string]::IsNullOrWhiteSpace($computerSystem.Name)) {
        $computerSystem.Name
    } elseif (-not [string]::IsNullOrWhiteSpace($env:COMPUTERNAME)) {
        $env:COMPUTERNAME
    } else {
        [System.Net.Dns]::GetHostName()
    }
    $diskDrives = Get-SafeCimInstances -ClassName "Win32_DiskDrive" | ForEach-Object {
        [pscustomobject]@{
            model = $_.Model
            interface_type = $_.InterfaceType
            size_gb = [math]::Round(([double]$_.Size / 1GB), 2)
        }
    }
    $networkAdapters = Get-SafeCimInstances -ClassName "Win32_NetworkAdapterConfiguration" -Filter "IPEnabled = True" | ForEach-Object {
        [pscustomobject]@{
            description = $_.Description
            mac_address = $_.MACAddress
            ip_addresses = @($_.IPAddress)
        }
    }
    $hotfixes = Get-SafeHotFixes |
        Sort-Object -Property InstalledOn -Descending |
        Select-Object -First 10 |
        ForEach-Object {
            [pscustomobject]@{
                hotfix_id = $_.HotFixID
                description = $_.Description
                installed_on = if ($_.InstalledOn) { ([datetime]$_.InstalledOn).ToString("yyyy-MM-dd") } else { $null }
            }
        }

    [pscustomobject]@{
        hostname = $hostname
        os = [pscustomobject]@{
            caption = if ($null -ne $os -and -not [string]::IsNullOrWhiteSpace($os.Caption)) { $os.Caption } else { "Unavailable" }
            version = if ($null -ne $os -and -not [string]::IsNullOrWhiteSpace($os.Version)) { $os.Version } else { [System.Environment]::OSVersion.Version.ToString() }
            build_number = if ($null -ne $os -and -not [string]::IsNullOrWhiteSpace($os.BuildNumber)) { $os.BuildNumber } else { "Unavailable" }
        }
        cpu = [pscustomobject]@{
            model = if ($null -ne $processor -and -not [string]::IsNullOrWhiteSpace($processor.Name)) { $processor.Name } else { "Unavailable" }
            cores = if ($null -ne $processor) { $processor.NumberOfCores } else { 0 }
            logical_processors = if ($null -ne $processor) { $processor.NumberOfLogicalProcessors } else { 0 }
            max_clock_speed_mhz = if ($null -ne $processor) { $processor.MaxClockSpeed } else { 0 }
        }
        memory = [pscustomobject]@{
            total_ram_gb = if ($null -ne $computerSystem) { [math]::Round(([double]$computerSystem.TotalPhysicalMemory / 1GB), 2) } else { 0 }
        }
        disks = @($diskDrives)
        network_adapters = @($networkAdapters)
        hotfixes = $hotfixes
    } | ConvertTo-Json -Depth 6 -Compress
} catch {
    [pscustomobject]@{
        success = $false
        error = $_.Exception.Message
        hostname = [System.Net.Dns]::GetHostName()
    } | ConvertTo-Json -Compress
    exit 1
}
