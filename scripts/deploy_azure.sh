#!/usr/bin/env bash
# Smart 1-Command Azure VM Provisioner for Mowuzzuf.ai (Student-tier friendly)
# Run inside Azure Portal Cloud Shell (https://shell.azure.com)

set -e

RG_NAME="${RG_NAME:-mowuzzuf-rg}"
VM_NAME="${VM_NAME:-mowuzzuf-backend-vm}"
ADMIN_USER="${ADMIN_USER:-azureuser}"

echo "=== 1. Detecting allowed regions in your Azure subscription ==="
ALLOWED_REGIONS=$(az policy assignment list --query "[?contains(displayName, 'Allowed') || contains(name, 'region')].parameters.listOfAllowedLocations.value[]" -o tsv 2>/dev/null || true)

if [ -z "$ALLOWED_REGIONS" ]; then
  ALLOWED_REGIONS="swedencentral germanywestcentral francecentral switzerlandnorth polandcentral eastus uksouth"
fi

echo "Candidate regions: $ALLOWED_REGIONS"

CANDIDATE_SIZES="Standard_B2ats_v2 Standard_B2s Standard_B2als_v2 Standard_D2s_v3 Standard_D2as_v4 Standard_B2ms"
CHOSEN_REGION=""
CHOSEN_SIZE=""

for REG in $ALLOWED_REGIONS; do
  REG_CLEAN=$(echo "$REG" | tr -d '\r' | xargs)
  [ -z "$REG_CLEAN" ] && continue
  for SIZE in $CANDIDATE_SIZES; do
    RESTRICTED=$(az vm list-skus --location "$REG_CLEAN" --size "$SIZE" --query "[?name=='$SIZE'].restrictions[0].reasonCode" -o tsv 2>/dev/null || echo "Error")
    if [ -z "$RESTRICTED" ]; then
      CHOSEN_REGION="$REG_CLEAN"
      CHOSEN_SIZE="$SIZE"
      break 2
    fi
  done
done

if [ -z "$CHOSEN_REGION" ] || [ -z "$CHOSEN_SIZE" ]; then
  echo "ERROR: No unrestricted 4GB/8GB VM size found automatically across regions."
  echo "Check Subscriptions -> Usage + quotas in Azure Portal, or use Azure Container Apps."
  exit 1
fi

echo "=== FOUND AVAILABLE VM: Region=$CHOSEN_REGION | Size=$CHOSEN_SIZE ==="

read -rsp "Enter SSH password for '$ADMIN_USER' (min 12 chars, upper+lower+digit+symbol): " ADMIN_PASS
echo ""

echo "=== 2. Creating Resource Group & VM (with Docker + 2GB Swap cloud-init) ==="
az group create --name "$RG_NAME" --location "$CHOSEN_REGION" -o none

CLOUD_INIT_FILE=$(mktemp)
cat <<'EOF' > "$CLOUD_INIT_FILE"
#cloud-config
runcmd:
  - fallocate -l 2G /swapfile
  - chmod 600 /swapfile
  - mkswap /swapfile
  - swapon /swapfile
  - echo '/swapfile none swap sw 0 0' >> /etc/fstab
  - curl -fsSL https://get.docker.com | sh
  - usermod -aG docker azureuser
  - systemctl enable docker
  - systemctl start docker
EOF

az vm create \
  --resource-group "$RG_NAME" \
  --name "$VM_NAME" \
  --location "$CHOSEN_REGION" \
  --size "$CHOSEN_SIZE" \
  --image Canonical:ubuntu-24_04-lts:server:latest \
  --os-disk-size-gb 64 \
  --public-ip-sku Standard \
  --public-ip-address-dns-name "mowuzzuf-$(date +%s | tail -c 6)" \
  --admin-username "$ADMIN_USER" \
  --admin-password "$ADMIN_PASS" \
  --custom-data "$CLOUD_INIT_FILE" \
  --no-wait

rm -f "$CLOUD_INIT_FILE"

echo "=== 3. Waiting for VM provisioning & opening ports 22, 80, 443 ==="
az vm wait --created --resource-group "$RG_NAME" --name "$VM_NAME"
az vm open-port --resource-group "$RG_NAME" --name "$VM_NAME" --port 22,80,443 --priority 1000 -o none

echo "=== 4. Enabling daily 02:00 AM Cairo Auto-Shutdown ==="
az vm auto-shutdown --resource-group "$RG_NAME" --name "$VM_NAME" --time 0200 -o none || true

PUBLIC_IP=$(az vm show -d -g "$RG_NAME" -n "$VM_NAME" --query publicIps -o tsv)
FQDN=$(az vm show -d -g "$RG_NAME" -n "$VM_NAME" --query fqdns -o tsv)

echo ""
echo "================================================================"
echo "VM READY!"
echo "Region:          $CHOSEN_REGION"
echo "VM Size:         $CHOSEN_SIZE"
echo "Public IP:       $PUBLIC_IP"
echo "HTTPS Domain:    ${FQDN:-${PUBLIC_IP}.sslip.io}"
echo "SSH Command:     ssh $ADMIN_USER@$PUBLIC_IP"
echo "Wait ~90s for Docker + Swap cloud-init to finish, then clone & run:"
echo "  docker compose -f docker-compose.prod.yml up -d --build"
echo "================================================================"
