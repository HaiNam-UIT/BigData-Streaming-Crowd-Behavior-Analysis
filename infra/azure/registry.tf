resource "azurerm_container_registry" "demo" {
  name                                         = local.names.registry
  resource_group_name                          = azurerm_resource_group.demo.name
  location                                     = azurerm_resource_group.demo.location
  sku                                          = "Basic"
  admin_enabled                                = false
  public_network_access_enabled                = true
  azuread_authentication_as_arm_policy_enabled = true
  role_assignment_mode                         = "LegacyRegistryPermissions"
  tags                                         = local.tags
}

resource "azurerm_role_assignment" "aks_image_pull" {
  scope                = azurerm_container_registry.demo.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.kubelet.principal_id
  principal_type       = "ServicePrincipal"
}
