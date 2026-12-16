locals {
  aks_service_accounts = {
    camera = "camera-producer"
    flink  = "flink"
  }
}

resource "azurerm_user_assigned_identity" "workload" {
  for_each = toset(["camera", "flink", "backend"])

  name                = "id-${var.name_prefix}-${each.key}"
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "aks_workload" {
  for_each = local.aks_service_accounts

  name                      = "aks-${each.key}"
  user_assigned_identity_id = azurerm_user_assigned_identity.workload[each.key].id
  issuer                    = azurerm_kubernetes_cluster.demo.oidc_issuer_url
  audience                  = ["api://AzureADTokenExchange"]
  subject                   = "system:serviceaccount:${var.workload_namespace}:${each.value}"
}

locals {
  workload_roles = {
    camera_send = {
      workload = "camera"
      scope    = azurerm_eventhub.detections.id
      role     = "Azure Event Hubs Data Sender"
    }
    camera_recordings = {
      workload = "camera"
      scope    = azurerm_storage_container.data["recordings"].id
      role     = "Storage Blob Data Reader"
    }
    camera_datasets = {
      workload = "camera"
      scope    = azurerm_storage_container.data["datasets"].id
      role     = "Storage Blob Data Reader"
    }
    flink_receive = {
      workload = "flink"
      scope    = azurerm_eventhub.detections.id
      role     = "Azure Event Hubs Data Receiver"
    }
    flink_send = {
      workload = "flink"
      scope    = azurerm_eventhub.results.id
      role     = "Azure Event Hubs Data Sender"
    }
    flink_checkpoints = {
      workload = "flink"
      scope    = azurerm_storage_container.data["checkpoints"].id
      role     = "Storage Blob Data Contributor"
    }
    flink_savepoints = {
      workload = "flink"
      scope    = azurerm_storage_container.data["savepoints"].id
      role     = "Storage Blob Data Contributor"
    }
    backend_receive = {
      workload = "backend"
      scope    = azurerm_eventhub.results.id
      role     = "Azure Event Hubs Data Receiver"
    }
    backend_recordings = {
      workload = "backend"
      scope    = azurerm_storage_container.data["recordings"].id
      role     = "Storage Blob Data Reader"
    }
    backend_secrets = {
      workload = "backend"
      scope    = azurerm_key_vault.demo.id
      role     = "Key Vault Secrets User"
    }
    backend_pull = {
      workload = "backend"
      scope    = azurerm_container_registry.demo.id
      role     = "AcrPull"
    }
  }

  operator_roles = {
    aks_credentials = {
      scope = azurerm_kubernetes_cluster.demo.id
      role  = "Azure Kubernetes Service Cluster User Role"
    }
    aks_admin = {
      scope = azurerm_kubernetes_cluster.demo.id
      role  = "Azure Kubernetes Service RBAC Cluster Admin"
    }
    registry_push = {
      scope = azurerm_container_registry.demo.id
      role  = "AcrPush"
    }
    data_upload = {
      scope = azurerm_storage_account.demo.id
      role  = "Storage Blob Data Contributor"
    }
    vault_secrets = {
      scope = azurerm_key_vault.demo.id
      role  = "Key Vault Secrets Officer"
    }
  }
}

resource "azurerm_role_assignment" "workload" {
  for_each = local.workload_roles

  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.workload[each.value.workload].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "kafka_secret_reader" {
  for_each = toset(["camera", "flink"])

  scope                = "${azurerm_key_vault.demo.id}/secrets/${local.kafka_secret_names[each.key]}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload[each.key].principal_id
  principal_type       = "ServicePrincipal"

  depends_on = [azurerm_resource_group_template_deployment.kafka_credentials]
}

resource "azurerm_role_assignment" "operator" {
  for_each = var.operator_object_id == null ? {} : local.operator_roles

  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = var.operator_object_id
}
