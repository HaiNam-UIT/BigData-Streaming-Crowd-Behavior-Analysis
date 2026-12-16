resource "azurerm_eventhub_namespace" "demo" {
  name                          = local.names.event_hubs
  resource_group_name           = azurerm_resource_group.demo.name
  location                      = azurerm_resource_group.demo.location
  sku                           = "Standard"
  capacity                      = 1
  auto_inflate_enabled          = false
  local_authentication_enabled  = true
  minimum_tls_version           = "1.2"
  public_network_access_enabled = true
  tags                          = local.tags

  network_rulesets {
    default_action                 = "Deny"
    public_network_access_enabled  = true
    trusted_service_access_enabled = false

    virtual_network_rule {
      subnet_id = azurerm_subnet.aks.id
    }

    virtual_network_rule {
      subnet_id = azurerm_subnet.container_apps.id
    }

    ip_rule = [for ip in sort(tolist(var.operator_ipv4_addresses)) : {
      ip_mask = ip
      action  = "Allow"
    }]
  }
}

resource "azurerm_eventhub" "detections" {
  name              = var.event_hub_names.detections
  namespace_id      = azurerm_eventhub_namespace.demo.id
  partition_count   = 2
  message_retention = 1
}

resource "azurerm_eventhub" "results" {
  name              = var.event_hub_names.results
  namespace_id      = azurerm_eventhub_namespace.demo.id
  partition_count   = 2
  message_retention = 1
}

locals {
  event_hubs_host = "${azurerm_eventhub_namespace.demo.name}.servicebus.windows.net"
  kafka_environment = {
    KAFKA_BOOTSTRAP_SERVERS = "${local.event_hubs_host}:9093"
    KAFKA_SECURITY_PROTOCOL = "SASL_SSL"
    KAFKA_SASL_MECHANISM    = "PLAIN"
    KAFKA_SASL_USERNAME     = "$ConnectionString"
  }
  kafka_credentials = {
    camera  = { send = true, listen = false }
    flink   = { send = true, listen = true }
    backend = { send = false, listen = true }
  }
}

resource "azurerm_eventhub_namespace_authorization_rule" "kafka" {
  for_each = local.kafka_credentials

  name                = "kafka-${each.key}"
  namespace_name      = azurerm_eventhub_namespace.demo.name
  resource_group_name = azurerm_resource_group.demo.name
  send                = each.value.send
  listen              = each.value.listen
}
