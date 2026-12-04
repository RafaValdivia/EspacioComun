# =====================================================================
# EspacioComún · Escenario 27: dos sesiones reservan el mismo bloque al
# mismo tiempo; solo una se confirma (RNF10, tabla 30 del informe).
# La sesión A inserta y espera 3 segundos antes de confirmar; la sesión B
# intenta el mismo bloque, espera a A y es rechazada por reserva_sin_solape.
# Uso (desde la raíz del proyecto, con docker compose levantado):
#   pwsh -File db/prueba_concurrencia.ps1
# =====================================================================
param(
  [string]$Servicio = "db",
  [string]$Usuario = "postgres",
  [string]$Base = "espaciocomun"
)
# Los errores de psql llegan por stderr y se revisan explícitamente más abajo
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot

function Invoke-Psql([string]$Sql) {
  Push-Location $raiz
  try { $Sql | docker compose exec -T $Servicio psql -U $Usuario -d $Base -q -t -A -v ON_ERROR_STOP=1 2>&1 }
  finally { Pop-Location }
}

$preparacion = @"
WITH d AS (INSERT INTO departamento (torre, numero) VALUES ('Z', '2701') RETURNING id),
     u AS (INSERT INTO usuario (departamento_id, nombre, correo, rol, tipo_residente, estado, hash_contrasena, consentimiento_en)
           SELECT id, 'Concurrencia', 'concurrencia27@ejemplo.test', 'residente', 'propietario', 'activo',
                  '`$argon2id`$v=19`$m=65536,t=3,p=4`$c2FsdA`$aGFzaA', now() FROM d RETURNING id, departamento_id),
     e AS (INSERT INTO espacio (nombre, tipo, capacidad) VALUES ('Concurrencia 27', 'quincho', 10) RETURNING id)
SELECT e.id || '|' || u.departamento_id || '|' || u.id FROM e, u;
"@
$ids = ((Invoke-Psql $preparacion) | Select-Object -Last 1).ToString().Trim().Split('|')
$insertar = "INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por) VALUES " +
  "('{0}', '$($ids[0])', '$($ids[1])', '$($ids[2])', tstzrange(('2027-01-10'::date + time '13:00') AT TIME ZONE 'America/Santiago', ('2027-01-10'::date + time '16:00') AT TIME ZONE 'America/Santiago', '[)'), 'residente');"

try {
  $sesionA = Start-Job -ScriptBlock {
    param($raiz, $Servicio, $Usuario, $Base, $sql)
    Set-Location $raiz
    "BEGIN; $sql SELECT pg_sleep(3); COMMIT;" | docker compose exec -T $Servicio psql -U $Usuario -d $Base -q -t -A -v ON_ERROR_STOP=1 2>&1
  } -ArgumentList $raiz, $Servicio, $Usuario, $Base, ($insertar -f 'R-2099-0001')

  Start-Sleep -Milliseconds 1500
  $reloj = [System.Diagnostics.Stopwatch]::StartNew()
  $salidaB = Invoke-Psql ("BEGIN; " + ($insertar -f 'R-2099-0002') + " COMMIT;")
  $reloj.Stop()
  $salidaA = Receive-Job -Job $sesionA -Wait
  Remove-Job $sesionA

  $confirmadas = [int]((Invoke-Psql "SELECT count(*) FROM reserva WHERE espacio_id = '$($ids[0])' AND estado = 'confirmada';") | Select-Object -Last 1).ToString().Trim()
  $rechazoB = ($salidaB | Out-String) -match 'reserva_sin_solape'
  $espera = [math]::Round($reloj.Elapsed.TotalSeconds, 1)

  "Sesión A: " + ((($salidaA | Out-String).Trim()) -replace '\s+', ' ')
  "Sesión B: esperó $espera s; " + ((($salidaB | Out-String).Trim()) -replace '\s+', ' ')
  "Reservas confirmadas del bloque: $confirmadas"
  if ($rechazoB -and $confirmadas -eq 1) {
    "Escenario 27: Cumple (la sesión B fue rechazada por reserva_sin_solape; 1 reserva confirmada)"
    $codigo = 0
  } else {
    "Escenario 27: NO CUMPLE"
    $codigo = 1
  }
} finally {
  Invoke-Psql @"
DELETE FROM reserva WHERE espacio_id = '$($ids[0])';
DELETE FROM usuario WHERE id = '$($ids[2])';
DELETE FROM espacio WHERE id = '$($ids[0])';
DELETE FROM departamento WHERE id = '$($ids[1])';
"@ | Out-Null
}
exit $codigo
