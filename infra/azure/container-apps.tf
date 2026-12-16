resource "azurerm_container_app_environment" "demo" {
  name                           = local.names.apps_env
  resource_group_name            = azurerm_resource_group.demo.name
  location                       = azurerm_resource_group.demo.location
  infrastructure_subnet_id       = azurerm_subnet.container_apps.id
  internal_load_balancer_enabled = false
  public_network_access          = "Enabled"
  tags                           = local.tags

  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

resource "azurerm_container_app" "backend" {
  name                         = local.names.backend
  resource_group_name          = azurerm_resource_group.demo.name
  container_app_environment_id = azurerm_container_app_environment.demo.id
  workload_profile_name        = "Consumption"
  revision_mode                = "Single"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.workload["backend"].id]
  }

  registry {
    server   = azurerm_container_registry.demo.login_server
    identity = azurerm_user_assigned_identity.workload["backend"].id
  }

  secret {
    name                = "event-hubs-password"
    identity            = azurerm_user_assigned_identity.workload["backend"].id
    key_vault_secret_id = local.kafka_secret_uris.backend
  }

  ingress {
    external_enabled           = true
    allow_insecure_connections = false
    transport                  = "http"
    target_port                = 80

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }

    cors {
      allowed_origins = ["https://${azurerm_static_web_app.frontend.default_host_name}"]
      allowed_methods = ["GET", "POST", "OPTIONS"]
      allowed_headers = ["Authorization", "Content-Type"]
    }
  }

  template {
    min_replicas = 0
    max_replicas = 1

    container {
      name   = "fastapi"
      image  = "mcr.microsoft.com/k8se/quickstart:latest"
      cpu    = 0.25
      memory = "0.5Gi"

      dynamic "env" {
        for_each = merge(local.kafka_environment, { KAFKA_RESULTS_TOPIC = azurerm_eventhub.results.name })
        content {
          name  = env.key
          value = env.value
        }
      }

      env {
        name        = "KAFKA_SASL_PASSWORD"
        secret_name = "event-hubs-password"
      }

      env {
        name  = "EDGE_INFERENCE_ENABLED"
        value = "false"
      }
    }
  }

  lifecycle {
    # Application deployment owns the image, runtime sizing, and listening port.
    ignore_changes = [
      ingress[0].target_port,
      template[0].container[0].image,
      template[0].container[0].cpu,
      template[0].container[0].memory,
      template[0].container[0].command,
      template[0].container[0].args,
      template[0].min_replicas,
      template[0].max_replicas,
    ]
  }

  depends_on = [
    azurerm_role_assignment.workload["backend_pull"],
    azurerm_role_assignment.workload["backend_secrets"],
    azurerm_resource_group_template_deployment.kafka_credentials,
  ]
}
