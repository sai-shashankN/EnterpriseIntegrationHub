Describe "HealthCheck.ps1" {
    It "returns valid JSON with expected keys" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\HealthCheck.ps1"
        $result = powershell -File $scriptPath | ConvertFrom-Json

        $result.hostname | Should Not BeNullOrEmpty
        $result.cpu | Should Not Be $null
        $result.memory | Should Not Be $null
        ($result.PSObject.Properties.Name -contains "disks") | Should Be $true
        ($result.PSObject.Properties.Name -contains "services") | Should Be $true
    }
}
