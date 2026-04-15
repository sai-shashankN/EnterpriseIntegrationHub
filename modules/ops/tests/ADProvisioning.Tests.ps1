Describe "ADProvisioning.ps1" {
    It "creates a mock AD user" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\ADProvisioning.ps1"
        $result = powershell -File $scriptPath -Action Create -EmployeeName "Taylor Reed" -EmployeeEmail "taylor.reed@example.demo" -Department "Engineering" | ConvertFrom-Json

        $result.status | Should Be "created"
        $result.username | Should Be "taylor.reed"
    }

    It "disables a mock AD user" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\ADProvisioning.ps1"
        $result = powershell -File $scriptPath -Action Disable -EmployeeName "Taylor Reed" -EmployeeEmail "taylor.reed@example.demo" -Department "Engineering" | ConvertFrom-Json

        $result.status | Should Be "disabled"
        $result.username | Should Be "taylor.reed"
    }
}
