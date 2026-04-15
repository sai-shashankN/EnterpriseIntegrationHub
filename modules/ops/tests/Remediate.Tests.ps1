Describe "Remediate.ps1" {
    It "executes allowlisted remediation actions" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\Remediate.ps1"
        $result = powershell -File $scriptPath -Action clear_temp | ConvertFrom-Json

        $result.success | Should Be $true
        $result.action | Should Be "clear_temp"
    }

    It "rejects invalid actions" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\Remediate.ps1"
        $output = & powershell -File $scriptPath -Action "format_disk" 2>$null
        $LASTEXITCODE | Should Not Be 0
        ($output | ConvertFrom-Json).success | Should Be $false
    }
}
