output "resource_group_name" {
  description = "Resource group to use for Azure CLI and follow-up deployments."
  value       = azurerm_resource_group.demo.name
}

output "resource_group_id" {
  description = "ARM resource ID of the demo resource group."
  value       = azurerm_resource_group.demo.id
}

output "network" {
  description = "ARM resource IDs for the VNet and workload subnets."
  value = {
    virtual_network_id = azurerm_virtual_network.demo.id
    aks_subnet_id      = azurerm_subnet.aks.id
    apps_subnet_id     = azurerm_subnet.container_apps.id
  }
}

output "aks" {
  description = "AKS resource and Workload Identity configuration."
  value = {
    id                  = azurerm_kubernetes_cluster.demo.id
    name                = azurerm_kubernetes_cluster.demo.name
    api_host            = azurerm_kubernetes_cluster.demo.fqdn
    node_resource_group = azurerm_kubernetes_cluster.demo.node_resource_group
    oidc_issuer_url     = azurerm_kubernetes_cluster.demo.oidc_issuer_url
    cpu_pool_name       = azurerm_kubernetes_cluster.demo.default_node_pool[0].name
    gpu_pool_name       = one(azurerm_kubernetes_cluster_node_pool.gpu[*].name)
    gpu_pool_id         = one(azurerm_kubernetes_cluster_node_pool.gpu[*].id)
    workload_namespace  = var.workload_namespace
    service_accounts    = local.aks_service_accounts
  }
}

output "workload_identities" {
  description = "Identity information for AKS service accounts and Azure Container Apps."
  value = {
    for workload, identity in azurerm_user_assigned_identity.workload : workload => {
      id           = identity.id
      client_id    = identity.client_id
      principal_id = identity.principal_id
      tenant_id    = identity.tenant_id
    }
  }
}

output "registry" {
  description = "ACR name, login server, and ARM resource ID."
  value = {
    id           = azurerm_container_registry.demo.id
    name         = azurerm_container_registry.demo.name
    login_server = azurerm_container_registry.demo.login_server
  }
}

output "event_hubs" {
  description = "Kafka TLS endpoint, SASL settings, topic names and IDs, and Key Vault secret references."
  value = {
    namespace_id      = azurerm_eventhub_namespace.demo.id
    namespace_name    = azurerm_eventhub_namespace.demo.name
    kafka_bootstrap   = local.kafka_environment.KAFKA_BOOTSTRAP_SERVERS
    kafka_oauth_scope = "https://${local.event_hubs_host}/.default"
    kafka_protocol    = local.kafka_environment.KAFKA_SECURITY_PROTOCOL
    kafka_mechanism   = local.kafka_environment.KAFKA_SASL_MECHANISM
    kafka_username    = local.kafka_environment.KAFKA_SASL_USERNAME
    detections_topic  = azurerm_eventhub.detections.name
    detections_id     = azurerm_eventhub.detections.id
    results_topic     = azurerm_eventhub.results.name
    results_id        = azurerm_eventhub.results.id
    credentials       = local.kafka_secret_uris
  }
}

output "flink_kafka" {
  description = "PyFlink environment settings and the Key Vault source for KAFKA_SASL_PASSWORD."
  value = {
    environment = merge(local.kafka_environment, {
      KAFKA_DETECTIONS_TOPIC = azurerm_eventhub.detections.name
      KAFKA_RESULTS_TOPIC    = azurerm_eventhub.results.name
    })
    vault_name  = azurerm_key_vault.demo.name
    secret_name = local.kafka_secret_names.flink
    secret_uri  = local.kafka_secret_uris.flink
  }
}

output "storage" {
  description = "Storage endpoints and the ADLS URIs and ARM IDs for each demo container."
  value = {
    id            = azurerm_storage_account.demo.id
    name          = azurerm_storage_account.demo.name
    blob_endpoint = azurerm_storage_account.demo.primary_blob_endpoint
    dfs_endpoint  = azurerm_storage_account.demo.primary_dfs_endpoint
    containers = {
      for name, container in azurerm_storage_container.data : name => {
        id  = container.id
        uri = "abfss://${name}@${azurerm_storage_account.demo.primary_dfs_host}/"
      }
    }
  }
}

output "key_vault" {
  description = "Key Vault name, URI, and ARM resource ID for secret references."
  value = {
    id   = azurerm_key_vault.demo.id
    name = azurerm_key_vault.demo.name
    uri  = azurerm_key_vault.demo.vault_uri
  }
}

output "backend" {
  description = "Container Apps environment, app identity target, and public ingress endpoints."
  value = {
    environment_id   = azurerm_container_app_environment.demo.id
    environment_name = azurerm_container_app_environment.demo.name
    app_id           = azurerm_container_app.backend.id
    app_name         = azurerm_container_app.backend.name
    https_url        = "https://${azurerm_container_app.backend.ingress[0].fqdn}"
    websocket_url    = "wss://${azurerm_container_app.backend.ingress[0].fqdn}/ws/live"
  }
}

output "frontend" {
  description = "Static Web App name, URL, and ARM resource ID."
  value = {
    id   = azurerm_static_web_app.frontend.id
    name = azurerm_static_web_app.frontend.name
    url  = "https://${azurerm_static_web_app.frontend.default_host_name}"
  }
}

output "yolo" {
  description = "AKS scheduling, workload identity, and Event Hubs settings for the YOLO camera producer."
  value = {
    namespace       = var.workload_namespace
    service_account = local.aks_service_accounts.camera
    client_id       = azurerm_user_assigned_identity.workload["camera"].client_id
    tenant_id       = azurerm_user_assigned_identity.workload["camera"].tenant_id
    node_selector = {
      "kubernetes.azure.com/agentpool" = azurerm_kubernetes_cluster.demo.default_node_pool[0].name
    }
    environment = merge(local.kafka_environment, {
      EDGE_DEVICE            = "cpu"
      KAFKA_DETECTIONS_TOPIC = azurerm_eventhub.detections.name
    })
    vault_name  = azurerm_key_vault.demo.name
    secret_name = local.kafka_secret_names.camera
    secret_uri  = local.kafka_secret_uris.camera
  }
}

output "monitor_alert_id" {
  description = "ARM resource ID of the Event Hubs throttling alert."
  value       = azurerm_monitor_metric_alert.event_hubs_throttled.id
}
