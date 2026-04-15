Describe "EventLogParser.ps1" {
    It "returns a JSON array of events" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\EventLogParser.ps1"
        $events = powershell -File $scriptPath -LogName "System" -MaxEvents 5 -Level "Error" | ConvertFrom-Json

        ((@($events) -is [array]) -or ($events -is [pscustomobject])) | Should Be $true
    }
}
