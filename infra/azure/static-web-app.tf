resource "azurerm_static_web_app" "frontend" {
  name                         = local.names.static_site
  resource_group_name          = azurerm_resource_group.demo.name
  location                     = var.static_web_app_location
  sku_tier                     = "Free"
  sku_size                     = "Free"
  preview_environments_enabled = false
  tags                         = local.tags

  lifecycle {
    # A later site deployment can populate these fields in Azure.
    ignore_changes = [repository_branch, repository_url]
  }
}
