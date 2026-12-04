export type IntegrationProvider = 'NOTION' | 'GOOGLE_DRIVE' | 'WHATSAPP' | 'SLACK';
export type IntegrationStatus = 'CONNECTED' | 'DISCONNECTED' | 'ERROR';

export interface UserIntegration {
  id?: string;
  workspace_id?: string;
  provider: IntegrationProvider;
  status: IntegrationStatus;
  account_name?: string;
  config?: Record<string, any>;
  last_synced?: string;
}
