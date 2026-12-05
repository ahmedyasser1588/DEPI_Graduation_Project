export interface Workspace {
  id: string;
  owner_id: string;
  name: string;
  slug: string;
  brand_description?: string;
  industry?: string;
  target_audience?: string;
  website_url?: string;
  brand_tone?: string;
  settings?: {
    model_name?: string;
    temperature?: number;
    brand_tone?: string;
  };
  created_at?: string;
  updated_at?: string;
}

export interface WorkspaceCreateRequest {
  name: string;
  industry?: string;
  brand_description?: string;
  target_audience?: string;
  website_url?: string;
  brand_tone?: string;
}

export type WorkspaceUpdateRequest = Partial<WorkspaceCreateRequest>;

export interface WorkspaceMemory {
  id: string;
  workspace_id: string;
  title: string;
  content: string;
  category: string;
  tags: string[];
  created_at?: string;
}

export interface WorkspaceMemoryCreateRequest {
  title: string;
  content: string;
  category: string;
  tags: string[];
}
