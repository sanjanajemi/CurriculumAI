# Generate fresh local secrets using the application image. Never overwrite .env.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '.env'
if (Test-Path -LiteralPath $target) {
    throw '.env already exists. Keep it and follow README.md to continue.'
}
$image = 'sanjanajemi/curriculumai-backend:demo-2026.11.07-1'
& docker pull $image
if ($LASTEXITCODE -ne 0) { throw 'Image pull failed. Check Docker Hub access and the published release tag.' }
$generated = & docker run --rm --network none --entrypoint python $image -c 'import json,secrets; from cryptography.fernet import Fernet; print(json.dumps({"DJANGO_SECRET_KEY":secrets.token_urlsafe(64),"CHAT_ENCRYPTION_KEY":Fernet.generate_key().decode(),"DB_PASSWORD":secrets.token_urlsafe(32)}))'
if ($LASTEXITCODE -ne 0) { throw 'Secret generation failed.' }
$keys = $generated | ConvertFrom-Json
$content = [IO.File]::ReadAllText((Join-Path $PSScriptRoot '.env.example'))
foreach ($name in @('DJANGO_SECRET_KEY', 'CHAT_ENCRYPTION_KEY', 'DB_PASSWORD')) {
    $content = [regex]::Replace($content, '(?m)^' + $name + '=.*$', $name + '=' + $keys.$name)
}
[IO.File]::WriteAllText($target, $content, [Text.UTF8Encoding]::new($false))
Write-Output 'Created private .env with fresh secrets. Set OPENAI_API_KEY and OPENAI_CHAT_MODEL privately before AI use.'
