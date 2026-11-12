param(
    [switch]$SkipHalfLimit
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

function Invoke-LoadScenario {
    param(
        [string]$Label,
        [hashtable]$Environment,
        [string[]]$LoadArguments
    )

    $common = @{
        RELAY_PROVIDER = "standin"
        RELAY_STANDIN_ENABLED = "true"
        RELAY_ALLOW_STANDIN_FALLBACK = "false"
        RELAY_STANDIN_MODE = "normal"
        RELAY_STANDIN_DELAY_SECONDS = "0"
        RELAY_STANDIN_SLOW_DELAY_SECONDS = "2"
        RELAY_STANDIN_FAILURE_COUNT = "1"
        RELAY_STANDIN_RETRY_AFTER_SECONDS = "0.2"
        RELAY_STANDIN_STREAM_CHUNKS = "8"
        RELAY_STANDIN_RATE_LIMIT_BUDGET = "0"
        RELAY_STANDIN_RATE_LIMIT_WINDOW_SECONDS = "60"
        RELAY_PROVIDER_MAX_ATTEMPTS = "3"
        RELAY_PROVIDER_BACKOFF_BASE_SECONDS = "0.2"
        RELAY_PROVIDER_BACKOFF_MAX_SECONDS = "0.5"
        RELAY_PROVIDER_BACKOFF_JITTER = "0"
        RELAY_CIRCUIT_FAILURE_THRESHOLD = "100"
        RELAY_CIRCUIT_COOLDOWN_SECONDS = "30"
        RELAY_REQUEST_TIMEOUT_SECONDS = "30"
        RELAY_MAX_CONCURRENT_REQUESTS = "4"
        RELAY_MAX_QUEUE_SIZE = "20"
        RELAY_QUEUE_TIMEOUT_SECONDS = "5"
    }

    $envArguments = @()
    foreach ($key in $common.Keys) {
        $envArguments += @("--env", "$key=$($common[$key])")
    }
    foreach ($key in $Environment.Keys) {
        $envArguments += @("--env", "$key=$($Environment[$key])")
    }

    & $python (Join-Path $root "experiments\run_scenario_inproc.py") @LoadArguments @envArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Load scenario $Label failed with exit code $LASTEXITCODE"
    }
}

Invoke-LoadScenario -Label "load_steady" -Environment @{
    RELAY_STANDIN_MODE = "normal"
    RELAY_STANDIN_DELAY_SECONDS = "0"
    RELAY_REQUEST_TIMEOUT_SECONDS = "10"
    RELAY_PROVIDER_MAX_ATTEMPTS = "1"
    RELAY_CIRCUIT_FAILURE_THRESHOLD = "3"
} -LoadArguments @(
    "--requests", "30", "--concurrency", "3", "--rate", "2",
    "--timeout", "30", "--warmup", "2",
    "--label", "load_steady", "--scenario", "steady_load", "--source", "stand-in"
)

Invoke-LoadScenario -Label "load_burst" -Environment @{
    RELAY_STANDIN_MODE = "normal"
    RELAY_STANDIN_DELAY_SECONDS = "0"
    RELAY_REQUEST_TIMEOUT_SECONDS = "30"
    RELAY_PROVIDER_MAX_ATTEMPTS = "1"
    RELAY_CIRCUIT_FAILURE_THRESHOLD = "3"
} -LoadArguments @(
    "--requests", "60", "--concurrency", "30",
    "--timeout", "30", "--warmup", "2",
    "--label", "load_burst", "--scenario", "burst_load", "--source", "stand-in"
)

Invoke-LoadScenario -Label "load_sustained_overload" -Environment @{
    RELAY_STANDIN_MODE = "delayed"
    RELAY_STANDIN_DELAY_SECONDS = "0.5"
    RELAY_REQUEST_TIMEOUT_SECONDS = "3"
    RELAY_QUEUE_TIMEOUT_SECONDS = "2"
    RELAY_PROVIDER_MAX_ATTEMPTS = "1"
    RELAY_CIRCUIT_FAILURE_THRESHOLD = "3"
} -LoadArguments @(
    "--requests", "80", "--concurrency", "80",
    "--timeout", "10", "--warmup", "0",
    "--label", "load_sustained_overload",
    "--scenario", "sustained_overload", "--source", "stand-in"
)

if (-not $SkipHalfLimit) {
    Invoke-LoadScenario -Label "load_per_minute_limit_halved" -Environment @{
        RELAY_STANDIN_MODE = "rate_limit"
        RELAY_STANDIN_RATE_LIMIT_BUDGET = "15"
        RELAY_STANDIN_RATE_LIMIT_WINDOW_SECONDS = "60"
        RELAY_MAX_CONCURRENT_REQUESTS = "8"
        RELAY_MAX_QUEUE_SIZE = "40"
        RELAY_QUEUE_TIMEOUT_SECONDS = "10"
        RELAY_REQUEST_TIMEOUT_SECONDS = "120"
        RELAY_PROVIDER_MAX_ATTEMPTS = "1"
        RELAY_CIRCUIT_FAILURE_THRESHOLD = "100"
    } -LoadArguments @(
        "--requests", "30", "--concurrency", "5", "--rate", "0.5",
        "--timeout", "130", "--warmup", "0",
        "--label", "load_per_minute_limit_halved",
        "--scenario", "per_minute_limit_halved", "--source", "stand-in"
    )
}

Invoke-LoadScenario -Label "load_daily_budget_exhausted" -Environment @{
    RELAY_STANDIN_MODE = "quota_exhausted"
    RELAY_REQUEST_TIMEOUT_SECONDS = "30"
    RELAY_PROVIDER_MAX_ATTEMPTS = "1"
    RELAY_CIRCUIT_FAILURE_THRESHOLD = "100"
} -LoadArguments @(
    "--requests", "6", "--concurrency", "2",
    "--timeout", "30", "--warmup", "0",
    "--label", "load_daily_budget_exhausted",
    "--scenario", "daily_budget_exhausted", "--source", "stand-in"
)

Invoke-LoadScenario -Label "load_retry_attempts_1" -Environment @{
    RELAY_STANDIN_MODE = "unavailable"
    RELAY_REQUEST_TIMEOUT_SECONDS = "10"
    RELAY_PROVIDER_MAX_ATTEMPTS = "1"
    RELAY_CIRCUIT_FAILURE_THRESHOLD = "100"
} -LoadArguments @(
    "--requests", "6", "--concurrency", "1",
    "--timeout", "10", "--warmup", "0",
    "--label", "load_retry_attempts_1",
    "--scenario", "retry_cost_attempts_1", "--source", "stand-in"
)

Invoke-LoadScenario -Label "load_retry_attempts_3" -Environment @{
    RELAY_STANDIN_MODE = "unavailable"
    RELAY_REQUEST_TIMEOUT_SECONDS = "10"
    RELAY_PROVIDER_MAX_ATTEMPTS = "3"
    RELAY_PROVIDER_BACKOFF_BASE_SECONDS = "0.2"
    RELAY_PROVIDER_BACKOFF_MAX_SECONDS = "0.5"
    RELAY_PROVIDER_BACKOFF_JITTER = "0"
    RELAY_CIRCUIT_FAILURE_THRESHOLD = "100"
} -LoadArguments @(
    "--requests", "6", "--concurrency", "1",
    "--timeout", "10", "--warmup", "0",
    "--label", "load_retry_attempts_3",
    "--scenario", "retry_cost_attempts_3", "--source", "stand-in"
)

Write-Output "All load scenarios completed."
