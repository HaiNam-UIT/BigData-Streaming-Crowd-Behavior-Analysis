# Azure infrastructure for the crowd analysis demo

This Terraform root creates the Azure resources for the camera pipeline. The YOLO camera producer and PyFlink share the AKS CPU pool. The FastAPI Container App starts with Microsoft's quickstart image to reserve its ingress endpoint. Deploy the application images, AKS workloads, and React site separately.

| Infrastructure | Default |
| --- | --- |
| AKS | Free control plane with one `Standard_D4ds_v4` CPU node and a 64 GiB ephemeral OS disk in East Asia. Kubernetes, YOLO, and PyFlink share the system pool. The optional NVIDIA T4 pool is disabled. |
| Event Hubs | One Standard namespace with one throughput unit and auto-inflate disabled. `camera-detections` and `unified-people` each have two partitions and one day of retention. |
| Container Registry | Basic tier with Entra authentication and managed identity image pulls. |
| ADLS Gen2 | Standard locally redundant storage with private `recordings`, `datasets`, `checkpoints`, and `savepoints` containers. |
| Container Apps | VNet-integrated Consumption profile with public HTTPS and WebSocket ingress for the FastAPI dashboard relay. The app starts with a replica range of zero to one. |
| Static Web Apps | Free tier with a public HTTPS endpoint for the React site. |
| Networking and Key Vault | Separate AKS and Container Apps subnets. Event Hubs, Storage, and the Standard vault allow data traffic from those subnets through service endpoints and from any explicitly configured operator IPs. |
| Azure Monitor | Built-in platform metrics and a five-minute Event Hubs throttling alert visible in the Azure portal. |

The subnet service endpoints use Azure service DNS names and restrict data access through each service firewall. Basic ACR uses its public DNS endpoint with RBAC. The AKS control plane uses a public, Entra-authenticated API endpoint with an optional IP allowlist. AKS uses its managed Standard load balancer for outbound access. [Event Hubs service endpoints](https://learn.microsoft.com/azure/event-hubs/event-hubs-service-endpoints) · [Azure Storage firewall](https://learn.microsoft.com/azure/storage/common/storage-network-security) · [ACR network security](https://learn.microsoft.com/azure/container-registry/secure-container-registry)

## Prerequisites

- Install [Terraform](https://developer.hashicorp.com/terraform/install) 1.7 or later and the [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli).
- Use an active Azure subscription with permissions to register providers, create and delete a resource group and its resources, assign and remove Azure roles, and purge a soft-deleted Key Vault. Subscription Owner is sufficient for the demo. [Azure Key Vault RBAC](https://learn.microsoft.com/azure/key-vault/general/rbac-guide)
- Check VM availability and quota in the target region. The one-node demo pool needs four available vCPUs in both the region and VM family, plus an AKS-supported system VM SKU available to the subscription. Check the restriction list as well as the quota. [AKS VM requirements](https://learn.microsoft.com/azure/aks/quotas-skus-regions) · [Single-node AKS demo example](https://learn.microsoft.com/azure/aks/learn/quick-create-gpu-linux-cluster-cli#create-an-aks-cluster)

## Configure and provision

From the repository root, sign in and select the subscription you want Terraform to bill.

```bash
az login
az account list --output table
az account set --subscription <subscription-id>
az account show --query id --output tsv

cd infra/azure
cp terraform.tfvars.example terraform.tfvars
```

Put the selected subscription ID in `terraform.tfvars`. The default workload region is `eastasia`, where the demo subscription lists `Standard_D4ds_v4` with enough quota for one node. Use `location` and `static_web_app_location` to select regions independently. Use `name_prefix` for a separate demo and `resource_names` to override individual Azure names. Changing names or locations can replace resources. Both the registry and storage names are limited to alphanumeric characters, and storage requires lowercase.

Use `cpu_vm_size` to select another supported four-vCPU or larger system-node SKU. Set `cpu_os_disk_type = "Managed"` if that SKU cannot fit a 64 GiB ephemeral disk. Each additional node configured with `cpu_node_count` needs the same vCPU quota. [AKS disk options](https://learn.microsoft.com/azure/aks/concepts-storage)

Set `operator_object_id` to your Entra user or group object ID if you need AKS administration, ACR push, storage data access, and Key Vault secret management. For the signed-in user, run `az ad signed-in-user show --query id -o tsv`. To access the protected data endpoints from your computer, add its public IPv4 address to `operator_ipv4_addresses`. Same-region Azure clients should use the subnet rules for Azure Storage. Set `aks_api_authorized_ip_ranges` separately if you want to restrict the AKS API to known public IPs. [Azure Storage IP rule limits](https://learn.microsoft.com/azure/storage/common/storage-network-security-limitations)

Check the default regional CPU capacity options with the CLI. Substitute the region and SKU from your configuration if you changed them.

```bash
az vm list-skus --location eastasia --resource-type virtualMachines \
  --size Standard_D4ds_v4 --all \
  --query "[].{Sku:name,Family:family,Restrictions:restrictions[].reasonCode}" --output json
az vm list-usage --location eastasia --output table
```

Initialize, validate, and apply the plan.

```bash
terraform init
terraform validate
terraform plan -out=demo.tfplan
terraform apply demo.tfplan
terraform output
```

This uses local state. Keep the state and any saved plans in a protected location until cleanup. AzureRM can store sensitive service details such as the Static Web Apps deployment token in state. Commit the provider lock file and the example variables file.

## Verify provisioning

```bash
demo_group=$(terraform output -raw resource_group_name)
az resource list --resource-group "$demo_group" --output table
terraform output -json backend
terraform output -json yolo
terraform output -json event_hubs
terraform output -json flink_kafka
terraform output -json storage
```

Open the backend `https_url` to verify the placeholder responds. The `websocket_url` will serve `/ws/live` after FastAPI is deployed. In the portal, check **Monitor → Metrics** for platform metrics and **Monitor → Alerts** for the Event Hubs throttling rule. [Azure Monitor platform metrics](https://learn.microsoft.com/azure/azure-monitor/platform/data-platform-metrics)

## Configuration for the application deployment

- **YOLO on AKS.** Run `python -m producer.camera_producer --device cpu` with the model weights and camera recordings available to the container. Use the `yolo` output for the namespace, service account, identity, CPU node selector, and environment variables. The producer runs YOLO in-process and publishes detections to Event Hubs. AKS kubelets have `AcrPull` for the producer and Flink images. [AKS Workload Identity](https://learn.microsoft.com/azure/aks/workload-identity-overview)
- **PyFlink and FastAPI.** Schedule PyFlink on the AKS CPU pool and use the Flink service account and identity from `aks` and `workload_identities`. Deploy FastAPI to the Container App identified by `backend`. Terraform sets `EDGE_INFERENCE_ENABLED=false` there so FastAPI serves the dashboard and relays tracking results. Local FastAPI still defaults to serving YOLO inference.
- **Messaging.** The apps use the Event Hubs Kafka endpoint on TCP 9093 with `SASL_SSL` and the `PLAIN` mechanism. Terraform assigns separate SAS policies at namespace scope. YOLO can send, PyFlink can listen and send, and FastAPI can listen. Key Vault holds the connection strings. FastAPI uses a managed identity secret reference. Terraform outputs the secret URIs, and the provider can retain connection strings in state. Protect state and saved plans. [Event Hubs Kafka authentication](https://learn.microsoft.com/azure/event-hubs/event-hubs-apache-kafka-overview) · [Container Apps Key Vault references](https://learn.microsoft.com/azure/container-apps/manage-secrets)
- **AKS credentials.** Use the AKS Key Vault CSI provider with each workload's identity to sync the `yolo.secret_name` and `flink_kafka.secret_name` into separate Kubernetes Secrets. Inject the respective secret as `KAFKA_SASL_PASSWORD` into the camera producer and the Flink job submission process. Use `flink_kafka.environment` for Flink's non-secret client settings. Restart or resubmit a workload after rotating a credential injected as an environment variable. [AKS Key Vault CSI identity access](https://learn.microsoft.com/azure/aks/csi-secrets-store-identity-access)
- **Storage and throughput.** Use the `storage` output's `abfss://` addresses with Entra authentication. The camera identity reads recordings and datasets, Flink writes checkpoints and savepoints, and the backend reads recordings. The current demo sends JPEGs inline. Keep demo input within the shared 1 MB/s ingress allowance and 1 MB publish limit. Use Blob Storage references for heavier video payloads. [Event Hubs quotas](https://learn.microsoft.com/azure/event-hubs/event-hubs-quotas)
- **Browser.** Use the `frontend.url` and connect directly to `backend.https_url` and `backend.websocket_url`. Container Apps ingress allows the Static Web App's origin for HTTP CORS. The application deployment must configure cross-origin API calls in React and allow that exact origin in FastAPI's WebSocket and request origin checks, which currently assume a shared origin. Terraform owns the Kafka environment and Key Vault references. Application deployment supplies the images, runtime sizing, and listening ports. [Container Apps ingress](https://learn.microsoft.com/azure/container-apps/ingress-overview) · [Static Web Apps API and WebSocket limits](https://learn.microsoft.com/azure/static-web-apps/apis-overview/)

The local Docker Compose demo keeps its own Kafka broker and topic defaults. If you already have data in old Azure topics, copy or replay it before applying the topic name changes. A topic replacement creates a fresh log with new offsets, so start the cloud Flink job with fresh Kafka source state. [Event Hubs partitions and retention](https://learn.microsoft.com/azure/event-hubs/configure-event-hub-properties)

## Cost and cleanup

AKS Free covers cluster management. The CPU VM, the AKS outbound load balancer and public IP, and the Standard Event Hubs namespace can consume credit while idle. ACR, data storage and transfer, Key Vault operations, monitoring alerts, and active Container Apps usage can also incur charges. Run the stack for short demo windows and check spending in Azure Cost Management. Price the selected region and duration before provisioning on the `$100` student credit. [Azure for Students](https://azure.microsoft.com/free/students/) · [Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/)

Copy out any recordings, checkpoints, savepoints, or registry images you need before destroying the stack. Destroy deletes the demo resource group and data. The Key Vault is purged on destroy so its name can be reused. Avoid adding shared resources to the demo group. [Key Vault soft delete and purge](https://learn.microsoft.com/azure/key-vault/general/soft-delete-overview)

```bash
demo_group=$(terraform output -raw resource_group_name)
terraform destroy
az group exists --name "$demo_group"
```

The last command should return `false`. Azure also manages resource groups for AKS nodes and the Container Apps environment. Check the subscription's resource groups after cleanup if a managed group is still deleting. Provider registrations stay enabled for the subscription.
