param virtualNetworkName string
param subnetName string
param resourceName string
param resourceId string
param location string = resourceGroup().location
param tags object = {}

resource vnet 'Microsoft.Network/virtualNetworks@2021-08-01' existing = {
  name: virtualNetworkName
}

var privateDnsZoneName = 'privatelink.azurewebsites.net'

module privateDnsZoneDeployment 'br/public:avm/res/network/private-dns-zone:0.7.1' = {
  name: 'functionapp-private-dns-zone-deployment'
  params: {
    name: privateDnsZoneName
    location: 'global'
    tags: tags
    virtualNetworkLinks: [
      {
        name: '${resourceName}-link-${take(toLower(uniqueString(resourceName, virtualNetworkName)), 4)}'
        virtualNetworkResourceId: vnet.id
        registrationEnabled: false
        location: 'global'
        tags: tags
      }
    ]
  }
}

module functionAppPrivateEndpoint 'br/public:avm/res/network/private-endpoint:0.11.0' = {
  name: 'functionapp-private-endpoint-deployment'
  params: {
    name: 'functionapp-private-endpoint'
    location: location
    tags: tags
    subnetResourceId: '${vnet.id}/subnets/${subnetName}'
    privateLinkServiceConnections: [
      {
        name: 'functionappPrivateLinkConnection'
        properties: {
          privateLinkServiceId: resourceId
          groupIds: [
            'sites'
          ]
        }
      }
    ]
    customDnsConfigs: []
    privateDnsZoneGroup: {
      name: 'functionappPrivateDnsZoneGroup'
      privateDnsZoneGroupConfigs: [
        {
          name: 'functionAppARecord'
          privateDnsZoneResourceId: privateDnsZoneDeployment.outputs.resourceId
        }
      ]
    }
  }
}
