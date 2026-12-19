# SecureCode

Plataforma GRC (*Governance, Risk, and Compliance*) para la evaluación continua y automatizada de controles de seguridad en repositorios de código fuente (SCM).

Desarrollada mediante metodología **SDD (Specification-Driven Development)**, arquitectura hexagonal y principios FinOps.

---

## Capacidades Implementadas

- **GH-001 (Branch Protection Required Approvals & Stale Dismissal)**: Motor de evaluación determinista con umbrales estrictos de aprobación por pares y descarte de aprobaciones obsoletas.
- **GH-002 (Protección efectiva de la rama predeterminada, v3)**: verifica PR obligatorio y al menos una revisión, con evidencia completa y sin bypass no acotado observable. La consola usa `POST /api/v2/evaluations/gh-002`; la API v1 permanece compatible con el control histórico.
- **GH-003 (Signed Commits Required)**: Motor de evaluación determinista que verifica si la rama auditada exige commits firmados.
- **Adaptadores GitHub REST API**: Adquisición y normalización de evidencia en tiempo real con degradación elegante ante estados no observables (*tri-state*: `PASS`, `FAIL`, `UNKNOWN`).
- **Persistencia auditable en PostgreSQL**: Almacenamiento auditable con trazabilidad criptográfica (hashing canónico SHA-256 de evidencia cruda), integridad referencial estricta y migraciones versionadas con Alembic.
- **Autenticación y Seguridad**: Hashing de contraseñas con Argon2id, JWT HS256 con `jti` único y sesiones revocables en PostgreSQL, cookie HttpOnly y token CSRF para la consola web, Bearer para clientes API, logout y logout-all, revocación automática al cambiar contraseña o desactivar cuentas, validación de usuarios activos, vinculación de auditoría `requested_by_user_id`, CORS sin credenciales y cabeceras de seguridad para navegador.
- **Autorización y Auditoría**: tres roles explícitos: `platform_admin` para operación interna de SecureCode, `organization_owner` para gestionar una empresa cliente y `analyst` para evaluar repositorios autorizados. Cada empresa queda aislada por membresías y autorizaciones normalizadas como `owner/repo`.
- **Frontend SPA Minimalista (Estilo Gemini/ChatGPT)**: Interfaz web oscura/clara sin dependencias pesadas, con selector de controles, visor de evidencia en tiempo real, copia de hash SHA-256, telemetría del sistema, simulación en Sandbox y panel FinOps.
- **Contenedorización para Producción**: `Dockerfile` multi-stage basado en `python:3.11-slim`, sin compilador en runtime, con usuario no privilegiado (`appuser`, UID 10001); Compose ejecuta la API con filesystem de sólo lectura, sin capacidades Linux y sin escalamiento de privilegios.

---

## Métricas de Calidad y Verificación

- **Suite de Pruebas**: la cifra vigente se obtiene exclusivamente ejecutando `pytest -q`; no se publica un total fijo en el README porque evoluciona con cada control y migración.
- **Cobertura de Código**: se mide en CI con `pytest-cov`; consulte el artefacto de la ejecución vigente, no una cifra histórica.
- **Rendimiento de Carga (Locust)**: la evidencia ES2 histórica no representa capacidad de producción. Existe una medición local posterior de 900 evaluaciones con simulador loopback, registrada en `docs/evidence/2026-11-13/`; no mide GitHub, Cloud Run ni costos cloud reales.

---

## Validación de GH-002 v3 — 2026-12-19

- Implementación integrada en el producto: [PR #35](https://github.com/Medalcode/SecureCode/pull/35) y pruebas simuladas de origen organizacional y SSO en [PR #36](https://github.com/Medalcode/SecureCode/pull/36).
- Benchmark externo al repositorio del producto: [GroundTruth, commit 996d858](https://github.com/forgerb/SecureCode-GroundTruth/commit/996d8584f1520e5e6125b8f5784ef7a31f50becd), [CI](https://github.com/forgerb/SecureCode-GroundTruth/actions/runs/49717276511). El benchmark v2 conserva 208/208 casos (105 GH-001, 100 GH-002 legado y 3 GH-003). Para GH-002 v3 se registran 15/15 casos de dominio, 20/20 HTTP simulados y 9/9 del piloto en las revisiones de producto fijadas por ese benchmark. El benchmark histórico v1 registra 191/205 coincidencias; sus 14 discrepancias GH-001 se conservan y no se reetiquetan.
- Alcance: las pruebas simuladas y el piloto no acreditan validación integral de rulesets organizacionales y SSO reales. No se ha medido una comparación con la línea base manual ni se dispone de revisión externa independiente. La separación de repositorios aporta trazabilidad, no independencia del evaluador.
- La integración de código y el CI no acreditan despliegue. La última revisión servida en Cloud Run debe comprobarse por separado, con identificación inequívoca de la imagen y pruebas de humo.

Para la semántica y límites del control, consultar [GH-002 v3](docs/specs/GH-002-V3.md).

---

## Ejecución Rápida

### Opción 1: Docker Compose — Entorno Local

> [!IMPORTANT]
> Docker Compose requiere que las variables de entorno estén configuradas **antes** de iniciar los contenedores. El archivo `docker-compose.yml` **no contiene credenciales** y fallará explícitamente si alguna variable obligatoria falta.

```bash
# 1. Clonar repositorio
git clone https://github.com/Medalcode/SecureCode.git
cd SecureCode

# 2. Crear archivo .env a partir de la plantilla
cp .env.example .env
# Editar .env con tus valores reales (nunca commitear .env)

# 3. Iniciar servicios
docker compose up --build -d

# 4. Aplicar migraciones de base de datos (ver sección Alembic más abajo)
docker compose exec api alembic upgrade head

# 5. Crear usuario inicial (sin contraseña en CLI)
docker compose exec api sh -c "SEED_USER_EMAIL=operator@securecode.cl SEED_USER_PASSWORD=<contraseña_segura> python scripts/seed_user.py"
```

> El semillero sólo crea el primer `platform_admin` interno. Las empresas clientes se registran mediante `POST /api/v1/auth/register`, que crea su `organization_owner`; éste crea las cuentas `analyst` y autoriza sus repositorios desde **Mi Organización**. La migración de tres roles convierte `admin` a `platform_admin` y `auditor` a `analyst`.

Acceder: **`http://localhost:8000/`** | Swagger: **`http://localhost:8000/docs`**

---

### Opción 2: Entorno Local Python

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows
# source .venv/bin/activate          # Linux/macOS

pip install -e .

# Configurar variables mínimas
cp .env.example .env
# Editar .env: DATABASE_URL, JWT_SECRET_KEY

python -m uvicorn securecode.api.app:app --host 0.0.0.0 --port 8000 --reload
```

---

## Migraciones de Base de Datos (Alembic)

> [!IMPORTANT]
> Las migraciones **nunca se ejecutan automáticamente** al arrancar el contenedor. Son una operación deliberada y separada del ciclo de vida del servicio.

**Propósito de la separación:**
- En entornos con múltiples réplicas (Cloud Run), ejecutar migraciones DDL al arranque puede provocar bloqueos (`AccessExclusiveLock`) si varias instancias intentan migrar simultáneamente.
- Desacoplar migraciones permite controlar exactamente cuándo y cómo se aplican los cambios de esquema.

### Aplicar migraciones — Local

```bash
# Con Docker Compose (base de datos 'db' debe estar arriba y sana)
docker compose exec api alembic upgrade head

# Sin Docker (requiere DATABASE_URL en entorno)
DATABASE_URL=postgresql://user:pass@host:5432/db alembic upgrade head
```

### Aplicar migraciones — Cloud Run Job (Producción)

```bash
# Crear el job de migración (sólo la primera vez)
gcloud run jobs create securecode-migrate \
  --image <REGION>-docker.pkg.dev/<PROJECT_ID>/securecode/securecode:latest \
  --command "alembic" \
  --args "upgrade,head" \
  --set-secrets "DATABASE_URL=securecode-db-url:latest" \
  --region us-central1

# Ejecutar migraciones (antes de cada despliegue con cambios de esquema)
gcloud run jobs execute securecode-migrate --wait --region us-central1
```

### Revertir esquema (rollback de base de datos)

> [!WARNING]
> El **rollback de aplicación** (redirigir tráfico a una revisión anterior de Cloud Run) y el **rollback de base de datos** (Alembic `downgrade`) son operaciones **independientes y distintas**.
> Revertir la aplicación **no** revierte automáticamente el esquema. Si el nuevo esquema es incompatible con la versión anterior de la aplicación, se deben coordinar ambos rollbacks explícitamente.

```bash
# Ver revisión actual en la base de datos
alembic current

# Revertir una versión
alembic downgrade -1

# Revertir a una revisión específica
alembic downgrade <revision_id>
```

### Validación de entorno e instalación limpia

El arranque de la API valida la configuración obligatoria antes de aceptar tráfico. La validación verifica `APP_ENV`, `DATABASE_URL`, `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `CORS_ORIGINS`, parámetros de bloqueo de inicio de sesión y coherencia de secretos opcionales. Los mensajes de error no incluyen valores sensibles.

```bash
# Validar el entorno actual sin imprimir secretos
python scripts/validate_environment.py

# Validar una instalación PostgreSQL vacía desde cero
python scripts/validate_fresh_install.py --database-url "$DATABASE_URL"
```

`validate_fresh_install.py` aplica todas las migraciones hasta `d4e9f1a2b3c4`, ejecuta `alembic check`, verifica 18 tablas, índices y restricciones, inserta datos de prueba aislados y confirma integridad referencial y unicidad multiempresa. La revisión actual de Alembic es `d4e9f1a2b3c4`.

La verificación E2E de la consola con Playwright se ejecuta con `python scripts/run_browser_session_e2e.py`; valida cookies HttpOnly, CSRF, rechazo de solicitudes sin token/origen y logout con revocación.

### Respaldo y recuperación verificable

Los scripts operan solo contra PostgreSQL aislado de pruebas: requieren entorno explícito `test`, host `loopback`, nombres de base permitidos y URLs entregadas por variables de entorno (`BACKUP_SOURCE_DATABASE_URL` y `RESTORE_TARGET_DATABASE_URL`). Ninguna contraseña se acepta como argumento ni se escribe en artifacts, manifiestos o evidencia.

```bash
# Crear respaldo custom-format con manifiesto, SHA-256 y huellas por tabla
python scripts/backup_postgres.py create --allowed-database <base_de_pruebas> --output-dir backups

# Verificar artifact antes de cualquier uso
python scripts/backup_postgres.py verify --backup backups/<archivo>.backup --manifest backups/<archivo>.backup.manifest.json

# Restaurar en una base nueva securecode_restore_*, sin sobrescritura
python scripts/restore_postgres.py --backup backups/<archivo>.backup --manifest backups/<archivo>.backup.manifest.json --confirm RESTORE_TO_ISOLATED_TEST_DATABASE

# Verificación integral con dos organizaciones sintéticas, respaldo, restauración y comparación
python scripts/verify_backup_restore.py --output-dir artifacts/backup-verification
```

El detalle de políticas, RPO/RTO propuestos, responsabilidades, incidentes y automatización cloud no activada está en [docs/manuals/05-respaldos-y-recuperacion.md](docs/manuals/05-respaldos-y-recuperacion.md).

---

## Guía de Despliegue Seguro en Google Cloud Run

### Lista de verificación antes de producción

- Definir `APP_ENV=production`, `CORS_ORIGINS` con los dominios HTTPS exactos y `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` según la política de sesión.
- Inyectar `DATABASE_URL`, `JWT_SECRET_KEY`, `GITHUB_TOKEN`, `RESEND_API_KEY` y las credenciales del usuario inicial exclusivamente desde Secret Manager.
- Para confirmar correos y recuperar contraseñas, verificar primero el remitente en Resend y definir `RESEND_FROM_EMAIL`, `PUBLIC_APP_URL` (URL HTTPS pública) y `EMAIL_VERIFICATION_REQUIRED=true`. Los enlaces son de un solo uso; la verificación vence en 24 horas y la recuperación en 30 minutos por defecto.
- Ejecutar `python scripts/validate_environment.py` con la configuración de la revisión candidata; la API también lo ejecuta en el arranque.
- Ejecutar `alembic upgrade head` como Job antes de transferir tráfico y confirmar `alembic check` sin deriva.
- Crear el usuario inicial con una contraseña única y conservar sólo el hash Argon2id; no existe acceso de demostración en producción.
- Confirmar `/health`, el inicio de sesión y una evaluación autenticada en la revisión candidata antes de mover tráfico.
- Configurar TLS, dominio y WAF/rate limiting en el balanceador o proveedor. La API aplica además un bloqueo persistente configurable tras intentos fallidos (`LOGIN_MAX_FAILURES=5`, `LOGIN_WINDOW_SECONDS=900`); el WAF sigue siendo necesario para limitar abuso por IP antes de consumir Argon2id.

La interfaz no acepta ni guarda PATs de GitHub. La credencial de integración se configura sólo en el entorno del servidor y debe tener permisos mínimos de lectura.

### Prerrequisitos

1. Base de datos PostgreSQL accesible desde Cloud Run (Supabase o Cloud SQL, por ejemplo).
2. Migraciones aplicadas contra la base de datos de producción (ver sección anterior).
3. Secretos creados en Google Cloud Secret Manager.

### Paso 1: Crear secretos en Secret Manager

```bash
# JWT Secret (generar localmente, nunca compartir)
python -c "import secrets; print(secrets.token_hex(32))" | \
  gcloud secrets create securecode-jwt-secret --data-file=-

# Database URL (no incluir credenciales en el comando)
echo -n "postgresql://user:pass@host:6543/db?sslmode=require" | \
  gcloud secrets create securecode-db-url --data-file=-

# GitHub Token (PAT de grano fino, limitado a repositorios auditados, con Metadata: Read y Administration: Read)
echo -n "ghp_..." | \
  gcloud secrets create securecode-github-token --data-file=-
```

### Paso 2: Ejecutar migraciones antes del despliegue

```bash
gcloud run jobs execute securecode-migrate --wait --region us-central1
```

### Paso 3: Desplegar con `--set-secrets` (NO `--set-env-vars` para secretos)

```bash
gcloud run deploy securecode \
  --image <REGION>-docker.pkg.dev/<PROJECT_ID>/securecode/securecode:latest \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars "APP_ENV=production,PORT=8000,LOG_LEVEL=INFO,JWT_ALGORITHM=HS256,CORS_ORIGINS=https://securecode.example.com,LOGIN_MAX_FAILURES=5,LOGIN_WINDOW_SECONDS=900,TRUST_PROXY_HEADERS=true,EMAIL_VERIFICATION_REQUIRED=true,PUBLIC_APP_URL=https://<TU_URL_PUBLICA>,RESEND_FROM_EMAIL=SecureCode <no-reply@<TU_DOMINIO_VERIFICADO>>" \
  --set-secrets "DATABASE_URL=securecode-db-url:latest,JWT_SECRET_KEY=securecode-jwt-secret:latest,GITHUB_TOKEN=securecode-github-token:latest,RESEND_API_KEY=securecode-resend-api-key:latest" \
  --no-traffic \
  --tag candidate
```

> [!CAUTION]
> Nunca uses `--set-env-vars` para pasar secretos. Las variables de entorno configuradas así son visibles en la consola de Cloud Run, en los metadatos del servicio y en Cloud Logging. Usa siempre `--set-secrets`.

### Paso 4: Transferir tráfico tras validar

```bash
# Verificar que la revisión candidata responde correctamente
curl https://candidate---securecode-<hash>-uc.a.run.app/health
curl https://candidate---securecode-<hash>-uc.a.run.app/health/live
curl https://candidate---securecode-<hash>-uc.a.run.app/health/ready

# Transferir el 100% del tráfico
gcloud run services update-traffic securecode --to-latest --region us-central1
```

La aplicación emite logs JSON con `request_id` y contadores de baja cardinalidad por proceso. No se crean alertas ni exportadores automáticamente; la propuesta operacional está en [docs/manuals/06-observabilidad.md](docs/manuals/06-observabilidad.md).

### Paso 5: Validación de la revisión candidata

Configure los secretos protegidos de GitHub `CANDIDATE_SMOKE_USERNAME` y `CANDIDATE_SMOKE_PASSWORD`. Luego ejecute manualmente el workflow **Candidate Deployment Smoke Test** e indique la URL HTTPS etiquetada como `candidate` de Cloud Run. El workflow verifica salud, cabeceras, inicio de sesión, identidad y acceso al historial; publica un artefacto JSON sin credenciales.

También puede ejecutarse desde un entorno controlado:

```bash
SECURECODE_CANDIDATE_URL=https://candidate.example.run.app \
SMOKE_USERNAME=auditor@empresa.com \
SMOKE_PASSWORD='<contraseña>' \
python scripts/verify_candidate.py
```

No transfiera tráfico hasta que este smoke test y la migración Alembic del candidato finalicen correctamente.

### Rollback de Aplicación (< 30 segundos)

```bash
# Listar revisiones disponibles
gcloud run revisions list --service securecode --region us-central1

# Redirigir todo el tráfico a la revisión anterior
gcloud run services update-traffic securecode \
  --to-revisions <REVISION_ANTERIOR>=100 \
  --region us-central1
```

---

## Arquitectura del Proyecto

```
SecureCode/
├── .github/workflows/       # CI/CD: Tests, E2E, Docker Smoke Test
├── alembic/                 # Migraciones de esquema PostgreSQL
├── docs/specs/              # Especificaciones SDD (GH-001, GH-002, GH-003, DEPLOY-002)
├── docs/figures/            # Diagramas e imágenes del informe
├── rules/                   # Catálogo canónico de reglas JSON (GH-001, GH-002, GH-003)
├── scripts/                 # Semillero de usuarios, Locust, benchmarks
├── src/securecode/
│   ├── adapters/            # Adaptadores externos (GitHub REST API, PostgreSQL)
│   ├── api/                 # Endpoints FastAPI, esquemas Pydantic y seguridad JWT
│   ├── application/         # Casos de uso (evaluate_and_store)
│   ├── engine/              # Motor determinista de evaluación de reglas
│   ├── models/              # Modelos canónicos de evidencia y reglas
│   ├── ports/               # Interfaces / Puertos de repositorio
│   └── static/              # Frontend SPA (HTML5, CSS, Vanilla JS)
├── tests/                   # Suite de pruebas unitarias, integración y seguridad
├── Dockerfile               # Contenedor de producción multi-stage
├── docker-compose.yml       # Orquestación local (requiere .env externo)
└── pyproject.toml           # Configuración del proyecto y dependencias
```

---

## Licencia

Este proyecto se distribuye bajo la licencia MIT. Consulte el archivo LICENSE para más detalles.
