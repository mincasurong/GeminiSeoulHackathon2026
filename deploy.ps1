param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,
    [string]$Region = "asia-northeast1",
    [string]$ServiceName = "geminispace-app",
    [string]$ProModel = "gemini-2.5-pro",
    [string]$FlashModel = "gemini-2.5-flash",
    [string]$ImageModel = "gemini-2.5-flash-image",
    [string]$AdminEmail = "",
    [string]$AppUrl = "",
    [string]$BuyMeACoffeeUrl = ""
)

$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot
try {
    $envPairs = @(
        "GOOGLE_CLOUD_PROJECT=$ProjectId",
        "GEMINI_PRO_MODEL=$ProModel",
        "GEMINI_FLASH_MODEL=$FlashModel",
        "GEMINI_IMAGE_MODEL=$ImageModel",
        "GEMINI_THINKING_LEVEL=HIGH",
        "CLOUD_RUN_REGION=$Region"
    )
    if (-not [string]::IsNullOrWhiteSpace($AdminEmail)) {
        $envPairs += "ADMIN_EMAIL=$AdminEmail"
    }
    if (-not [string]::IsNullOrWhiteSpace($AppUrl)) {
        $envPairs += "APP_URL=$AppUrl"
    }
    if (-not [string]::IsNullOrWhiteSpace($BuyMeACoffeeUrl)) {
        $envPairs += "BUYMEACOFFEE_URL=$BuyMeACoffeeUrl"
    }

    gcloud run deploy $ServiceName `
        --source . `
        --project $ProjectId `
        --region $Region `
        --port 8080 `
        --memory 1Gi `
        --cpu 1 `
        --min-instances 0 `
        --cpu-throttling `
        --allow-unauthenticated `
        --set-env-vars ($envPairs -join ",")
} finally {
    Pop-Location
}
