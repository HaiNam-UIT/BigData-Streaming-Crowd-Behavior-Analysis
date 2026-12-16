resource "azurerm_key_vault" "demo" {
  name                       = local.names.vault
  resource_group_name        = azurerm_resource_group.demo.name
  location                   = azurerm_resource_group.demo.location
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  purge_protection_enabled   = false
  tags                       = local.tags

  network_acls {
    default_action             = "Deny"
    bypass                     = "None"
    virtual_network_subnet_ids = local.workload_subnet_ids
    ip_rules                   = var.operator_ipv4_addresses
  }
}

locals {
  kafka_secret_names = { for workload in keys(local.kafka_credentials) : workload => "event-hubs-${workload}" }
  kafka_secret_uris = {
    for workload, name in local.kafka_secret_names : workload => "${azurerm_key_vault.demo.vault_uri}secrets/${name}"
  }
}

# Resolve the SAS connection strings in Azure so the deployment works with the vault firewall enabled.
resource "azurerm_resource_group_template_deployment" "kafka_credentials" {
  name                = "event-hubs-kafka-credentials"
  resource_group_name = azurerm_resource_group.demo.name
  deployment_mode     = "Incremental"

  template_content = jsonencode({
    "$schema"      = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"
    contentVersion = "1.0.0.0"
    resources = [
      for workload, rule in azurerm_eventhub_namespace_authorization_rule.kafka : {
        type       = "Microsoft.KeyVault/vaults/secrets"
        apiVersion = "2025-05-01"
        name       = "${azurerm_key_vault.demo.name}/${local.kafka_secret_names[workload]}"
        properties = {
          value = "[listKeys(resourceId('Microsoft.EventHub/namespaces/authorizationRules', '${azurerm_eventhub_namespace.demo.name}', '${rule.name}'), '2024-01-01').primaryConnectionString]"
        }
      }
    ]
  })
}
