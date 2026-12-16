resource "azurerm_user_assigned_identity" "aks" {
  name                = "id-${var.name_prefix}-aks"
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "kubelet" {
  name                = "id-${var.name_prefix}-kubelet"
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "aks_network" {
  scope                = azurerm_subnet.aks.id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_user_assigned_identity.aks.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "aks_kubelet_identity" {
  scope                = azurerm_user_assigned_identity.kubelet.id
  role_definition_name = "Managed Identity Operator"
  principal_id         = azurerm_user_assigned_identity.aks.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_kubernetes_cluster" "demo" {
  name                = local.names.aks
  resource_group_name = azurerm_resource_group.demo.name
  location            = azurerm_resource_group.demo.location
  dns_prefix          = "${var.name_prefix}-${local.suffix}"
  sku_tier            = "Free"
  support_plan        = "KubernetesOfficial"
  tags                = local.tags

  local_account_disabled            = true
  role_based_access_control_enabled = true
  oidc_issuer_enabled               = true
  workload_identity_enabled         = true

  azure_active_directory_role_based_access_control {
    tenant_id          = data.azurerm_client_config.current.tenant_id
    azure_rbac_enabled = true
  }

  dynamic "api_server_access_profile" {
    for_each = length(var.aks_api_authorized_ip_ranges) > 0 ? [var.aks_api_authorized_ip_ranges] : []

    content {
      authorized_ip_ranges = api_server_access_profile.value
    }
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.aks.id]
  }

  kubelet_identity {
    client_id                 = azurerm_user_assigned_identity.kubelet.client_id
    object_id                 = azurerm_user_assigned_identity.kubelet.principal_id
    user_assigned_identity_id = azurerm_user_assigned_identity.kubelet.id
  }

  key_vault_secrets_provider {
    secret_rotation_enabled = true
  }

  # Both YOLO and PyFlink share this pool for the demo.
  default_node_pool {
    name                        = "cpu"
    vm_size                     = var.cpu_vm_size
    node_count                  = var.cpu_node_count
    vnet_subnet_id              = azurerm_subnet.aks.id
    os_disk_type                = var.cpu_os_disk_type
    os_disk_size_gb             = 64
    max_pods                    = 30
    temporary_name_for_rotation = "cpurotation"
    node_public_ip_enabled      = false
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    load_balancer_sku   = "standard"
    outbound_type       = "loadBalancer"
    pod_cidr            = "10.244.0.0/16"
    service_cidr        = "10.96.0.0/16"
    dns_service_ip      = "10.96.0.10"
  }

  depends_on = [
    azurerm_role_assignment.aks_network,
    azurerm_role_assignment.aks_kubelet_identity,
    azurerm_role_assignment.aks_image_pull,
  ]
}

resource "azurerm_kubernetes_cluster_node_pool" "gpu" {
  count = var.enable_gpu ? 1 : 0

  name                   = "gpu"
  kubernetes_cluster_id  = azurerm_kubernetes_cluster.demo.id
  mode                   = "User"
  vm_size                = var.gpu_vm_size
  node_count             = 1
  vnet_subnet_id         = azurerm_subnet.aks.id
  os_disk_size_gb        = 64
  node_public_ip_enabled = false
  gpu_driver             = "Install"
  node_taints            = ["nvidia.com/gpu=true:NoSchedule"]
  tags                   = local.tags

  temporary_name_for_rotation = "gpurotation"
}
