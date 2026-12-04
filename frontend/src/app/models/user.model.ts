export interface User {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string;
  role?: 'ADMIN' | 'USER';
  is_active: boolean;
  current_active_workspace_id?: string | null;
  created_at?: string;
}

export interface UserRegisterRequest {
  email: string;
  password: string;
  full_name: string;
  workspace_name?: string;
}

export interface UserLoginRequest {
  email: string;
  password: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}
