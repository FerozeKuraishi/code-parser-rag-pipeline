param(
    [string]$TaskFile,
    [string]$OutputPath,
    [string]$Model,
    [int]$GpuLayers = -1,
    [int]$ContextTokens = 8192,
    [int]$OutputTokens = 6144
)
$ErrorActionPreference = 'Stop'
if (-not $TaskFile -or -not $OutputPath -or -not $Model) {
    throw 'TaskFile, OutputPath and Model are required; interactive prompts are disabled.'
}
$kbTask = [System.IO.File]::ReadAllText((Resolve-Path -LiteralPath $TaskFile).Path)
$kbSchema = @{
    type = 'object'
    required = @('files', 'notes')
    additionalProperties = $false
    properties = @{
        files = @{
            type = 'array'
            items = @{
                type = 'object'
                required = @('path', 'content')
                additionalProperties = $false
                properties = @{
                    path = @{ type = 'string' }
                    content = @{ type = 'string' }
                }
            }
        }
        notes = @{ type = 'string' }
    }
}
$kbBody = @{
    model = $Model
    stream = $false
    think = $false
    keep_alive = '10m'
    format = $kbSchema
    options = @{num_ctx = $ContextTokens; num_predict = $OutputTokens; temperature = 0; num_gpu = $GpuLayers}
    messages = @(
        @{role = 'system'; content = 'You are a local Python implementation worker. Produce complete file contents as JSON matching the schema. Follow the supplied contract exactly. You do not execute commands or change files. The cloud orchestrator reviews your proposed files and runs tests. Do not include markdown fences in file contents.'},
        @{role = 'user'; content = $kbTask}
    )
} | ConvertTo-Json -Depth 20
$kbResult = Invoke-RestMethod -Uri 'http://localhost:11434/api/chat' -Method Post -ContentType 'application/json' -Body ([System.Text.Encoding]::UTF8.GetBytes($kbBody)) -TimeoutSec 600
# Retain local evidence even when structured output is invalid or incomplete.
$kbResult | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath ($OutputPath + '.envelope.json') -Encoding UTF8
$kbProposal = $kbResult.message.content | ConvertFrom-Json
if ($null -eq $kbProposal.files -or $null -eq $kbProposal.notes) { throw 'Worker did not return the required proposal schema.' }
$kbProposal | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $OutputPath -Encoding UTF8
Write-Output ('Local worker proposed ' + $kbProposal.files.Count + ' files; output: ' + $OutputPath)
