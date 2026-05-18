# Phase 5: Azure Deployment — Design & Execution Blueprint

## Overview

Deploy the existing `mcp_server.py` as a self-hosted MCP server on Azure Functions (Flex Consumption) via `azd up`. The MCP server already exists, is tested, and supports both stdio and HTTP transports. No application logic changes are needed — this phase is purely infrastructure and configuration.

**Reference architecture**: [Azure-Samples/self-hosted-mcp-scaffold-python](https://github.com/Azure-Samples/self-hosted-mcp-scaffold-python)

**Hosting model**:

```text
Azure Functions (Flex Consumption, Linux, Python 3.12)
  └── Custom Handler  (configurationProfile: "mcp-custom-handler")
      └── python -m image_calibrator.mcp_server --http
          └── FastMCP (streamable-http, stateless, port 8000)
              └── calibrate_image tool
                  └── calibrate() from core library
```

---

## Decisions

| Decision                                     | Rationale                                                                                                                                                                            |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Adapt scaffold, don't reinvent               | The `self-hosted-mcp-scaffold-python` repo is the Microsoft-maintained canonical template. Adapting it avoids subtle IaC bugs and stays current with Azure Functions evolution.      |
| `configurationProfile: "mcp-custom-handler"` | Auto-configures HTTP forwarding, route prefix, catch-all route. Replaces manual settings.                                                                                            |
| Port 8000 hardcoded in `host.json`           | Matches FastMCP default. No code changes to `mcp_server.py`. Simple, explicit, works in both `func start` and deployed environments.                                                 |
| `DefaultAuthorizationLevel: "anonymous"`     | Base setting in `host.json`. Auth is handled above the Functions host layer (Easy Auth or function-key override via app settings). See Authentication section.                       |
| `FUNCTIONS_WORKER_RUNTIME: "python"`         | Uses Python stack for package deployment (pip install from `requirements.txt`). Custom handler profile handles execution via `mcp_server.py`.                                        |
| VNet enabled by default                      | Follows scaffold's secure-by-default pattern. Disableable via `azd env set VNET_ENABLED false`.                                                                                      |
| Three switchable auth modes                  | Entra ID (default), function key (for external AI platforms), anonymous (dev/test). Selected at deployment time via `azd env set AUTH_MODE <mode>`. See Authentication section.      |
| Function keys for external AI platforms      | Gemini, ChatGPT, and similar platforms may not support Entra OAuth. Function keys are the one acceptable case for credential-based access to the MCP endpoint.                       |
| Managed identity for all runtime access      | Function App accesses Storage and App Insights via user-assigned managed identity. No shared keys or connection strings stored. `allowSharedKeyAccess: false` on Storage Account.    |
| Function App endpoint is private by default  | When VNet is enabled, the Function App gets an inbound Private Endpoint and `publicNetworkAccess: Disabled`. Public access is opt-in via `azd env set PUBLIC_ENDPOINT_ENABLED true`. |

---

## Networking

The Function App endpoint visibility depends on VNet and public endpoint settings:

| VNet | `publicEndpointEnabled` | Function App endpoint              | Function → Storage              | Storage public access |
| ---- | ----------------------- | ---------------------------------- | ------------------------------- | --------------------- |
| on   | `false` (default)       | **Private** — VNet-only via PE     | Via private endpoint (10.0.x.x) | Disabled              |
| on   | `true`                  | **Public** HTTPS + outbound via PE | Via private endpoint (10.0.x.x) | Disabled              |
| off  | (ignored)               | **Public** HTTPS                   | Via public endpoint             | Enabled               |

When VNet is enabled (default), the Function App is **private by default**:

- An inbound Private Endpoint is created in the `private-endpoints-subnet`.
- `publicNetworkAccess` is set to `Disabled` on the Function App.
- The public `*.azurewebsites.net` URL returns 403 from outside the VNet.
- A Private DNS Zone (`privatelink.azurewebsites.net`) resolves the hostname to the private IP.

**Making the endpoint public** (for external AI platforms):

```bash
azd env set PUBLIC_ENDPOINT_ENABLED true
```

This sets `publicNetworkAccess: Enabled` on the Function App while keeping outbound Storage traffic on the private path. Use this when Gemini, ChatGPT, or other external clients need to reach the endpoint.

When VNet is disabled entirely (`azd env set VNET_ENABLED false`), the endpoint is always public and no private endpoints are created.

**External AI agent compatibility** (Gemini, ChatGPT, Azure AI Foundry, etc.):

- The endpoint speaks standard HTTP + JSON-RPC (MCP `streamable-http` transport).
- Any client that can issue HTTPS POST requests to the `/mcp` path can connect.
- Auth requirement depends on the selected auth mode (see Authentication section below).
- For external platforms: set `PUBLIC_ENDPOINT_ENABLED=true` + `AUTH_MODE=function-key`.

---

## Authentication

Three mutually exclusive auth modes are supported. The mode is selected at deployment time via a single parameter.

```bash
# Entra ID — default, no action needed
azd env set AUTH_MODE entra

# Function key — for external AI platforms (Gemini, ChatGPT)
azd env set AUTH_MODE function-key

# Anonymous — development/testing only
azd env set AUTH_MODE anonymous
```

| Mode                     | How to enable                        | Who authenticates    | Client header                             | Use case                                 |
| ------------------------ | ------------------------------------ | -------------------- | ----------------------------------------- | ---------------------------------------- |
| **Entra ID (Easy Auth)** | Default (or `AUTH_MODE=entra`)       | Azure AD / Entra ID  | `Authorization: Bearer <token>` (OAuth2)  | VS Code, Azure AI Foundry, Entra clients |
| **Function key**         | `azd env set AUTH_MODE function-key` | Azure Functions host | `x-functions-key: <key>` or `?code=<key>` | Gemini, ChatGPT, non-OAuth AI platforms  |
| **Anonymous**            | `azd env set AUTH_MODE anonymous`    | Nobody — open access | None required                             | Development / testing only               |

### Entra ID mode (default)

- App Service built-in auth ("Easy Auth") intercepts all requests before they reach the MCP server.
- Unauthenticated requests receive HTTP 401.
- VS Code handles the OAuth flow automatically when configured with pre-authorized client IDs.
- Azure AI Foundry agents connect via Entra ID natively.
- `DefaultAuthorizationLevel` remains `"anonymous"` in `host.json` — Easy Auth operates at the platform layer above the Functions host, so host-level key checks are unnecessary.

### Function key mode

- Easy Auth is **not** deployed.
- Bicep overrides `DefaultAuthorizationLevel` to `"function"` via the app setting `AzureFunctionsJobHost__customHandler__http__DefaultAuthorizationLevel`.
- Azure Functions automatically provisions host keys and function keys at deployment time.
- Clients must include the key via `x-functions-key: <key>` header or `?code=<key>` query parameter.
- Retrieve keys after deployment: `az functionapp keys list --name <app> --resource-group <rg>`.
- This is the **only mode where credentials are stored/shared** — an acceptable trade-off for external AI platform compatibility.

### Anonymous mode

- No authentication. Anyone with the URL can call the endpoint.
- Easy Auth is **not** deployed. `DefaultAuthorizationLevel` remains `"anonymous"`.
- Intended for development/testing only.

### How `DefaultAuthorizationLevel` interacts with auth modes

| Auth mode    | Easy Auth | `DefaultAuthorizationLevel` in `host.json` | Runtime override via app settings          |
| ------------ | --------- | ------------------------------------------ | ------------------------------------------ |
| Entra ID     | Enabled   | `"anonymous"`                              | None — Easy Auth handles it                |
| Function key | Disabled  | `"anonymous"`                              | Overridden to `"function"` via app setting |
| Anonymous    | Disabled  | `"anonymous"`                              | None                                       |

The `host.json` always ships with `"anonymous"` for local development convenience. In function-key mode, the Bicep deployment overrides this at runtime.

---

## External AI Platforms (ChatGPT, Gemini)

This section focuses on making the MCP endpoint reachable and usable by external AI platforms that typically cannot complete Entra ID OAuth flows.

### 1) Make the endpoint publicly reachable

External platforms must reach the Function App over public HTTPS.

- **If VNet is enabled (default)**, the endpoint is private unless explicitly opened:

```bash
azd env set PUBLIC_ENDPOINT_ENABLED true
```

- **If VNet is disabled** (`azd env set VNET_ENABLED false`), the endpoint is public by default.

### 2) Use function key auth for non-OAuth clients

The most compatible auth mode for external AI platforms is **function key**. Azure Functions accepts keys in the `x-functions-key` header or in the `?code=` query parameter. See [Work with access keys in Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/function-keys-how-to#manage-key-storage).

```bash
azd env set AUTH_MODE function-key
```

Key retrieval is documented in [Work with access keys in Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/function-keys-how-to#get-your-function-access-keys).

### 3) MCP server specifics on Azure Functions

Azure Functions hosts MCP servers as **custom handlers**. The `configurationProfile: "mcp-custom-handler"` setting in `host.json` auto-enables HTTP proxying, a catch-all route (`{*route}`), and an empty route prefix. This ensures `/mcp` is forwarded to the MCP server. See [Self-hosted remote MCP server on Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/self-hosted-mcp-servers#custom-handlers).

### 4) If OAuth is supported (optional)

If a client can complete OAuth flows, **Easy Auth** (Entra ID) is the most secure option. Microsoft documents that built-in authentication for MCP servers in Azure Functions implements the MCP authorization requirements (401 challenge and PRM document). See [Self-hosted remote MCP server on Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/self-hosted-mcp-servers#custom-handlers).

### 5) Operational guardrails

- Avoid anonymous auth for production. Use `function-key` or Entra ID.
- Consider access restrictions or API Management if you need IP allowlists or additional policy controls. See [Securing Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/security-concepts#secure-operation).

---

## Identity & Permissions

### Deployment identity

`azd up` authenticates using the **current Azure CLI identity** — whatever `az account show` returns. This is typically:

| Context               | Identity type                                                                  |
| --------------------- | ------------------------------------------------------------------------------ |
| Developer workstation | Interactive user (via `az login`)                                              |
| CI/CD pipeline        | Service principal (via `az login --service-principal`) or federated credential |

The deploying identity needs these permissions:

| Permission                                                         | Why                                                                        | Scope           |
| ------------------------------------------------------------------ | -------------------------------------------------------------------------- | --------------- |
| Create/manage resource groups                                      | Provision `rg-<env>`                                                       | Subscription    |
| Create resources (Function App, Storage, VNet, App Insights, etc.) | Standard IaC provisioning                                                  | Resource group  |
| Create Entra app registration                                      | Easy Auth setup (only when Entra auth enabled)                             | Azure AD tenant |
| Assign RBAC roles                                                  | Storage Blob Data Owner, Monitoring Metrics Publisher on created resources | Resource group  |

**Can anyone with an Azure subscription run `azd up`?**

Yes, provided they have the permissions above. On a personal subscription with Owner role, this works out of the box. On a corporate/locked-down tenant, Entra app registration may require admin consent — in that case, deploy with `azd env set AUTH_MODE function-key` or `azd env set AUTH_MODE anonymous` to skip the Entra app, or request the necessary tenant permissions.

### Runtime identity (Function App → Azure services)

The Function App uses a **user-assigned managed identity** for all runtime access. No credentials are stored in app settings.

| Access path                                          | Mechanism                                                               | Role assigned                |
| ---------------------------------------------------- | ----------------------------------------------------------------------- | ---------------------------- |
| Function App → Storage (blobs)                       | Managed identity + RBAC                                                 | Storage Blob Data Owner      |
| Function App → App Insights                          | Managed identity + RBAC                                                 | Monitoring Metrics Publisher |
| Function App → Storage (general AzureWebJobsStorage) | Managed identity via `AzureWebJobsStorage__credential: managedidentity` | (same blob role)             |

The Storage Account is created with `allowSharedKeyAccess: false` — shared keys are disabled entirely. All access is identity-based.

Local development uses Azurite (`AzureWebJobsStorage: "UseDevelopmentStorage=true"`) which does not require managed identity.

---

## Existing Resources & Configuration

### Using an existing resource group

The `infra/main.bicep` accepts a `resourceGroupName` parameter via `azd env set AZURE_RESOURCE_GROUP_NAME my-rg`. The subscription-scoped `resource rg 'Microsoft.Resources/resourceGroups@...'` declaration is **idempotent** — if the RG already exists, ARM simply updates tags/metadata; if it doesn't exist, ARM creates it. No `existing` keyword or conditional logic is needed. This works out of the box with the scaffold.

### Overriding resource names

`infra/main.bicep` exposes optional parameters for resource names. Any can be set via `azd env set`:

```bash
azd env set AZURE_RESOURCE_GROUP_NAME my-rg
azd env set MCP_SERVICE_NAME my-func-app
azd env set STORAGE_ACCOUNT_NAME mystorage
azd env set VNET_NAME my-vnet
```

When a name param is empty (default), a name is auto-generated using the abbreviation map + a unique token derived from subscription, environment name, and location.

### What `azd up` does

`azd up` = `azd provision` (runs Bicep) + `azd deploy` (pushes code). It is safe to re-run — Bicep deployments are idempotent. `azd down` deletes all created resources.

---

## File Inventory

### Files to CREATE

| File                                          | Purpose                                                   |
| --------------------------------------------- | --------------------------------------------------------- |
| `azure.yaml`                                  | azd service manifest                                      |
| `infra/main.bicep`                            | Subscription-scoped entry point; orchestrates all modules |
| `infra/abbreviations.json`                    | Resource name abbreviation map                            |
| `infra/app/mcp.bicep`                         | Flex Consumption Function App with custom handler         |
| `infra/app/rbac.bicep`                        | Managed identity role assignments (Storage, App Insights) |
| `infra/app/vnet.bicep`                        | Virtual network with PE + app subnets                     |
| `infra/app/functionapp-PrivateEndpoint.bicep` | Function App inbound private endpoint + DNS zone          |
| `infra/app/storage-PrivateEndpoint.bicep`     | Storage private endpoints + DNS zones                     |
| `infra/app/entra.bicep`                       | Entra ID app registration + federated identity            |
| `.vscode/mcp.json`                            | MCP server registrations for VS Code                      |

### Files to MODIFY

| File                  | Change                                                             |
| --------------------- | ------------------------------------------------------------------ |
| `host.json`           | Replace with `configurationProfile`-based config                   |
| `local.settings.json` | Change `FUNCTIONS_WORKER_RUNTIME` to `python`, remove `PYTHONPATH` |
| `.gitignore`          | Add exception for `.vscode/mcp.json`                               |
| `requirements.txt`    | Already correct — verify only                                      |

### Files to DELETE

| File/Directory     | Reason                                                      |
| ------------------ | ----------------------------------------------------------- |
| `azure_functions/` | Obsolete; custom handler doesn't use function.json bindings |

---

## File Specifications

### 1. `host.json` (modify)

Replace entire contents:

```json
{
  "version": "2.0",
  "configurationProfile": "mcp-custom-handler",
  "customHandler": {
    "description": {
      "defaultExecutablePath": "python",
      "arguments": ["-m", "image_calibrator.mcp_server", "--http"]
    },
    "http": {
      "DefaultAuthorizationLevel": "anonymous"
    },
    "port": 8000
  }
}
```

**Key differences from current**:

- Added `configurationProfile: "mcp-custom-handler"` — auto-configures HTTP proxy, catch-all route `{*route}`, empty route prefix
- Removed `logging` section — Application Insights configured via Bicep
- Removed `extensionBundle` — config profile handles extension requirements
- Removed `extensions.http.routePrefix` — handled by config profile
- Removed `enableForwardingHttpRequest` — handled by config profile
- Added `DefaultAuthorizationLevel: "anonymous"` — base setting for local dev; overridden at runtime in function-key mode (see Authentication section)
- Added `port: 8000` — matches FastMCP default; Functions host forwards requests to this port

### 2. `local.settings.json` (modify)

Replace entire contents:

```json
{
  "IsEncrypted": false,
  "Values": {
    "FUNCTIONS_WORKER_RUNTIME": "python",
    "AzureWebJobsStorage": "UseDevelopmentStorage=true",
    "AzureWebJobsFeatureFlags": "EnableMcpCustomHandlerPreview"
  }
}
```

**Changes from current**:

- `FUNCTIONS_WORKER_RUNTIME`: `"custom"` → `"python"` (Python stack for pip deployment; custom handler profile manages execution)
- Removed `PYTHONPATH` (not needed locally; set in Bicep app settings for Azure)

### 3. `azure.yaml` (create)

```yaml
name: image-calibrator
metadata:
  template: image-calibrator-mcp@0.0.1
services:
  mcp:
    project: .
    language: python
    host: function
```

**Notes**:

- `services.mcp` links to the Function App tagged with `azd-service-name: mcp` in Bicep
- `project: .` means azd deploys from repo root
- `language: python` ensures pip install from `requirements.txt`

### 4. `.vscode/mcp.json` (create)

```json
{
  "servers": {
    "image-calibrator-local": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "image-calibrator-mcp"]
    },
    "image-calibrator-remote": {
      "type": "http",
      "url": "https://<FUNCTION_APP_NAME>.azurewebsites.net/mcp"
    }
  }
}
```

**Notes**:

- `image-calibrator-local`: Uses stdio transport for local development. `uv run` activates the project's venv.
- `image-calibrator-remote`: Template for deployed server. User replaces `<FUNCTION_APP_NAME>` with the `SERVICE_MCP_NAME` output from `azd up`. Auth-mode specific configuration:
  - **Entra ID**: VS Code handles the OAuth flow automatically — no headers needed.
  - **Function key**: Add `"headers": { "x-functions-key": "<FUNCTION_KEY>" }` to the server config. Retrieve key via `az functionapp keys list`.
  - **Anonymous**: No headers needed.

### 5. `.gitignore` (modify)

Add exception for `.vscode/mcp.json`:

```gitignore
# IDE
.idea/
.vscode/
!.vscode/mcp.json
*.swp
*.swo
```

### 6. `requirements.txt` (verify — no changes needed)

Current content is correct:

```text
numpy>=1.26
opencv-python-headless>=4.9
pillow>=10.0
mcp[cli]>=1.0
```

`opencv-python-headless` is already specified (no GUI deps on Linux Function host).

### 7. `azure_functions/` (delete entire directory)

Remove `azure_functions/__init__.py`, `azure_functions/function.json`, and `azure_functions/__pycache__/`. The custom handler profile doesn't use function.json bindings.

---

## Bicep Infrastructure Specifications

All Bicep modules follow the [self-hosted-mcp-scaffold-python](https://github.com/Azure-Samples/self-hosted-mcp-scaffold-python) reference architecture. The agent should fetch each file from the scaffold's `infra/` directory and apply the customizations noted below.

### Source mapping

| Target file                                   | Source (scaffold repo `infra/` path)               | Modifications                                                                                                                                                                                                                                       |
| --------------------------------------------- | -------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `infra/main.bicep`                            | `infra/main.bicep`                                 | Expand `@allowed` location list; add `authMode` param; add `publicEndpointEnabled` param; conditionally deploy Entra, override `DefaultAuthorizationLevel`, create Function App PE; add `PYTHONPATH` and `AzureWebJobsFeatureFlags` to app settings |
| `infra/abbreviations.json`                    | `infra/abbreviations.json`                         | None — use as-is                                                                                                                                                                                                                                    |
| `infra/app/mcp.bicep`                         | `infra/app/mcp.bicep`                              | None — use as-is                                                                                                                                                                                                                                    |
| `infra/app/rbac.bicep`                        | `infra/app/rbac.bicep`                             | None — use as-is                                                                                                                                                                                                                                    |
| `infra/app/vnet.bicep`                        | `infra/app/vnet.bicep`                             | None — use as-is                                                                                                                                                                                                                                    |
| `infra/app/functionapp-PrivateEndpoint.bicep` | Based on `infra/app/storage-PrivateEndpoint.bicep` | Adapt for `Microsoft.Web/sites` + `privatelink.azurewebsites.net` DNS zone. Same AVM PE + DNS modules.                                                                                                                                              |
| `infra/app/storage-PrivateEndpoint.bicep`     | `infra/app/storage-PrivateEndpoint.bicep`          | None — use as-is                                                                                                                                                                                                                                    |
| `infra/app/entra.bicep`                       | `infra/app/entra.bicep`                            | None — use as-is                                                                                                                                                                                                                                    |

### Customizations to `infra/main.bicep`

The scaffold's `main.bicep` has a limited location list (`eastasia, northeurope, westus2`). Use the expanded list from the [mcp-sdk-functions-hosting-python](https://github.com/Azure-Samples/mcp-sdk-functions-hosting-python) repo's `infra/main.bicep`, which includes all Flex Consumption-supported regions.

Additionally, ensure the `mcp` module invocation includes these app settings (from the scaffold):

```bicep
appSettings: {
  PYTHONPATH: '/home/site/wwwroot/.python_packages/lib/site-packages'
  AzureWebJobsFeatureFlags: 'EnableMcpCustomHandlerPreview'
}
```

Add an `authMode` parameter to control the three auth modes:

```bicep
@description('Authentication mode: entra (default), function-key, or anonymous')
@allowed(['entra', 'function-key', 'anonymous'])
param authMode string = 'entra'

var useEntraAuth = authMode == 'entra'
var useFunctionKeyAuth = authMode == 'function-key'
```

Add a `publicEndpointEnabled` parameter for inbound access control:

```bicep
@description('When true, the Function App endpoint is publicly reachable even with VNet enabled')
param publicEndpointEnabled bool = false
```

Conditional logic:

- Wrap the `entraApp` module call in `if (useEntraAuth)`.
- Conditionally pass auth params to the `mcp` module only when `useEntraAuth`.
- When `useFunctionKeyAuth`, add the app setting override `AzureFunctionsJobHost__customHandler__http__DefaultAuthorizationLevel: 'function'` to the Function App.
- When `authMode == 'anonymous'`, no extra auth settings — `DefaultAuthorizationLevel` stays `"anonymous"`, no Easy Auth.
- When `vnetEnabled && !publicEndpointEnabled`, deploy `app/functionapp-PrivateEndpoint.bicep` and pass `publicNetworkAccess: 'Disabled'` to the `mcp` module.
- When `vnetEnabled && publicEndpointEnabled`, skip the Function App PE and pass `publicNetworkAccess: 'Enabled'`.

### Module interfaces (for verification)

#### `infra/main.bicep`

**Scope**: `subscription`

**Key parameters**:

- `environmentName` (string, required) — used for resource naming
- `location` (string, required) — Azure region
- `vnetEnabled` (bool, default `true`)
- `publicEndpointEnabled` (bool, default `false`) — when `true` + VNet enabled, sets `publicNetworkAccess: Enabled`
- `authMode` (string, default `'entra'`) — `'entra'`, `'function-key'`, or `'anonymous'`
- `preAuthorizedClientIds` (string) — comma-separated client app IDs (Entra mode only)
- `principalId` (string) — user identity for RBAC (dev/test)

**Resources orchestrated**:

1. Resource Group
2. User-Assigned Managed Identity (AVM module)
3. App Service Plan (Flex Consumption FC1, AVM module)
4. Entra App Registration (conditional on `authMode == 'entra'`)
5. Function App via `app/mcp.bicep`
6. Storage Account (AVM module, blob-only)
7. RBAC assignments via `app/rbac.bicep`
8. VNet via `app/vnet.bicep` (conditional on `vnetEnabled`)
9. Function App Private Endpoint via `app/functionapp-PrivateEndpoint.bicep` (conditional on `vnetEnabled && !publicEndpointEnabled`)
10. Storage Private Endpoints via `app/storage-PrivateEndpoint.bicep` (conditional on `vnetEnabled`)
11. Log Analytics Workspace (AVM module)
12. Application Insights (AVM module)

**Key outputs**:

- `SERVICE_MCP_NAME`, `SERVICE_MCP_DEFAULT_HOSTNAME`, `AZURE_FUNCTION_NAME`
- `APPLICATIONINSIGHTS_CONNECTION_STRING`, `AZURE_LOCATION`, `AZURE_TENANT_ID`
- Entra outputs (conditional): `ENTRA_APPLICATION_ID`, `ENTRA_IDENTIFIER_URI`, etc.

#### `infra/app/mcp.bicep`

**Key parameters**:

- `name`, `location`, `tags`
- `appServicePlanId` — from App Service Plan module
- `runtimeName: 'python'`, `runtimeVersion: '3.12'`
- `storageAccountName`, `deploymentStorageContainerName`
- `identityId`, `identityClientId` — user-assigned managed identity
- `instanceMemoryMB: 2048`, `maximumInstanceCount: 100`
- `publicNetworkAccess` (string, `'Enabled'` or `'Disabled'`) — controls inbound access
- Auth params: `authClientId`, `authIdentifierUri`, `authExposedScopes`, `authTenantId`

**Resources**:

- Flex Consumption Function App (via AVM `br/public:avm/res/web/site:0.15.1`)
- App Service Authentication v2 settings (conditional)

**Key outputs**: `SERVICE_MCP_NAME`, `SERVICE_MCP_DEFAULT_HOSTNAME`, `AUTH_ENABLED`

#### `infra/app/rbac.bicep`

**Parameters**: `storageAccountName`, `appInsightsName`, `managedIdentityPrincipalId`, `userIdentityPrincipalId` (optional)

**Resources**: Storage Blob Data Owner, Monitoring Metrics Publisher role assignments

#### `infra/app/vnet.bicep`

**Parameters**: `vNetName`, `location`

**Resources**: VNet (AVM module) with two subnets: `private-endpoints-subnet` (10.0.1.0/24) and `app` (10.0.2.0/24, delegated to `Microsoft.App/environments`)

#### `infra/app/functionapp-PrivateEndpoint.bicep`

Same pattern as `storage-PrivateEndpoint.bicep`, adapted for the Function App.

**Parameters**: `virtualNetworkName`, `subnetName`, `resourceName` (Function App name), `resourceId` (Function App resource ID)

**Resources**:

- Private Endpoint for `Microsoft.Web/sites` (AVM `br/public:avm/res/network/private-endpoint:0.11.0`), `groupId: 'sites'`
- Private DNS Zone `privatelink.azurewebsites.net` (AVM `br/public:avm/res/network/private-dns-zone:0.7.1`)
- VNet link from DNS zone to VNet

#### `infra/app/storage-PrivateEndpoint.bicep`

**Parameters**: `virtualNetworkName`, `subnetName`, `resourceName` (storage account)

**Resources**: Private endpoints + DNS zones for blob (+ optional queue, table)

#### `infra/app/entra.bicep`

**Parameters**: `appUniqueName`, `appDisplayName`, `functionAppHostname`, `managedIdentityClientId`, `managedIdentityPrincipalId`, `preAuthorizedClientIds`

**Resources**: Entra App Registration, Service Principal, Federated Identity Credential

**AVM modules used across infra**:

- `br/public:avm/res/managed-identity/user-assigned-identity:0.4.1`
- `br/public:avm/res/web/serverfarm:0.1.1`
- `br/public:avm/res/web/site:0.15.1`
- `br/public:avm/res/storage/storage-account:0.8.3`
- `br/public:avm/res/operational-insights/workspace:0.7.0`
- `br/public:avm/res/insights/component:0.4.1`
- `br/public:avm/res/network/virtual-network:0.6.1`
- `br/public:avm/res/network/private-endpoint:0.11.0`
- `br/public:avm/res/network/private-dns-zone:0.7.1`

#### `infra/abbreviations.json`

Standard Azure abbreviation map used by `main.bicep` via `loadJsonContent('./abbreviations.json')`. Provides short prefixes for resource names (e.g., `"webSitesFunctions": "func-"`, `"storageStorageAccounts": "st"`, etc.).

---

## Execution Order

### Commit 1: `chore: remove obsolete azure_functions/ directory`

1. Delete `azure_functions/__init__.py`
2. Delete `azure_functions/function.json`
3. Delete `azure_functions/__pycache__/` (if tracked)

**Verify**: `azure_functions/` directory no longer exists.

### Commit 2: `feat: update host.json and local.settings.json for MCP custom handler profile`

1. Replace `host.json` with the content specified in §1 above
2. Replace `local.settings.json` with the content specified in §2 above

**Verify**: `func start` should start (requires Azurite running). The MCP server should launch as a custom handler on port 8000.

### Commit 3: `feat: add azure.yaml and infra scaffolding`

1. Create `azure.yaml` (§3 above)
2. Create `infra/abbreviations.json` — fetch from scaffold repo at `infra/abbreviations.json`
3. Create `infra/main.bicep` — fetch from scaffold repo at `infra/main.bicep`, apply customizations (expanded location list, `authMode` parameter with three-way conditional)

**Verify**: `az bicep build --file infra/main.bicep` should parse without errors (may warn about missing param values, which is expected).

### Commit 4: `feat: add Bicep modules for Flex Consumption deployment`

1. Create `infra/app/mcp.bicep` — fetch from scaffold repo
2. Create `infra/app/rbac.bicep` — fetch from scaffold repo
3. Create `infra/app/vnet.bicep` — fetch from scaffold repo
4. Create `infra/app/functionapp-PrivateEndpoint.bicep` — based on `storage-PrivateEndpoint.bicep`, adapted for `Microsoft.Web/sites`
5. Create `infra/app/storage-PrivateEndpoint.bicep` — fetch from scaffold repo
6. Create `infra/app/entra.bicep` — fetch from scaffold repo

**Verify**: `az bicep build --file infra/main.bicep` compiles successfully.

### Commit 5: `feat: add .vscode/mcp.json for MCP server testing`

1. Create `.vscode/mcp.json` (§4 above)
2. Update `.gitignore` to add `!.vscode/mcp.json` exception (§5 above)

**Verify**: `.vscode/mcp.json` appears in `git status` (not ignored). Clicking "Start" in VS Code MCP panel launches the local stdio server.

### Commit 6: `docs: update project plan for Phase 5 progress`

1. Update `docs/project-plan.md` — mark completed tasks in Phase 5 checklist (5.1–5.8)
2. Tasks 5.9–5.11 (testing) remain unchecked — require actual Azure deployment

---

## Testing Guidance (Post-Implementation)

### Local testing with `func start` (Task 5.9)

Prerequisites:

- Azure Functions Core Tools v4.5.0+
- Azurite running (`azurite --silent`)
- Local smoke test enabled (`MCP_LOCAL_SMOKE_TEST=1` in `local.settings.json`)

```bash
func start
```

Expected: Functions host starts, launches MCP server as custom handler. Send test request:

```bash
curl -X POST http://localhost:7071/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json" \
  -d '{"jsonrpc":"2.0","method":"tools/list","id":1}'

When `MCP_LOCAL_SMOKE_TEST=1` and `AZURE_FUNCTIONS_ENVIRONMENT=Development`,
the MCP server runs a local-only `tools/list` smoke test on startup. Override the
URL with `MCP_LOCAL_SMOKE_TEST_URL` if you are not using the default Functions port.
```

### Deployment testing (Task 5.10)

```bash
# Register resource provider (first time only)
az provider register --namespace 'Microsoft.App'

# (Optional) Disable VNet for simpler initial test
azd env set VNET_ENABLED false
```

Deploy with the desired auth mode:

```bash
# Option A: Entra ID (default)
azd env set PRE_AUTHORIZED_CLIENT_IDS aebc6443-996d-45c2-90f0-388ff96faa56
azd up

# Option B: Function key (for Gemini, ChatGPT, etc.)
azd env set AUTH_MODE function-key
azd up
# After deploy, retrieve the function key:
az functionapp keys list --name <app> --resource-group <rg>

# Option C: Anonymous (dev/test only)
azd env set AUTH_MODE anonymous
azd up
```

Expected: Provisions Function App + dependencies in ~5 minutes. Outputs include `SERVICE_MCP_DEFAULT_HOSTNAME`.

### Endpoint verification (Task 5.11)

With **anonymous** auth:

```bash
curl -X POST https://<hostname>/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"tools/list","id":1}'
```

With **function key** auth:

```bash
curl -X POST https://<hostname>/mcp \
  -H "Content-Type: application/json" \
  -H "x-functions-key: <key>" \
  -d '{"jsonrpc":"2.0","method":"tools/list","id":1}'
```

With **Entra ID** auth: use an OAuth2 bearer token, or test via VS Code's MCP panel which handles the OAuth flow automatically.

---

## Open Questions

| #   | Question                                   | Status                                                                                                                                                               |
| --- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | External AI platform MCP transport support | Platform-specific — Gemini/ChatGPT must support MCP `streamable-http` transport. Auth is solved via function keys; transport compatibility is outside project scope. |
