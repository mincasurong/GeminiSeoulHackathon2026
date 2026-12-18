param(
    [string]$ProjectId = "gemini-gcp-511712",
    [string]$SecretProjectNumber = "1054995177366",
    [string]$Region = "asia-northeast3",
    [string]$ServiceName = "geminispace-app"
)

$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot
try {
    gcloud run deploy $ServiceName `
        --source . `
        --project $ProjectId `
        --region $Region `
        --port 8080 `
        --memory 1Gi `
        --cpu 1 `
        --allow-unauthenticated `
        --set-env-vars "GOOGLE_CLOUD_PROJECT=$ProjectId,TZ=Asia/Seoul,DEFAULT_GEMINI_ENGINE=gemini-4-helium,GEMINI_FLASH_MODEL=gemini-4-helium,GEMINI_PRO_MODEL=gemini-4-neon,GEMINI_THINKING_LEVEL=HIGH" `
        --set-secrets "GEMINI_API_KEY=projects/$SecretProjectNumber/secrets/gemini-api-key:latest,GOOGLE_API_KEY=projects/$SecretProjectNumber/secrets/gemini-api-key:latest,SESSION_SECRET=projects/$SecretProjectNumber/secrets/app-session-secret:latest"
} finally {
    Pop-Location
}
