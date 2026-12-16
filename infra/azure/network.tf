resource "azurerm_virtual_network" "demo" {
  name                = local.names.vnet
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location
  address_space       = ["10.40.0.0/16"]
  tags                = local.tags
}

resource "azurerm_subnet" "aks" {
  name                 = "aks"
  resource_group_name  = azurerm_resource_group.demo.name
  virtual_network_name = azurerm_virtual_network.demo.name
  address_prefixes     = ["10.40.0.0/24"]
  service_endpoints    = ["Microsoft.EventHub", "Microsoft.KeyVault", "Microsoft.Storage"]
}

resource "azurerm_subnet" "container_apps" {
  name                 = "container-apps"
  resource_group_name  = azurerm_resource_group.demo.name
  virtual_network_name = azurerm_virtual_network.demo.name
  address_prefixes     = ["10.40.1.0/27"]
  service_endpoints    = ["Microsoft.EventHub", "Microsoft.KeyVault", "Microsoft.Storage"]

  delegation {
    name = "container-apps"

    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

locals {
  workload_subnet_ids = [azurerm_subnet.aks.id, azurerm_subnet.container_apps.id]
}
