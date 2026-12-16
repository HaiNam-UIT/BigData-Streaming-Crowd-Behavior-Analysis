resource "azurerm_storage_account" "demo" {
  name                            = local.names.storage
  resource_group_name             = azurerm_resource_group.demo.name
  location                        = azurerm_resource_group.demo.location
  account_kind                    = "StorageV2"
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  access_tier                     = "Hot"
  is_hns_enabled                  = true
  https_traffic_only_enabled      = true
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  tags                            = local.tags

  network_rules {
    default_action             = "Deny"
    bypass                     = ["None"]
    virtual_network_subnet_ids = local.workload_subnet_ids
    ip_rules                   = var.operator_ipv4_addresses
  }
}

resource "azurerm_storage_container" "data" {
  for_each = toset(["recordings", "datasets", "checkpoints", "savepoints"])

  name                  = each.key
  storage_account_id    = azurerm_storage_account.demo.id
  container_access_type = "private"
}
