export type IntegrationProvider =
  | 'gmail'
  | 'notion'
  | 'google_drive'
  | 'whatsapp'
  | 'slack'
  | 'linkedin';

export type IntegrationStatus = 'connected' | 'disconnected' | 'error';

export interface UserIntegration {
  id?: string;
  workspace_id?: string;
  provider: IntegrationProvider;
  status: IntegrationStatus;
  account_name?: string;
  config?: Record<string, any>;
  last_synced?: string;
  created_at?: string;
}

export interface IntegrationConnectRequest {
  provider: IntegrationProvider;
  account_name?: string;
  access_token?: string;
  config?: Record<string, any>;
}

export interface OAuthUrlResponse {
  authorization_url: string;
  state: string;
  redirect_uri: string;
}
