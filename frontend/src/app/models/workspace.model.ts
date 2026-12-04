export interface Workspace {
  id: string;
  owner_id: string;
  name: string;
  slug: string;
  brand_description?: string;
  industry?: string;
  target_audience?: string;
  website_url?: string;
  settings?: {
    model_name?: string;
    temperature?: number;
    brand_tone?: string;
  };
}

export interface WorkspaceCreateRequest {
  name: string;
  industry?: string;
  brand_description?: string;
  target_audience?: string;
  website_url?: string;
}
