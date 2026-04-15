Describe "Inventory.ps1" {
    It "returns system inventory details" {
        $scriptPath = Join-Path $PSScriptRoot "..\scripts\Inventory.ps1"
        $result = powershell -File $scriptPath | ConvertFrom-Json

        $result.hostname | Should Not BeNullOrEmpty
        $result.os.caption | Should Not BeNullOrEmpty
        $result.cpu.model | Should Not BeNullOrEmpty
    }
}
