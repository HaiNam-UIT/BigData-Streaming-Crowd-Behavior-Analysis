data "azurerm_client_config" "current" {}

locals {
  resource_group_name = coalesce(var.resource_names.resource_group, "rg-${var.name_prefix}")
  suffix              = substr(sha256(lower("${var.subscription_id}/${local.resource_group_name}")), 0, 8)
  compact_prefix      = replace(var.name_prefix, "-", "")
  names = {
    vnet        = coalesce(var.resource_names.virtual_network, "vnet-${var.name_prefix}")
    aks         = coalesce(var.resource_names.aks, "aks-${var.name_prefix}")
    registry    = coalesce(var.resource_names.registry, "${local.compact_prefix}${local.suffix}")
    event_hubs  = coalesce(var.resource_names.event_hubs_namespace, "evh-${var.name_prefix}-${local.suffix}")
    storage     = coalesce(var.resource_names.storage_account, "${local.compact_prefix}${local.suffix}")
    vault       = coalesce(var.resource_names.key_vault, "kv-${trimsuffix(substr(var.name_prefix, 0, 12), "-")}-${local.suffix}")
    apps_env    = coalesce(var.resource_names.container_apps_environment, "cae-${var.name_prefix}")
    backend     = coalesce(var.resource_names.backend, "ca-${var.name_prefix}-api")
    static_site = coalesce(var.resource_names.static_web_app, "swa-${var.name_prefix}")
  }
  tags = merge({
    project     = "multi-camera-crowd-analysis"
    environment = "demo"
    managed-by  = "terraform"
  }, var.tags)
}

resource "azurerm_resource_group" "demo" {
  name     = local.resource_group_name
  location = var.location
  tags     = local.tags
}
