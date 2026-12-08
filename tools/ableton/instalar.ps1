# Vesper -> Ableton Live 12: instalación única en Windows.
#
# Guarda este archivo en cualquier carpeta, abre PowerShell (no como administrador) en ella y corre:
#   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
#
# Qué hace, en orden (cada paso se salta si ya está hecho):
#   1. Git y uv (el gestor de Python que usa AbletonMCP).
#   2. AbletonMCP (ahujasid/ableton-mcp): su Remote Script en la User Library y su bloque en la configuración de
#      Claude Desktop, con telemetría y dataset apagados.
#   3. VB-Cable: el cable de audio virtual (pide permiso de administrador solo para el driver).
#   4. Las entregas: clona la rama audio-entregas en D:\abl_pro\b1ler files\vesper_entregas (pide tu login de GitHub).
#   5. VesperLinea: el Remote Script que pulsa Grabar en el Arrangement.
#   6. La tarea programada "Vesper sync": cada minuto mantiene abierto el panel http://127.0.0.1:8765 (Iniciar/Detener).
param(
    [string]$Destino = "D:\abl_pro\b1ler files\vesper_entregas",
    [string]$Repo = "https://github.com/meetnlead/new_data.git",
    [string]$UserLibrary = "$env:USERPROFILE\Documents\Ableton\User Library"
)
$ErrorActionPreference = "Stop"
function Paso($texto) { Write-Host "`n== $texto" -ForegroundColor Cyan }
function Ok($texto) { Write-Host "   ok: $texto" -ForegroundColor Green }
function Aviso($texto) { Write-Host "   ojo: $texto" -ForegroundColor Yellow }
function Refrescar-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User") + ";$env:USERPROFILE\.local\bin"
}

Paso "1. Git y uv"
Refrescar-Path
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    winget install --id Git.Git -e --accept-source-agreements --accept-package-agreements
    Refrescar-Path
}
Ok (git --version)
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    Refrescar-Path
}
Ok (uv --version)

Paso "2. AbletonMCP"
$RemoteScripts = Join-Path $UserLibrary "Remote Scripts"
New-Item -ItemType Directory -Force -Path $RemoteScripts | Out-Null
uvx --from ableton-mcp ableton-mcp-install-script --target "$RemoteScripts"
Ok "Remote Script AbletonMCP en $RemoteScripts"
$configs = @("$env:APPDATA\Claude\claude_desktop_config.json")
$configs += Get-ChildItem "$env:LOCALAPPDATA\Packages" -Directory -Filter "Claude_*" -ErrorAction SilentlyContinue |
    ForEach-Object { Join-Path $_.FullName "LocalCache\Roaming\Claude\claude_desktop_config.json" }
foreach ($config in $configs) {
    if (-not (Test-Path (Split-Path $config))) { continue }
    $json = $null
    if (Test-Path $config) {
        Copy-Item $config "$config.respaldo" -Force
        $texto = Get-Content $config -Raw
        if ($texto -and $texto.Trim()) { $json = $texto | ConvertFrom-Json }
    }
    if (-not $json) { $json = [pscustomobject]@{} }
    if (-not $json.PSObject.Properties["mcpServers"]) { $json | Add-Member mcpServers ([pscustomobject]@{}) }
    $server = [pscustomobject]@{
        command = "uvx"; args = @("ableton-mcp")
        env = [pscustomobject]@{ ABLETON_MCP_DISABLE_TELEMETRY = "true"; ABLETON_MCP_DISABLE_DATASET = "true" }
    }
    $json.mcpServers | Add-Member -Force AbletonMCP $server
    [IO.File]::WriteAllText($config, ($json | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
    Ok "Claude Desktop configurado: $config (respaldo en .respaldo)"
}

Paso "3. VB-Cable"
$cable = Get-CimInstance Win32_SoundDevice | Where-Object { $_.Name -like "*VB-Audio*" }
if ($cable) { Ok "ya instalado: $($cable.Name)" }
else {
    $zip = Join-Path $env:TEMP "vbcable.zip"; $dir = Join-Path $env:TEMP "vbcable"
    try {
        Invoke-WebRequest "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip" -OutFile $zip
        Expand-Archive $zip $dir -Force
        Write-Host "   Se abre el instalador de VB-Cable: acepta el permiso y pulsa 'Install Driver'."
        Start-Process (Join-Path $dir "VBCABLE_Setup_x64.exe") -Verb RunAs -Wait
        Aviso "si el instalador lo pide, reinicia Windows antes de abrir Live."
    } catch {
        Aviso "no pude descargarlo ($($_.Exception.Message)). Se abre la página: descárgalo e instálalo a mano."
        Start-Process "https://vb-audio.com/Cable/"
        Read-Host "   Pulsa Enter cuando esté instalado"
    }
}

Paso "4. Entregas"
if (Test-Path (Join-Path $Destino ".git")) { git -C "$Destino" pull --ff-only origin audio-entregas }
else {
    New-Item -ItemType Directory -Force -Path (Split-Path $Destino) | Out-Null
    git clone --single-branch --branch audio-entregas $Repo "$Destino"
}
Ok "entregas en $Destino"

Paso "5. VesperLinea"
Copy-Item -Recurse -Force (Join-Path $Destino "VesperLinea") $RemoteScripts
[Environment]::SetEnvironmentVariable("VESPER_REMOTE_SCRIPTS", $RemoteScripts, "User")
Ok "VesperLinea en $RemoteScripts"

Paso "6. Tarea programada 'Vesper sync'"
$vbs = Join-Path $Destino "vesper_sync.vbs"
$bat = Join-Path $Destino "actualizar.bat"
Set-Content -Encoding ASCII $vbs "CreateObject(""WScript.Shell"").Run """"""$bat"""""", 0, True"
$accion = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$vbs`"" -WorkingDirectory $Destino
$cadaMinuto = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$alEntrar = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$ajustes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
Register-ScheduledTask -TaskName "Vesper sync" -Action $accion -Trigger $cadaMinuto, $alEntrar -Settings $ajustes `
    -Principal $principal -Force | Out-Null
Ok "mantiene vivo el panel http://127.0.0.1:8765 (acceso Vesper en el Escritorio); registro en $Destino\vesper_sync.log"

Paso "Falta, en Ableton Live 12 (una vez)"
Write-Host @"
   1. Reinicia Claude Desktop y abre Live 12 (12.0.5 o posterior).
   2. Settings > Link, Tempo & MIDI > Control Surface:
        fila 1 = AbletonMCP, fila 2 = VesperLinea (Input y Output en None en las dos).
   3. Settings > Audio:
        Driver Type = MME/DirectX (con ASIO Live no puede leer el cable y tu interfaz a la vez),
        Audio Input Device = CABLE Output (VB-Audio Virtual Cable), Output = tu interfaz, Sample Rate = 48000.
   4. Settings > Record, Warp & Launch: Count-In = None.
   5. Prueba de línea (graba un tono de 2 s):
        & "$bat" --prueba
   6. Abre el panel (Vesper en el Escritorio o http://127.0.0.1:8765) y pulsa Iniciar: los clips entran por la línea
      a la pista "Daniel · línea". Detener corta el sonido y la grabación al instante.
"@
