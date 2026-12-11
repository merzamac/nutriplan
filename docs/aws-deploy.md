# Despliegue Cloud-Native en AWS (OIDC + ECR + Lambda + S3/CloudFront)

Esta guia deja operativos el bootstrap de confianza **GitHub OIDC** y la pila de produccion definida en `infra/oidc-bootstrap.yaml` e `infra/app-stack.yaml`.

## 1. Prerrequisitos recomendados (FinOps)

1. Activar **MFA** en la cuenta raiz y trabajar con un usuario IAM administrativo (no root) en `aws configure`.
2. Configurar una alerta en **AWS Budgets** por **$1 USD** mensual antes de desplegar.
3. Crear un cluster gratuito en **MongoDB Atlas (M0, `us-east-1`)** y permitir acceso de red temporal o VPC/IP según corresponda para AWS Lambda.

## 2. Bootstrap OIDC y repositorio ECR (una sola vez)

```powershell
aws cloudformation deploy `
  --region us-east-1 `
  --stack-name nutriplan-oidc-bootstrap `
  --template-file infra/oidc-bootstrap.yaml `
  --capabilities CAPABILITY_NAMED_IAM `
  --parameter-overrides GitHubOrg=TU_USUARIO_GITHUB GitHubRepo=nutriplan
```

Obtener los valores de salida:

```powershell
aws cloudformation describe-stacks `
  --region us-east-1 `
  --stack-name nutriplan-oidc-bootstrap `
  --query "Stacks[0].Outputs"
```

## 3. Configuracion en GitHub (`Settings -> Environments -> production`)

Crea el entorno `production` (opcionalmente con **Required reviewers** para aprobar despliegues) y configura:

| Tipo | Nombre | Valor |
|---|---|---|
| Variable | `AWS_REGION` | `us-east-1` |
| Variable | `ECR_REPOSITORY` | `nutriplan-backend` (salida `EcrRepositoryName`) |
| Variable | `CLOUDFORMATION_STACK` | `nutriplan-prod` |
| Variable | `LLM_PROVIDER` | `gemini` o `openrouter` |
| Secret | `AWS_ROLE_ARN` | Salida `DeployRoleArn` |
| Secret | `MONGO_URI` | URI `mongodb+srv://...` de MongoDB Atlas |
| Secret | `GEMINI_API_KEY` | Clave de Google AI Studio (opcional) |
| Secret | `OPENROUTER_API_KEY` | Clave de OpenRouter (opcional) |

### Carga automatica desde `.env`

Si prefieres no copiar valores a mano, instala GitHub CLI, autenticate y ejecuta:

```powershell
winget install --id GitHub.cli
gh auth login
uv run --project backend python scripts/push_github_secrets.py --dry-run
uv run --project backend python scripts/push_github_secrets.py
```

El script lee `.env` y publica solo las claves presentes, sin imprimir sus
valores. Omite `MONGO_URI` si apunta a `localhost`.

## 4. Primer despliegue

1. Haz `git push -u origin main`: `ci.yml` validara `ruff`, `mypy`, `pytest`, `catalog.json`, el banco de evaluacion y el build Docker.
2. Ejecuta `cd.yml` manualmente desde `Actions -> CD -> Run workflow` (el disparo automatico tras CI queda comentado hasta completar esta configuracion; descomenta `workflow_run` en `.github/workflows/cd.yml` para habilitarlo).
3. Una vez desplegado, siembra el catalogo en Atlas si prefieres poblarlo por adelantado (aunque el backend tambien siembra `foods` automaticamente si la coleccion esta vacia):

```powershell
$env:MONGO_URI="mongodb+srv://..."
uv run --project backend python scripts/seed_mongo.py
```
