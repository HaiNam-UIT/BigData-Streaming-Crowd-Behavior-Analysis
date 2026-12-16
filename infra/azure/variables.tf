variable "subscription_id" {
  description = "ID of the Azure subscription that will own the demo resources."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a UUID."
  }
}

variable "location" {
  description = "Azure region for the demo resources, except the Static Web App."
  type        = string
  default     = "eastasia"
}

variable "static_web_app_location" {
  description = "Azure Static Web Apps region. This service has a separate list of supported regions."
  type        = string
  default     = "eastus2"
}

variable "name_prefix" {
  description = "Prefix used to name the demo resources."
  type        = string
  default     = "crowd-demo"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]*(-[a-z0-9]+)*$", var.name_prefix)) && length(var.name_prefix) >= 3 && length(var.name_prefix) <= 16
    error_message = "name_prefix must be 3 to 16 lowercase letters, digits, or single hyphens and start with a letter."
  }
}

variable "resource_names" {
  description = "Overrides for Azure resource names. Omitted names are derived from name_prefix."
  type = object({
    resource_group             = optional(string)
    virtual_network            = optional(string)
    aks                        = optional(string)
    registry                   = optional(string)
    event_hubs_namespace       = optional(string)
    storage_account            = optional(string)
    key_vault                  = optional(string)
    container_apps_environment = optional(string)
    backend                    = optional(string)
    static_web_app             = optional(string)
  })
  default = {}
}

variable "cpu_vm_size" {
  description = "Azure VM SKU for the shared Kubernetes, YOLO, and PyFlink CPU pool. Use an AKS-supported system SKU with at least four vCPUs."
  type        = string
  default     = "Standard_D4ds_v4"
}

variable "cpu_os_disk_type" {
  description = "CPU node OS disk type. Choose Managed if the selected VM SKU cannot fit a 64 GiB ephemeral OS disk."
  type        = string
  default     = "Ephemeral"

  validation {
    condition     = contains(["Ephemeral", "Managed"], var.cpu_os_disk_type)
    error_message = "cpu_os_disk_type must be Ephemeral or Managed."
  }
}

variable "cpu_node_count" {
  description = "Number of nodes in the shared AKS system and CPU pool."
  type        = number
  default     = 1

  validation {
    condition     = var.cpu_node_count >= 1 && floor(var.cpu_node_count) == var.cpu_node_count
    error_message = "cpu_node_count must be a positive integer."
  }
}

variable "enable_gpu" {
  description = "Whether to create the optional single-node AKS GPU pool."
  type        = bool
  default     = false
}

variable "gpu_vm_size" {
  description = "NVIDIA-backed Azure VM SKU for the optional GPU node pool."
  type        = string
  default     = "Standard_NC4as_T4_v3"
}

variable "aks_api_authorized_ip_ranges" {
  description = "Optional public IPv4 CIDRs allowed to reach the Entra-authenticated AKS API."
  type        = set(string)
  default     = []

  validation {
    condition     = alltrue([for range in var.aks_api_authorized_ip_ranges : can(cidrnetmask(range))])
    error_message = "Each AKS API range must be an IPv4 CIDR."
  }
}

variable "operator_ipv4_addresses" {
  description = "Optional public IPv4 addresses allowed through the Storage, Event Hubs, and Key Vault firewalls. Use individual IPs without CIDR suffixes."
  type        = set(string)
  default     = []

  validation {
    condition     = alltrue([for ip in var.operator_ipv4_addresses : can(cidrnetmask("${ip}/32"))])
    error_message = "Each operator address must be an IPv4 address without a CIDR suffix."
  }
}

variable "operator_object_id" {
  description = "Optional Entra user or group object ID for AKS administration, image pushes, data uploads, and vault secret management."
  type        = string
  default     = null

  validation {
    condition     = var.operator_object_id == null || can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.operator_object_id))
    error_message = "operator_object_id must be an Entra object UUID or null."
  }
}

variable "event_hub_names" {
  description = "Kafka topic names for detections and unified tracking results."
  type = object({
    detections = optional(string, "camera-detections")
    results    = optional(string, "unified-people")
  })
  default = {}

  validation {
    condition     = lower(var.event_hub_names.detections) != lower(var.event_hub_names.results)
    error_message = "The detections and results topics must have distinct names."
  }
}

variable "workload_namespace" {
  description = "Kubernetes namespace referenced by the Workload Identity federated credentials."
  type        = string
  default     = "crowd-demo"

  validation {
    condition     = length(var.workload_namespace) <= 63 && can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?$", var.workload_namespace))
    error_message = "workload_namespace must be a valid Kubernetes namespace name."
  }
}

variable "tags" {
  description = "Additional tags for resources that support tagging."
  type        = map(string)
  default     = {}
}
