targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name of the the environment which is used to generate a short unique hash used in all resources.')
param environmentName string

@description('References application or service contact information from a Service or Asset Management database')
param serviceManagementReference string = ''

@description('Comma-separated list of client application IDs to pre-authorize for accessing the MCP API (optional)')
param preAuthorizedClientIds string = ''

@description('OAuth2 delegated permissions for App Service Authentication login flow')
param delegatedPermissions array = ['User.Read']

@description('Token exchange audience for sovereign cloud deployments (optional)')
param tokenExchangeAudience string = ''

@description('Authentication mode: entra (default), function-key, or anonymous')
@allowed([
  'entra'
  'function-key'
  'anonymous'
])
param authMode string = 'entra'

@description('When true, the Function App endpoint is publicly reachable even with VNet enabled')
param publicEndpointEnabled bool = false

@minLength(1)
@description('Primary location for all resources & Flex Consumption Function App')
@metadata({
  azd: {
    type: 'location'
  }
})
param location string

param vnetEnabled bool = true // Enable VNet by default
param mcpServiceName string = ''
param apiUserAssignedIdentityName string = ''
param applicationInsightsName string = ''
param appServicePlanName string = ''
param logAnalyticsName string = ''
param resourceGroupName string = ''
param storageAccountName string = ''
param vNetName string = ''

@description('Id of the user identity to be used for testing and debugging. This is not required in production. Leave empty if not needed.')
param principalId string = ''

var useEntraAuth = authMode == 'entra'
var useFunctionKeyAuth = authMode == 'function-key'
var abbrs = loadJsonContent('./abbreviations.json')
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
var tags = {
  'azd-env-name': environmentName
}
var functionAppName = !empty(mcpServiceName) ? mcpServiceName : '${abbrs.webSitesFunctions}mcp-${resourceToken}'
var deploymentStorageContainerName = 'app-package-${take(functionAppName, 32)}-${take(toLower(uniqueString(functionAppName, resourceToken)), 7)}'
var preAuthorizedClientIdsArray = !empty(preAuthorizedClientIds)
  ? map(split(preAuthorizedClientIds, ','), clientId => trim(clientId))
  : []
var functionPublicNetworkAccess = vnetEnabled ? (publicEndpointEnabled ? 'Enabled' : 'Disabled') : 'Enabled'

resource rg 'Microsoft.Resources/resourceGroups@2021-04-01' = {
  name: !empty(resourceGroupName)
    ? resourceGroupName
    : '${abbrs.resourcesResourceGroups}imagecalibrator-${environmentName}'
  location: location
  tags: tags
}

module mcpUserAssignedIdentity 'br/public:avm/res/managed-identity/user-assigned-identity:0.4.1' = {
  name: 'mcpUserAssignedIdentity'
  scope: rg
  params: {
    location: location
    tags: tags
    name: !empty(apiUserAssignedIdentityName)
      ? apiUserAssignedIdentityName
      : '${abbrs.managedIdentityUserAssignedIdentities}mcp-${resourceToken}'
  }
}

module appServicePlan 'br/public:avm/res/web/serverfarm:0.1.1' = {
  name: 'appserviceplan'
  scope: rg
  params: {
    name: !empty(appServicePlanName) ? appServicePlanName : '${abbrs.webServerFarms}${resourceToken}'
    sku: {
      name: 'FC1'
      tier: 'FlexConsumption'
    }
    reserved: true
    location: location
    tags: tags
  }
}

module entraApp 'app/entra.bicep' = if (useEntraAuth) {
  name: 'entraApp'
  scope: rg
  params: {
    appUniqueName: '${functionAppName}-app'
    appDisplayName: 'MCP Authorization App'
    serviceManagementReference: serviceManagementReference
    functionAppHostname: '${functionAppName}.azurewebsites.net'
    preAuthorizedClientIds: preAuthorizedClientIdsArray
    managedIdentityClientId: mcpUserAssignedIdentity.outputs.clientId
    managedIdentityPrincipalId: mcpUserAssignedIdentity.outputs.principalId
    tags: tags
  }
}

module mcp './app/mcp.bicep' = {
  name: 'mcp'
  scope: rg
  params: {
    name: functionAppName
    location: location
    tags: tags
    applicationInsightsName: monitoring.outputs.name
    appServicePlanId: appServicePlan.outputs.resourceId
    runtimeName: 'python'
    runtimeVersion: '3.12'
    storageAccountName: storage.outputs.name
    enableBlob: storageEndpointConfig.enableBlob
    enableQueue: storageEndpointConfig.enableQueue
    enableTable: storageEndpointConfig.enableTable
    deploymentStorageContainerName: deploymentStorageContainerName
    identityId: mcpUserAssignedIdentity.outputs.resourceId
    identityClientId: mcpUserAssignedIdentity.outputs.clientId
    preAuthorizedClientIds: preAuthorizedClientIdsArray
    publicNetworkAccess: functionPublicNetworkAccess
    appSettings: union(
      {
        PYTHONPATH: '/home/site/wwwroot/.python_packages/lib/site-packages'
        AzureWebJobsFeatureFlags: 'EnableMcpCustomHandlerPreview'
      },
      useFunctionKeyAuth
        ? {
            AzureFunctionsJobHost__customHandler__http__DefaultAuthorizationLevel: 'function'
          }
        : {}
    )
    virtualNetworkSubnetId: vnetEnabled ? serviceVirtualNetwork.outputs.appSubnetID : ''
    authClientId: useEntraAuth ? entraApp.outputs.applicationId : ''
    authIdentifierUri: useEntraAuth ? entraApp.outputs.identifierUri : ''
    authExposedScopes: useEntraAuth ? entraApp.outputs.exposedScopes : []
    authTenantId: useEntraAuth ? tenant().tenantId : ''
    delegatedPermissions: delegatedPermissions
    tokenExchangeAudience: tokenExchangeAudience
  }
}

module storage 'br/public:avm/res/storage/storage-account:0.8.3' = {
  name: 'storage'
  scope: rg
  params: {
    name: !empty(storageAccountName) ? storageAccountName : '${abbrs.storageStorageAccounts}${resourceToken}'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    dnsEndpointType: 'Standard'
    publicNetworkAccess: vnetEnabled ? 'Disabled' : 'Enabled'
    networkAcls: vnetEnabled
      ? {
          defaultAction: 'Deny'
          bypass: 'None'
        }
      : {
          defaultAction: 'Allow'
          bypass: 'AzureServices'
        }
    blobServices: {
      containers: [
        {
          name: deploymentStorageContainerName
        }
      ]
    }
    minimumTlsVersion: 'TLS1_2'
    location: location
    tags: tags
  }
}

var storageEndpointConfig = {
  enableBlob: true
  enableQueue: false
  enableTable: false
  enableFiles: false
  allowUserIdentityPrincipal: true
}

module rbac 'app/rbac.bicep' = {
  name: 'rbacAssignments'
  scope: rg
  params: {
    storageAccountName: storage.outputs.name
    appInsightsName: monitoring.outputs.name
    managedIdentityPrincipalId: mcpUserAssignedIdentity.outputs.principalId
    userIdentityPrincipalId: principalId
    enableBlob: storageEndpointConfig.enableBlob
    enableQueue: storageEndpointConfig.enableQueue
    enableTable: storageEndpointConfig.enableTable
    allowUserIdentityPrincipal: storageEndpointConfig.allowUserIdentityPrincipal
  }
}

module serviceVirtualNetwork 'app/vnet.bicep' = if (vnetEnabled) {
  name: 'serviceVirtualNetwork'
  scope: rg
  params: {
    location: location
    tags: tags
    vNetName: !empty(vNetName) ? vNetName : '${abbrs.networkVirtualNetworks}${resourceToken}'
  }
}

module storagePrivateEndpoint 'app/storage-PrivateEndpoint.bicep' = if (vnetEnabled) {
  name: 'servicePrivateEndpoint'
  scope: rg
  params: {
    location: location
    tags: tags
    virtualNetworkName: !empty(vNetName) ? vNetName : '${abbrs.networkVirtualNetworks}${resourceToken}'
    subnetName: vnetEnabled ? serviceVirtualNetwork.outputs.peSubnetName : ''
    resourceName: storage.outputs.name
    enableBlob: storageEndpointConfig.enableBlob
    enableQueue: storageEndpointConfig.enableQueue
    enableTable: storageEndpointConfig.enableTable
  }
}

module functionAppPrivateEndpoint 'app/functionapp-PrivateEndpoint.bicep' = if (vnetEnabled && !publicEndpointEnabled) {
  name: 'functionAppPrivateEndpoint'
  scope: rg
  params: {
    location: location
    tags: tags
    virtualNetworkName: !empty(vNetName) ? vNetName : '${abbrs.networkVirtualNetworks}${resourceToken}'
    subnetName: vnetEnabled ? serviceVirtualNetwork.outputs.peSubnetName : ''
    resourceName: functionAppName
    resourceId: resourceId(subscription().subscriptionId, rg.name, 'Microsoft.Web/sites', functionAppName)
  }
}

module logAnalytics 'br/public:avm/res/operational-insights/workspace:0.7.0' = {
  name: '${uniqueString(deployment().name, location)}-loganalytics'
  scope: rg
  params: {
    name: !empty(logAnalyticsName) ? logAnalyticsName : '${abbrs.operationalInsightsWorkspaces}${resourceToken}'
    location: location
    tags: tags
    dataRetention: 30
  }
}

module monitoring 'br/public:avm/res/insights/component:0.4.1' = {
  name: '${uniqueString(deployment().name, location)}-appinsights'
  scope: rg
  params: {
    name: !empty(applicationInsightsName) ? applicationInsightsName : '${abbrs.insightsComponents}${resourceToken}'
    location: location
    tags: tags
    workspaceResourceId: logAnalytics.outputs.resourceId
    disableLocalAuth: true
  }
}

output APPLICATIONINSIGHTS_CONNECTION_STRING string = monitoring.outputs.connectionString
output AZURE_LOCATION string = location
output AZURE_TENANT_ID string = tenant().tenantId
output SERVICE_MCP_NAME string = mcp.outputs.SERVICE_MCP_NAME
output SERVICE_MCP_DEFAULT_HOSTNAME string = mcp.outputs.SERVICE_MCP_DEFAULT_HOSTNAME
output AZURE_FUNCTION_NAME string = mcp.outputs.SERVICE_MCP_NAME

output ENTRA_APPLICATION_ID string = useEntraAuth ? entraApp.outputs.applicationId : ''
output ENTRA_APPLICATION_OBJECT_ID string = useEntraAuth ? entraApp.outputs.applicationObjectId : ''
output ENTRA_SERVICE_PRINCIPAL_ID string = useEntraAuth ? entraApp.outputs.servicePrincipalId : ''
output ENTRA_IDENTIFIER_URI string = useEntraAuth ? entraApp.outputs.identifierUri : ''

output AUTH_ENABLED bool = mcp.outputs.AUTH_ENABLED
output CONFIGURED_SCOPES string = mcp.outputs.CONFIGURED_SCOPES
output PRE_AUTHORIZED_CLIENT_IDS string = preAuthorizedClientIds

output CONFIGURED_REDIRECT_URIS array = useEntraAuth ? entraApp.outputs.configuredRedirectUris : []
output AUTH_REDIRECT_URI string = useEntraAuth ? entraApp.outputs.authRedirectUri : ''
