resource "azurerm_monitor_metric_alert" "event_hubs_throttled" {
  name                = "alert-${var.name_prefix}-event-hubs-throttled"
  resource_group_name = azurerm_resource_group.demo.name
  scopes              = [azurerm_eventhub_namespace.demo.id]
  description         = "Requests to the demo Event Hubs namespace were throttled."
  severity            = 3
  frequency           = "PT5M"
  window_size         = "PT5M"
  tags                = local.tags

  criteria {
    metric_namespace = "Microsoft.EventHub/namespaces"
    metric_name      = "ThrottledRequests"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 0
  }
}
